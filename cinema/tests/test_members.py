from django.test import Client, TestCase

from cinema.models import Room, Title, Vote


class MemberTests(TestCase):
    def setUp(self):
        for number in range(2):
            Title.objects.create(
                name=f"Фильм {number}", media_type="movie", tmdb_id=number, is_listed=True
            )
        self.data = {"media_type": "movie", "size": 5, "name": "Аня"}
        self.path = self.client.post("/new/party/", self.data).url
        self.room = Room.objects.get()
        self.guest = Client()
        self.guest.post(self.path, {"name": "Кирилл"})
        self.remove = self.path + "remove/"
        self.target = {"participant": self.room.members.get(display_name="Кирилл").pk}

    def vote(self, client, value):
        card = client.get(self.path).context["card"]
        self.assertEqual(
            client.post(self.path + "vote/", {"card": card.pk, "value": value}).status_code,
            302,
        )

    def test_owner_only_and_cannot_remove_self_or_another_rooms_member(self):
        self.assertEqual(self.guest.post(self.remove, self.target).status_code, 403)
        self.assertEqual(self.client.get(self.remove).status_code, 405)
        self.assertEqual(self.client.post(self.remove, {}).status_code, 400)
        self.client.post(self.remove, {"participant": self.room.members.first().pk})
        self.assertEqual(self.room.active_members.count(), 2)
        other = self.client.post("/new/party/", self.data).url
        self.assertEqual(self.client.post(other + "remove/", self.target).status_code, 404)

    def test_removed_guest_loses_access_and_cannot_rejoin(self):
        self.client.post(self.remove, self.target)
        self.assertContains(
            self.guest.post(self.path, {"name": "Снова"}), "Вы больше не в комнате"
        )
        self.assertEqual(self.guest.get(self.path + "status/").status_code, 404)
        self.assertNotContains(self.guest.get("/list/"), self.path)
        self.assertNotContains(self.guest.get("/"), self.path)
        self.assertEqual(self.room.active_members.count(), 1)

    def test_removal_finishes_round_and_preserves_excluded_votes(self):
        third = Client()
        third.post(self.path, {"name": "Ира"})
        self.client.post(self.path + "start/")
        self.vote(self.guest, 0)
        for voter in [self.client, third]:
            self.vote(voter, 2)
            self.vote(voter, 2)
        self.assertEqual(self.client.get(self.path + "status/").json()["finished"], 2)
        self.client.post(self.remove, self.target)
        result = third.get(self.path).context["results"]
        self.assertEqual([r.percent for r in result], ["100", "100"])
        self.assertEqual(Vote.objects.count(), 5)
        self.client.post(self.remove, {"participant": self.room.members.last().pk})
        self.assertEqual(self.room.active_members.count(), 2)

    def test_reopen_after_last_guest_and_resume(self):
        path = self.client.post("/new/duo/", self.data).url
        guest = Client()
        guest.post(path, {"name": "Оля"})
        self.path = path
        self.client.post(path + "start/")
        self.vote(self.client, 2)
        room = Room.objects.get(mode="duo")
        self.client.post(path + "remove/", {"participant": room.members.last().pk})
        self.assertContains(self.client.get(path), "Пригласите второго зрителя")
        self.assertEqual(
            guest.post(
                path + "vote/", {"card": room.cards.first().pk, "value": 0}
            ).status_code,
            404,
        )
        Client().post(path, {"name": "Юра"})
        self.client.post(path + "start/")
        self.assertEqual(self.client.get(path).context["position"], 2)
