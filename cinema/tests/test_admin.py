import secrets

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from cinema.models import Room, Title


class AdminTests(TestCase):
    def test_staff_can_review_a_room_and_search_its_votes(self):
        Title.objects.create(name="Кино", media_type="movie", tmdb_id=1, is_listed=True)
        path = self.client.post("/new/solo/", {"media_type": "movie", "size": 5}).url
        card = self.client.get(path).context["card"]
        self.client.post(path + "vote/", {"card": card.pk, "value": 2})
        room = Room.objects.get()
        details = reverse("admin:cinema_room_change", args=[room.pk])
        self.assertEqual(self.client.get(details).status_code, 302)
        admin = get_user_model().objects.create_superuser(
            username="reviewer", password=secrets.token_urlsafe(24)
        )
        self.client.force_login(admin)
        page = self.client.get(details)
        self.assertContains(page, "Участники")
        self.assertContains(page, "Карточки раунда")
        self.assertContains(page, "Кино")
        for model in ["genre", "participant", "room", "roomtitle", "title", "viewer", "vote"]:
            listing = self.client.get(
                reverse(f"admin:cinema_{model}_changelist"), {"q": room.code}
            )
            self.assertEqual(listing.status_code, 200)
        self.assertContains(listing, "Кино")


class OverviewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("editor", is_staff=True)
        self.client.force_login(self.user)
        self.url = reverse("admin:index")
        self.title = Title.objects.create(
            name="Солярис",
            media_type="movie",
            tmdb_id=2,
            is_listed=True,
            poster_path="/film.jpg",
        )
        Title.objects.create(name="Архив", media_type="tv", tmdb_id=3, is_listed=False)

    def test_staff_without_permissions_cannot_see_data(self):
        response = self.client.get(self.url)
        self.assertContains(response, "Нет доступных разделов")
        for text in ["Солярис", "Голоса", "Комнаты", "Импорт из TMDB", "Фильмы"]:
            self.assertNotContains(response, text)

    def test_overview_respects_view_permission_and_links(self):
        from django.contrib.auth.models import Permission

        self.user.user_permissions.add(Permission.objects.get(codename="view_title"))
        response = self.client.get(self.url)
        self.assertEqual(response.context["totals"], {"movies": 1, "series": 0})
        self.assertContains(response, "Солярис")
        self.assertNotContains(response, "Архив")
        self.assertNotContains(response, "Комнаты")
        self.assertNotContains(response, reverse("admin:cinema_title_add"))
        listing = self.client.get(
            reverse("admin:cinema_title_changelist"),
            {
                "media_type__exact": "movie",
                "is_listed__exact": 1,
            },
        )
        self.assertContains(listing, 'class="ms-cover"')
        self.assertContains(listing, "Солярис")

    def test_admin_can_review_import_and_edit_title(self):
        from django.utils.timezone import localdate

        from cinema.models import CatalogProgress

        self.user.is_superuser = True
        self.user.save()
        CatalogProgress.objects.create(
            media_type="tv", completed_on=localdate(), next_page=16
        )
        response = self.client.get(self.url)
        self.assertContains(response, "Импорт из TMDB")
        self.assertContains(response, "<td>16</td>")
        self.assertContains(response, "Прогресс импорта")
        self.assertContains(response, "Голоса")
        edit = self.client.get(reverse("admin:cinema_title_change", args=[self.title.pk]))
        self.assertContains(edit, "Импорт из TMDB может заменить ручные правки")
        self.assertContains(edit, "/images/w500/film.jpg")
        self.assertContains(edit, "cinema/admin.css")
