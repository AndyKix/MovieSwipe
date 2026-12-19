from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse

from cinema.models import Genre, Room, Title, Viewer, Vote
from cinema.services import rooms
from cinema.services.catalog import candidates, reconcile_rooms
from cinema.services.matching import MatchEngine
from cinema.services.recommendations import recommendations


def options(**kwargs):
    return {
        "name": "Саша",
        "media_type": "movie",
        "rating": None,
        "minutes": None,
        "genres": [],
        "size": 5,
        **kwargs,
    }


class RoundTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.players = [Viewer.objects.create() for _ in range(4)]
        cls.owner = cls.players[0]
        for i in range(3):
            Title.objects.create(
                is_listed=True, media_type="movie", tmdb_id=i + 1, name=f"Кино {i}", rating=7
            )
        cls.room = rooms.create(cls.owner, "party", options())
        cls.cards = list(cls.room.cards.all())

    def start(self):
        for player in self.players[1:]:
            rooms.join(self.room.code, player, "Саша")
        rooms.start(self.room.code, self.owner)

    def complete(self, values):
        self.start()
        for card, ratings in zip(self.cards, values, strict=True):
            for player, value in zip(self.players, ratings, strict=True):
                rooms.vote(self.room.code, player, card.pk, value)
        self.room.refresh_from_db()
        self.assertEqual(self.room.state, "done")
        return MatchEngine(self.room).rank()

    def test_head_checks_do_not_create_visitors_or_rooms(self):
        for url in [
            reverse("home"),
            reverse("list"),
            reverse("setup", args=["solo"]),
            reverse("room", args=[self.room.code]),
        ]:
            with self.subTest(url=url):
                response = self.client.head(url)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.content, b"")
        self.assertEqual(Viewer.objects.count(), len(self.players))
        self.assertEqual(Room.objects.count(), 1)

    def test_removed_cards_keep_votes_but_do_not_block_progress(self):
        self.start()
        first, second, third = self.cards
        rooms.vote(self.room.code, self.owner, first.pk, 2)
        Title.objects.filter(pk=first.title_id).update(is_listed=False)
        member = self.room.members.get(viewer=self.owner)
        current = rooms.current_card(self.room, member, edit=True)
        self.assertEqual(current["position"], 1)
        self.assertEqual(current["card"], second)
        self.assertEqual(rooms.progress(self.room)["total"], 2)
        for viewer in self.players:
            rooms.vote(self.room.code, viewer, second.pk, 2)
        Title.objects.filter(pk=third.title_id).update(is_listed=False)
        reconcile_rooms()
        self.room.refresh_from_db()
        self.assertEqual(self.room.state, "done")
        self.assertEqual(MatchEngine(self.room).rank(), [second])
        self.assertEqual(Vote.objects.count(), 5)

    def test_equal_scores_prefer_fewer_rejections(self):
        scores = self.complete([[2, 2, 2, 2], [2, 1, 1, 2], [2, 2, 0, 2]])
        self.assertEqual([c.percent for c in scores], ["100", "75", "75"])
        self.assertEqual([c.no for c in scores], [0, 0, 1])
        rooms.change_result(self.room.code, self.owner, "all")
        self.room.refresh_from_db()
        self.assertEqual(MatchEngine(self.room).rank(), self.cards[:1])

    def test_changed_vote_changes_order(self):
        scores = self.complete([[2, 2, 2, 2], [2, 1, 1, 2], [2, 2, 1, 2]])
        self.assertEqual([c.percent for c in scores], ["100", "87,5", "75"])
        self.assertEqual(scores[1], self.cards[2])
        with self.assertRaises(rooms.RoomError):
            rooms.vote(self.room.code, self.owner, self.cards[0].pk, 0)

    def test_no_likes(self):
        self.assertEqual(self.complete([[1, 1, 1, 1]] * 3), [])

    def test_retry_and_edit(self):
        self.start()
        for value in [2, 2, 0]:
            rooms.vote(self.room.code, self.owner, self.cards[0].pk, value)
        self.assertEqual(Vote.objects.get().value, 0)
        self.room.refresh_from_db()
        self.assertEqual(MatchEngine(self.room).rank(), [])
        with self.assertRaises(IntegrityError), transaction.atomic():
            Vote.objects.update(value=4)

    def test_cannot_start_alone(self):
        with self.assertRaises(rooms.RoomError):
            rooms.start(self.room.code, self.owner)

    def test_filters_and_unknown_duration(self):
        for i, minutes in enumerate([42, 45, 52, None], 1):
            Title.objects.create(
                is_listed=True, name=str(i), media_type="tv", tmdb_id=i, runtime_min=minutes
            )

        def count(limit):
            return candidates(options(media_type="tv", minutes=limit)).count()

        self.assertEqual([count(45), count(60), count(None)], [2, 3, 4])

    def test_solo_genre_preferences(self):
        genres = [
            Genre.objects.create(name=str(i), media_type="movie", tmdb_id=i) for i in [1, 2]
        ]
        solo = rooms.create(self.owner, "solo", options())
        for card, value in zip(solo.cards.all(), [2, 2, 0], strict=True):
            card.title.genres.add(genres[0 if value else 1])
            rooms.vote(solo.code, self.owner, card.pk, value)
        for i, genre in enumerate(genres, 10):
            Title.objects.create(
                is_listed=True, name=str(i), tmdb_id=i, media_type="movie", rating=i - 5
            ).genres.add(genre)
        result = recommendations(self.owner, "movie")
        self.assertTrue(result["personal"])
        self.assertEqual(len(result["likes"]), 2)
        self.assertEqual(result["suggestions"][0].tmdb_id, 10)
        self.assertFalse(recommendations(self.players[1], "movie")["personal"])


class WebTests(TestCase):
    def setUp(self):
        self.data = {"media_type": "movie", "name": "Маша", "size": "5"}
        self.movie = Title.objects.create(
            is_listed=True, name="Солярис", media_type="movie", tmdb_id=1, rating=8.0
        )
        self.guest = Client()

    def test_create_join_vote_and_permissions(self):
        path = self.client.post("/new/duo/", self.data).url
        self.guest.post(path, {"name": "Ира"})
        Client().post(path, {"name": "Ещё"})
        self.assertEqual(Room.objects.get().members.count(), 2)
        self.assertEqual(self.guest.post(path + "start/").status_code, 403)
        self.client.post(path + "start/")
        card = self.client.get(path).context["card"]
        self.assertEqual(self.guest.get(path).context["card"], card)
        self.assertEqual(
            self.client.post(path + "vote/", {"card": card.pk, "value": 7}).status_code, 400
        )
        self.client.post(path + "vote/", {"card": card.pk, "value": 2})
        self.assertNotContains(self.guest.get(path), "100%")
        self.guest.post(path + "vote/", {"card": card.pk, "value": 1})
        self.assertContains(self.client.get(path), "75%")
        self.assertEqual(self.guest.post(path + "result/", {"mode": "all"}).status_code, 403)
        self.client.post(path + "result/", {"mode": "all"})
        self.assertContains(self.guest.get(path), "Единогласного выбора нет")
        self.assertNotContains(Client().get(path), "Солярис")

    def test_archived_titles_are_hidden_everywhere(self):
        genre = Genre.objects.create(name="Скрытый жанр", media_type="movie", tmdb_id=16)
        self.movie.genres.add(genre)
        path = self.client.post("/new/solo/", self.data).url
        card = self.client.get(path).context["card"]
        self.client.post(path + "vote/", {"card": card.pk, "value": 2})
        self.movie.is_listed = False
        self.movie.save()
        Title.objects.create(
            media_type="movie", name="Доступный", tmdb_id=100, is_listed=True
        )
        for url in (path, "/", "/catalog/", "/list/", "/new/solo/"):
            response = self.client.get(url)
            self.assertNotContains(response, "Солярис")
            self.assertNotContains(response, "Скрытый жанр")
        self.assertEqual(
            self.client.post(path + "vote/", {"card": card.pk, "value": 2}).status_code, 404
        )
        self.assertEqual(Vote.objects.count(), 1)

    def test_cross_room_card_and_unknown_viewer(self):
        first = self.client.post("/new/solo/", self.data).url
        second = self.guest.post("/new/solo/", self.data).url
        data = {"card": self.guest.get(second).context["card"].pk, "value": 2}
        self.assertEqual(self.client.post(first + "vote/", data).status_code, 404)
        self.assertEqual(self.client.post(second + "vote/", data).status_code, 404)
        self.assertEqual(Client().get(second + "status/").status_code, 404)
        self.assertFalse(Vote.objects.exists())

    def test_csrf(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post("/new/duo/", self.data).status_code, 403)

    def test_invalid_or_empty_selection(self):
        for field, value in [
            ("rating", 11),
            ("minutes", -1),
            ("size", 4),
            ("rating", 9),
            ("name", " "),
        ]:
            response = self.client.post("/new/party/", {**self.data, field: value})
            self.assertTrue(response.context["form"].errors)
        self.assertFalse(Room.objects.exists())

    def test_solo_personal_list(self):
        path = self.client.post(reverse("setup", args=["solo"]), self.data).url
        card = self.client.get(path).context["card"]
        self.client.post(path + "vote/", {"card": card.pk, "value": "2"})
        self.assertContains(self.client.get("/list/"), "Солярис")
        self.assertNotContains(self.guest.get("/list/"), "Солярис")
