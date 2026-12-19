import base64

from django.test import Client, TestCase
from django.urls import reverse

from cinema.models import Room, Title


class SetupTests(TestCase):
    def setUp(self):
        Title.objects.create(name="Кино", media_type="movie", tmdb_id=1, is_listed=True)
        self.path = reverse("create")
        self.form = {"media_type": "movie", "size": 5}

    def test_one_entry_and_required_mode(self):
        page = self.client.get("/")
        self.assertContains(page, 'href="/new/"', count=1)
        self.assertNotContains(page, 'href="/new/solo/"')
        self.assertContains(self.client.get(self.path), 'name="mode"', count=3)
        for mode in ["", "unknown", "party", "duo"]:
            response = self.client.post(self.path, {**self.form, "mode": mode})
            self.assertTrue(response.context["form"].errors)
        self.assertFalse(Room.objects.exists())

    def test_solo_skips_name_and_lobby(self):
        response = self.client.post(
            self.path, {**self.form, "mode": "solo", "name": "Игнорировать"}, follow=True
        )
        self.assertContains(response, "data-swipe")
        self.assertNotContains(response, "image/png;base64,")
        self.assertEqual(Room.objects.get().members.get().display_name, "Я")

    def test_invite_available_to_members_only_in_lobby(self):
        for mode in ["duo", "party"]:
            path = self.client.post(self.path, {**self.form, "mode": mode, "name": "Ира"}).url
            page = self.client.get(path, secure=True)
            self.assertEqual(page.context["invite"], "https://testserver" + path)
            uri = page.context["invite_qr"]
            self.assertTrue(uri.startswith("data:image/png;base64,"))
            self.assertTrue(base64.b64decode(uri.split(",")[1]).startswith(b"\x89PNG"))
            guest = Client()
            self.assertNotContains(guest.get(path), 'class="qr"')
            guest.post(path, {"name": "Игорь"})
            self.client.post(path + "start/")
            self.assertNotContains(self.client.get(path), 'class="qr"')
