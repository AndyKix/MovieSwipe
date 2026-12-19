from unittest.mock import Mock, patch

import requests
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from cinema.models import Genre, Title
from cinema.services.catalog import seed_catalog, sync_catalog
from cinema.services.tmdb import ImportFailure, TMDBClient


class CatalogTests(TestCase):
    def setUp(self):
        self.api = TMDBClient("test")
        self.get = Mock()
        self.api.session.get = self.get

    def test_seed_twice(self):
        self.assertEqual(seed_catalog()["created"], 35)
        self.assertEqual(seed_catalog()["skipped"], 35)
        self.assertEqual(Title.objects.filter(media_type="tv").count(), 15)

    def test_both_formats_can_share_id_and_refresh_without_duplication(self):
        row = {
            "id": 42,
            "title": "Фильм",
            "name": "Сериал",
            "genre_ids": [18],
            "vote_average": 7.6,
            "poster_path": "/a.jpg",
            "first_air_date": "2022-01-02",
            "release_date": "2020-03-04",
        }

        def response(url, **kwargs):
            self.assertEqual(kwargs["timeout"], (4, 10))
            if "/genre/" in url:
                data = {"genres": [{"id": 18, "name": "Драма"}]}
            elif "/discover/" in url:
                data = {"results": [{}, None, {"adult": True}, row]}
            elif url.endswith("tv/42/season/1/episode/1"):
                data = {"runtime": 42}
            else:
                self.assertTrue(url.endswith("movie/42"))
                data = {"runtime": 120}
            mock = Mock(status_code=200)
            mock.json.return_value = data
            return mock

        self.get.side_effect = response
        self.assertEqual(sync_catalog(self.api, 1)["skipped"], 6)
        row["title"] = "Новый перевод"
        self.assertEqual(sync_catalog(self.api, 1)["updated"], 2)
        self.assertEqual(self.get.call_count, 10)
        self.assertEqual(Genre.objects.count(), 2)
        self.assertEqual(Title.objects.count(), 2)
        self.assertEqual(Title.objects.get(name="Сериал").runtime_min, 42)
        self.assertEqual(Title.objects.get(name="Новый перевод").genres.get().name, "Драма")

    def test_overlapping_pages_are_skipped_within_each_format(self):
        client = Mock()
        client.genres.return_value = {}
        client.page.return_value = [
            {"id": 7, "name": "Сериал", "title": "Фильм", "genre_ids": []}
        ]
        client.runtime.return_value = 40
        self.assertEqual(sync_catalog(client, 2), {"created": 2, "skipped": 2})
        self.assertEqual(sync_catalog(client, 2), {"updated": 2, "skipped": 2})
        self.assertEqual(Title.objects.count(), 2)
        self.assertEqual(client.runtime.call_count, 2)

    def test_missing_runtime_on_refresh_preserves_previous_duration(self):
        client = Mock()
        client.genres.return_value = {}
        client.page.return_value = [{"id": 7, "title": "Фильм", "genre_ids": []}]
        client.runtime.return_value = None
        title = Title.objects.create(
            media_type="movie", tmdb_id=7, name="Кино", runtime_min=85
        )
        Title.objects.update(updated_at="2020-01-01T00:00:00Z")
        sync_catalog(client, 1)
        client.runtime.assert_called_once_with("movie", 7)
        title.refresh_from_db()
        self.assertEqual(title.runtime_min, 85)
        self.assertEqual(title.name, "Фильм")

    def test_disconnected_keeps_existing_deck(self):
        seed_catalog()
        for error in [requests.Timeout(), requests.ConnectionError()]:
            self.get.side_effect = error
            with self.assertRaises(ImportFailure):
                sync_catalog(self.api, 1)
        self.assertEqual(Title.objects.count(), 35)

    def test_invalid_json_and_schema(self):
        self.get.return_value.json.side_effect = ValueError()
        with self.assertRaises(ImportFailure):
            self.api.page("movie", 1)
        self.get.return_value.json.side_effect = None
        for data in [[], {}, {"results": None}]:
            self.get.return_value.json.return_value = data
            with self.assertRaises(ImportFailure):
                self.api.page("tv", 1)

    def test_http_and_throttling(self):
        for status in [401, 429, 503]:
            response = Mock(status_code=status)
            response.raise_for_status.side_effect = requests.HTTPError(response=response)
            self.get.return_value = response
            with self.assertRaises(ImportFailure):
                self.api.genres("movie")

    @patch("cinema.management.commands.sync_titles.settings.TMDB_TOKEN", "")
    def test_no_key(self):
        with self.assertRaises(CommandError):
            call_command("sync_titles")

    def test_multiple_matching_genres_do_not_repeat_cards(self):
        from cinema.services.catalog import candidates

        seed_catalog()
        options = dict(
            media_type="movie",
            genres=list(Genre.objects.filter(media_type="movie")),
            minutes=None,
            rating=None,
        )
        deck = list(candidates(options).order_by("?"))
        self.assertEqual(len(deck), 20)
        self.assertEqual(len(set(deck)), 20)


class CatalogPagesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Title.objects.bulk_create(
            Title(
                media_type=kind,
                tmdb_id=i,
                name=f"Кино {i}",
                backdrop_path="/test.jpg" if i <= 3 else "",
            )
            for kind in ("movie", "tv")
            for i in range(1, 28)
        )

    def test_preview_keeps_hero_dialogs_and_limits_initial_page(self):
        response = self.client.get("/")
        self.assertContains(response, "Весь каталог · 54")
        self.assertContains(response, 'data-kind="movie"', count=18)
        self.assertContains(response, 'data-kind="tv"', count=18)
        self.assertEqual(len(response.context["features"]), 3)
        for movie in response.context["features"]:
            self.assertContains(response, f'id="title-{movie.pk}"', count=1)

    def test_pagination_preserves_search_and_media_type(self):
        params = {"q": "КИНО", "kind": "tv"}
        first = self.client.get("/catalog/", params)
        self.assertContains(first, 'data-kind="tv"', count=24)
        self.assertNotContains(first, 'data-kind="movie"')
        self.assertContains(first, "kind=tv&amp;page=2")
        last = self.client.get("/catalog/", {**params, "page": 2})
        self.assertContains(last, 'data-kind="tv"', count=3)
        self.assertFalse(set(first.context["page"]) & set(last.context["page"]))

    def test_search_is_literal_and_form_rejects_bad_filters(self):
        empty = self.client.get("/catalog/", {"q": ".*"})
        self.assertContains(empty, "Совпадений нет")
        for params in [{"kind": "wrong"}, {"q": "я" * 101}]:
            response = self.client.get("/catalog/", params)
            self.assertTrue(response.context["form"].errors)
            self.assertNotContains(response, 'class="tile"')
