from datetime import timedelta
from io import StringIO
from unittest.mock import Mock, call, patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from cinema.models import CatalogProgress, Title
from cinema.services.schedule import sync_daily
from cinema.services.tmdb import ImportFailure, TMDBClient

from .test_catalog import details


class ScheduleTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.api = Mock(spec=TMDBClient)
        self.api.genres.return_value = {18: "Драма"}
        self.api.episode_runtime.return_value = 40
        self.api.details.side_effect = lambda kind, key: details(id=key)
        self.totals = {"movie": 87, "tv": 17}
        self.api.discover.side_effect = self.discover
        self.log = StringIO()

    def discover(self, kind, page):
        self.assertLessEqual(page, self.totals[kind])
        return [{"id": page}], self.totals[kind]

    def sync(self, day=0):
        return sync_daily(self.api, self.log.write, today=self.today + timedelta(days=day))

    def pages(self, kind):
        return [
            page for (media, page), _ in self.api.discover.call_args_list if media == kind
        ]

    def cursors(self):
        return dict(CatalogProgress.objects.values_list("media_type", "next_page"))

    def test_daily_rotation_and_idempotent_restart(self):
        self.assertEqual(self.sync()["created"], 30)
        self.assertEqual(self.pages("movie"), list(range(1, 16)))
        self.assertEqual(self.cursors(), {"movie": 16, "tv": 16})
        self.api.reset_mock()
        self.assertFalse(self.sync())
        self.api.discover.assert_not_called()
        self.api.details.assert_not_called()
        self.assertEqual(self.sync(1)["created"], 7)
        self.assertEqual(self.pages("movie"), [*range(1, 11), *range(16, 21)])
        self.assertEqual(self.pages("tv"), [*range(1, 11), 16, 17])
        self.assertEqual(self.cursors(), {"movie": 21, "tv": 11})
        self.assertEqual(Title.listed.count(), 37)

    def test_shorter_catalog_wraps_without_invalid_requests(self):
        self.sync()
        self.api.reset_mock()
        self.totals = {"movie": 13, "tv": 2}
        self.sync(1)
        self.assertEqual(self.pages("movie"), list(range(1, 14)))
        self.assertEqual(self.pages("tv"), [1, 2])
        self.assertEqual(self.cursors(), {"movie": 11, "tv": 11})

    def test_retry_after_partial_failure_resumes_only_incomplete_format(self):
        def fail(kind, page):
            if kind == "tv" and page == 13:
                raise ImportFailure("timeout")
            return self.discover(kind, page)

        self.api.discover.side_effect = fail
        with self.assertRaises(ImportFailure):
            self.sync()
        self.assertEqual(self.cursors(), {"movie": 16})
        self.api.reset_mock()
        self.api.discover.side_effect = self.discover
        self.sync()
        self.assertEqual(self.pages("movie"), [])
        self.assertEqual(self.pages("tv"), list(range(1, 16)))
        self.assertEqual(self.cursors(), {"movie": 16, "tv": 16})
        self.assertEqual(Title.listed.count(), 30)

    def test_weekly_review_ignores_recent_and_deduplicates(self):
        for key, age in [(1, 9), (70, 7), (71, 6)]:
            title = Title.objects.create(
                media_type="movie", tmdb_id=key, name="Фильм", is_listed=True
            )
            Title.objects.filter(pk=title.pk).update(
                updated_at=timezone.now() - timedelta(days=age)
            )
        self.api.discover.side_effect = lambda *args: ([{"id": 1}], 11)
        self.sync()
        self.assertEqual(
            self.api.details.call_args_list,
            [call("movie", 1), call("movie", 70), call("tv", 1)],
        )
        self.assertTrue(Title.listed.filter(tmdb_id=71, name="Фильм").exists())

    def test_missing_pagination_metadata_keeps_cursor(self):
        self.api.discover.side_effect = None
        for response in [([], 20), ([{"id": 1}], None), ([{"id": 1}], True), ([{}], 20)]:
            self.api.discover.return_value = response
            with self.assertRaises(ImportFailure):
                self.sync()
        self.assertFalse(CatalogProgress.objects.exists())

    @patch("cinema.management.commands.sync_titles.call_command")
    @patch("cinema.management.commands.sync_titles.TMDBClient")
    def test_scheduled_command_keeps_image_warmup(self, client, warmup):
        client.return_value = self.api
        call_command("sync_titles", "--scheduled", stdout=self.log)
        self.assertEqual(self.cursors(), {"movie": 16, "tv": 16})
        warmup.assert_called_once()
        self.assertEqual(warmup.call_args.args[0], "cache_images")
        with self.assertRaises(CommandError):
            call_command("sync_titles", "--scheduled", "--pages", "3")
