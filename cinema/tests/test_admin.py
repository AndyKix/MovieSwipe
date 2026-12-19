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
