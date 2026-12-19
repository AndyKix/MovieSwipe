from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from cinema.models import DailyTraffic, Participant, Room, RoomTitle, Title, Viewer, Vote
from cinema.services.catalog import store_title
from cinema.services.manual_refresh import refresh_status, request_refresh
from cinema.services.metrics import most_liked, traffic_report
from cinema.services.rooms import progress


class TrafficTests(TestCase):
    def test_counts_only_public_pages_once_per_session_and_channel(self):
        for url in ["/", "/catalog/", "/about/"]:
            self.client.get(url)
        self.client.head("/")
        self.client.get("/admin/login/")
        self.client.get("/images/w500/no.jpg")
        self.client.get("/missing/")
        self.client.get("/", HTTP_SEC_PURPOSE="prefetch")
        session = self.client.session
        session["telegram_user"] = 7
        session.save()
        self.client.get("/")
        self.client.get("/catalog/")
        Client().get("/")
        row = DailyTraffic.objects.get()
        self.assertEqual((row.web_sessions, row.web_views), (2, 4))
        self.assertEqual((row.telegram_sessions, row.telegram_views), (1, 2))
        DailyTraffic.objects.create(day=row.day - timedelta(days=14), web_views=99)
        report = traffic_report()
        self.assertEqual(report["web_views"], 4)
        self.assertEqual(len(report["days"]), 14)
        self.assertEqual(report["days"][-1]["total"], 3)

    def test_days_roll_over_in_utc(self):
        self.client.get("/")
        with patch(
            "cinema.services.metrics.timezone.localdate",
            return_value=timezone.localdate() + timedelta(days=1),
        ):
            self.client.get("/")
        self.assertEqual(
            list(DailyTraffic.objects.values_list("web_sessions", flat=True)), [1, 1]
        )


class ModerationTests(TestCase):
    def setUp(self):
        self.client.force_login(
            get_user_model().objects.create_superuser(username="moderator")
        )
        self.film = Title.objects.create(
            media_type="movie", tmdb_id=1, name="Фильм", is_listed=True
        )
        self.viewer = Viewer.objects.create()
        self.url = reverse("admin:cinema_title_changelist")

    def vote(self, film, viewer, *, removed=False, value=2):
        room = Room.objects.create(
            owner=viewer, mode="solo", media_type=film.media_type, state="active"
        )
        member = Participant.objects.create(
            room=room,
            viewer=viewer,
            display_name="Я",
            removed_at=timezone.now() if removed else None,
        )
        card = RoomTitle.objects.create(room=room, title=film, position=1)
        Vote.objects.create(room_title=card, participant=member, value=value)
        return room

    def change(self, action):
        return self.client.post(
            self.url, {"action": action, "_selected_action": [self.film.pk]}
        )

    def test_block_survives_import_and_does_not_destroy_history(self):
        room = self.vote(self.film, self.viewer)
        self.assertEqual(self.change("block").status_code, 302)
        store_title("movie", 1, dict(name="Новое название", is_listed=True), {18: "Драма"})
        self.assertFalse(Title.listed.exists())
        self.assertEqual(progress(room)["total"], 0)
        room.refresh_from_db()
        self.assertEqual(room.state, Room.State.DONE)
        self.assertEqual(Vote.objects.count(), 1)
        self.assertNotContains(self.client.get("/catalog/"), "Новое название")
        self.assertFalse(most_liked().exists())
        self.assertContains(
            self.client.get(self.url, {"blocked__exact": "1"}), "Новое название"
        )
        self.change("delete_selected")
        self.assertTrue(Title.objects.filter(blocked=True).exists())
        self.change("unblock")
        self.assertEqual(Title.listed.get().name, "Новое название")

    def test_unblock_respects_quality(self):
        self.change("block")
        Title.objects.update(is_listed=False)
        self.change("unblock")
        self.assertFalse(Title.listed.exists())

    def test_top_five_distinct_viewers_excludes_removed_and_non_movies(self):
        for _ in range(2):
            self.vote(self.film, self.viewer)
        self.vote(self.film, Viewer.objects.create(), removed=True)
        self.vote(self.film, Viewer.objects.create(), value=1)
        tv = Title.objects.create(media_type="tv", tmdb_id=1, name="Сериал", is_listed=True)
        self.vote(tv, self.viewer)
        for key in range(2, 8):
            film = Title.objects.create(
                media_type="movie", tmdb_id=key, name=f"Кино {key}", is_listed=True
            )
            self.vote(film, self.viewer)
        self.vote(self.film, Viewer.objects.create())
        best = list(most_liked())
        self.assertEqual(len(best), 5)
        self.assertEqual(best[0], self.film)
        self.assertEqual(best[0].likes, 2)
        self.assertNotIn(tv, best)

    def test_shared_menu_in_auth_and_cinema(self):
        for url in [
            "admin:index",
            "admin:auth_user_changelist",
            "admin:cinema_title_changelist",
            "admin:cinema_dailytraffic_changelist",
        ]:
            page = self.client.get(reverse(url))
            self.assertContains(page, 'class="ms-sections"', count=1)
            self.assertContains(page, "Учётные записи Django")
            self.assertNotContains(page, 'id="nav-sidebar"')


@override_settings(TMDB_TOKEN="test")
class RefreshTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(self.settings(REFRESH_DIR=root))
        self.admin = get_user_model().objects.create_superuser(username="owner")
        self.client.force_login(self.admin)
        self.url = reverse("admin:refresh")

    def test_privileges_and_csrf(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.admin)
        self.assertEqual(browser.post(self.url).status_code, 403)
        self.client.force_login(get_user_model().objects.create_user("helper", is_staff=True))
        self.assertEqual(self.client.post(self.url).status_code, 403)
        self.assertFalse(refresh_status()["busy"])

    @patch("cinema.management.commands.run_refresh.call_command")
    def test_request_is_deduplicated_and_keeps_cursors(self, run):
        self.assertRedirects(self.client.post(self.url), reverse("admin:index"))
        self.assertFalse(request_refresh())
        self.assertTrue(refresh_status()["busy"])
        run.assert_not_called()
        call_command("run_refresh")
        call_command("run_refresh")
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0], "sync_titles")
        self.assertEqual(run.call_args.kwargs["pages"], 10)
        self.assertNotIn("scheduled", run.call_args.kwargs)
        self.assertFalse(refresh_status()["busy"])
        self.assertIn("завершено", refresh_status()["text"])

    @patch(
        "cinema.management.commands.run_refresh.call_command",
        side_effect=CommandError("broken"),
    )
    def test_failure_allows_retry(self, run):
        request_refresh()
        with self.assertRaises(CommandError):
            call_command("run_refresh")
        self.assertIn("Ошибка", refresh_status()["text"])
        self.assertTrue(request_refresh())
