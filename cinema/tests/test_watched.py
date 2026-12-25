from django.test import Client, TestCase

from cinema.models import Genre, Room, Title, Viewer, Vote


class WatchedTests(TestCase):
    def setUp(self):
        self.genre = Genre.objects.create(media_type="movie", tmdb_id=1, name="Триллер")
        for index in range(1, 6):
            title = Title.objects.create(
                name=f"Фильм {index}", media_type="movie", tmdb_id=index, is_listed=True
            )
            title.genres.add(self.genre)
        self.title = Title.objects.first()
        self.url = f"/watched/{self.title.pk}/"

    def start(self, mode="solo"):
        return self.client.post(
            f"/new/{mode}/", {"media_type": "movie", "size": 5, "name": "Анна"}
        ).url

    def test_mark_is_private_reversible_and_idempotent(self):
        for _ in range(2):
            response = self.client.post(
                self.url, {"action": "add", "back": "/catalog/?page=1"}
            )
            self.assertEqual(response.url, "/catalog/?page=1")
        self.assertEqual(Viewer.objects.get().watched.count(), 1)
        detail = f"/title/{self.title.pk}/"
        self.assertContains(self.client.get("/list/"), f'href="{detail}"')
        self.assertContains(self.client.get(detail), "Снять отметку")
        self.assertNotContains(Client().get(detail), "Снять отметку")
        self.start()
        self.assertFalse(Room.objects.get().cards.filter(title=self.title).exists())
        self.client.post(self.url, {"action": "remove"})
        self.assertFalse(Viewer.objects.get().watched.exists())
        self.start()
        self.assertTrue(
            Room.objects.latest("created_at").cards.filter(title=self.title).exists()
        )

    def test_validation_and_local_redirect(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertEqual(
            Client(enforce_csrf_checks=True).post(self.url, {"action": "add"}).status_code,
            403,
        )
        self.assertEqual(self.client.post(self.url, {"action": "wrong"}).status_code, 400)
        self.assertEqual(
            self.client.post(self.url, {"action": "add", "back": "//example.org"}).url,
            "/list/",
        )
        self.title.is_listed = False
        self.title.save()
        self.assertEqual(self.client.post(self.url, {"action": "add"}).status_code, 404)

    def test_every_card_skipped_no_vote_or_repeat(self):
        path = self.start()
        for position in range(1, 6):
            page = self.client.get(path)
            self.assertEqual(page.context["position"], position)
            card = page.context["card"]
            for _ in range(2):
                self.client.post(path + "watched/", {"card": card.pk})
        self.assertFalse(Vote.objects.exists())
        self.assertEqual(Room.objects.get().state, Room.State.DONE)
        self.assertEqual(self.client.get(path).context["finished"], 1)
        self.assertContains(
            self.client.post("/new/solo/", {"media_type": "movie", "size": 5}),
            "Ничего не нашлось",
        )
        self.client.post(self.url, {"action": "remove"})
        self.assertEqual(Room.objects.get().state, Room.State.DONE)
        self.start()
        self.assertEqual(Room.objects.latest("created_at").cards.get().title, self.title)

    def test_shared_deck_unchanged(self):
        self.client.post(self.url, {"action": "add"})
        path = self.start("duo")
        card = Room.objects.get().cards.get(title=self.title)
        self.assertEqual(
            self.client.post(path + "watched/", {"card": card.pk}).status_code, 403
        )
        card.refresh_from_db()
        self.assertFalse(card.skipped)

    def test_genre_scores_exclude_skips_but_keep_existing_votes(self):
        path = self.start()
        skipped = self.client.get(path).context["card"]
        self.client.post(path + "watched/", {"card": skipped.pk})
        for value in [2, 1, 0]:
            self.assertFalse(self.client.get("/list/").context["sections"])
            card = self.client.get(path).context["card"]
            if value == 0:
                card.title.genres.clear()
            self.client.post(path + "vote/", {"card": card.pk, "value": value})
        page = self.client.get("/list/")
        self.assertContains(page, "Фильмы для вас")
        self.assertContains(page, "Триллер · 75%")
        items = page.context["sections"][0][1]
        self.assertEqual(
            [t.pk for t in items], [self.client.get(path).context["card"].title_id]
        )
        liked = page.context["likes"][0]
        self.client.post(f"/watched/{liked.pk}/", {"action": "add"})
        page = self.client.get("/list/")
        self.assertFalse(page.context["likes"])
        self.assertContains(page, "Триллер · 75%")
        self.assertEqual(Vote.objects.count(), 3)
