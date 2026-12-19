from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import requests
from django.core.management import call_command
from django.test import TestCase

from cinema.models import Title

JPEG = b"\xff\xd8\xffimage\xff\xd9"


class ArtworkTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.movie = Title.objects.create(
            name="Начало",
            media_type="movie",
            tmdb_id=1,
            is_listed=True,
            poster_path="/poster.jpg",
            backdrop_path="/background.jpg",
        )

    def setUp(self):
        cache = TemporaryDirectory()
        self.addCleanup(cache.cleanup)
        self.root = Path(cache.name)
        self.enterContext(self.settings(IMAGE_CACHE=self.root))
        self.get = self.enterContext(patch("requests.Session.get"))
        self.response = self.get.return_value.__enter__.return_value
        self.response.status_code = 200
        self.response.headers = {"Content-Type": "image/jpeg"}
        self.response.iter_content.return_value = [JPEG]

    def test_only_same_origin_images_on_home_and_catalog(self):
        home = self.client.get("/")
        self.assertContains(home, 'src="/images/w1280/background.jpg"')
        for page in [home, self.client.get("/catalog/")]:
            self.assertContains(page, 'src="/images/w500/poster.jpg"')
            self.assertNotContains(page, "image.tmdb.org")
            self.assertNotIn("image.tmdb.org", page["Content-Security-Policy"])
        self.get.assert_not_called()

    def test_first_download_and_offline_hit(self):
        response = self.client.get(self.movie.poster)
        self.assertEqual(response["Content-Type"], "image/jpeg")
        self.assertIn("max-age=", response["Cache-Control"])
        self.assertEqual(b"".join(response.streaming_content), JPEG)
        self.assertEqual(
            self.get.call_args.args[0], "https://image.tmdb.org/t/p/w500/poster.jpg"
        )
        self.assertFalse(self.get.call_args.kwargs["allow_redirects"])
        self.get.side_effect = requests.Timeout()
        cached = self.client.get(self.movie.poster)
        self.assertEqual(b"".join(cached.streaming_content), JPEG)
        self.assertEqual(self.get.call_count, 1)

    def test_invalid_or_unlisted_path_cannot_trigger_fetch(self):
        Title.objects.create(
            name="Скрыт", media_type="tv", tmdb_id=2, poster_path="/hidden.jpg"
        )
        for path in [
            "w500/hidden.jpg",
            "w500/unknown.jpg",
            "w1280/poster.jpg",
            "w500/..",
            "original/poster.jpg",
            "w500/poster.svg",
        ]:
            self.assertEqual(self.client.get("/images/" + path).status_code, 404)
        self.assertEqual(self.client.post(self.movie.poster).status_code, 405)
        self.get.assert_not_called()

    def test_bad_upstream_does_not_poison_cache(self):
        for status, mime, body in [
            (302, "image/jpeg", JPEG),
            (200, "text/html", JPEG),
            (200, "image/jpeg", JPEG[:-2]),
        ]:
            self.response.status_code = status
            self.response.headers = {"Content-Type": mime}
            self.response.iter_content.return_value = [body]
            self.assertEqual(self.client.get(self.movie.poster).status_code, 404)
        self.response.iter_content.return_value = [JPEG]
        with patch("cinema.services.images.MAX_BYTES", 4):
            self.assertEqual(self.client.get(self.movie.poster).status_code, 404)
        self.get.side_effect = requests.ConnectionError()
        self.assertEqual(self.client.get(self.movie.poster).status_code, 404)
        self.assertFalse((self.root / "w500" / "poster.jpg").exists())

    def test_warm_cache_is_idempotent_and_handles_changed_poster(self):
        for _ in range(2):
            call_command("cache_images", stdout=StringIO())
        self.assertEqual(self.get.call_count, 2)
        self.assertEqual((self.root / "w1280" / "background.jpg").read_bytes(), JPEG)
        Title.listed.update(poster_path="/changed.jpg")
        call_command("cache_images", stdout=StringIO())
        self.assertEqual(self.get.call_count, 3)
        self.assertEqual((self.root / "w500" / "changed.jpg").read_bytes(), JPEG)
