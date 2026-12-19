from datetime import date

from django.test import Client, TestCase

from cinema.models import Genre, Title, Viewer


class TasteTests(TestCase):
    def setUp(self):
        for kind, rating, year in [("movie", 8, 2012), ("tv", 6, 1999)]:
            genre = Genre.objects.create(media_type=kind, tmdb_id=1, name="Драма")
            title = Title.objects.create(
                name=kind,
                media_type=kind,
                tmdb_id=1,
                release_date=date(year, 1, 1),
                rating=rating,
                is_listed=True,
            )
            title.genres.add(genre)

    def react(self, kind, value):
        path = self.client.post("/new/solo/", {"media_type": kind, "size": 5}).url
        card = self.client.get(path).context["card"]
        self.client.post(path + "vote/", {"card": card.pk, "value": value})

    def test_isolated_empty_state_and_format(self):
        self.assertContains(self.client.get("/taste/"), "Пока нет оценок")
        self.assertEqual(self.client.get("/taste/?kind=other").status_code, 400)
        self.assertFalse(Viewer.objects.exists())
        self.react("movie", 2)
        self.assertContains(Client().get("/taste/"), "Пока нет оценок")
        self.assertContains(self.client.get("/taste/?kind=tv"), "Пока нет оценок сериалов")
        self.assertEqual(
            self.client.get("/new/solo/?kind=tv").context["form"]["media_type"].value(), "tv"
        )
        Title.objects.update(is_listed=False)
        self.assertContains(self.client.get("/taste/"), "Пока нет оценок")

    def test_latest_unique_reactions_genre_and_decade(self):
        self.react("movie", 0)
        self.react("movie", 2)
        self.react("tv", 1)
        page = self.client.get("/taste/")
        self.assertContains(page, 'value="75"')
        self.assertContains(page, "2010-е")
        self.assertContains(page, "Возможно")
        self.assertEqual(page.context["total"], 2)
        self.assertEqual(page.context["rating"], 8)
        self.assertEqual(page.context["genres"][0]["percent"], 75)
        self.assertEqual([d["percent"] for d in page.context["decades"]], [100, 50])
        self.assertEqual(
            self.client.get("/taste/?kind=tv").context["genres"][0]["percent"], 50
        )
        self.react("tv", 2)
        self.assertEqual(self.client.get("/taste/").context["rating"], 7)

    def test_unknowns_and_group_reactions(self):
        path = self.client.post(
            "/new/duo/", {"name": "Аня", "media_type": "movie", "size": 5}
        ).url
        Client().post(path, {"name": "Ира"})
        self.client.post(path + "start/")
        card = self.client.get(path).context["card"]
        self.client.post(path + "vote/", {"card": card.pk, "value": 2})
        self.assertEqual(self.client.get("/taste/").context["total"], 0)
        Title.objects.update(rating=None, release_date=None)
        self.react("movie", 2)
        page = self.client.get("/taste/")
        self.assertEqual(page.context["decades"], [])
        self.assertIsNone(page.context["rating"])

    def test_suggestions_switch_after_three_distinct_votes(self):
        from cinema.services.recommendations import recommendations

        genre = Genre.objects.get(media_type="movie")
        for number in range(2, 6):
            Title.objects.create(
                name=str(number),
                media_type="movie",
                tmdb_id=number,
                is_listed=True,
            ).genres.add(genre)
        path = self.client.post("/new/solo/", {"media_type": "movie", "size": 5}).url
        viewer = Viewer.objects.get()
        seen = set()
        for i in range(3):
            card = self.client.get(path).context["card"]
            seen.add(card.title_id)
            self.client.post(path + "vote/", {"card": card.pk, "value": 2})
            result = recommendations(viewer, "movie")
            self.assertEqual(result["personal"], i == 2)
            self.assertEqual(len(result["suggestions"]), 5 - len(seen))
            self.assertTrue(all(t.pk not in seen for t in result["suggestions"]))
