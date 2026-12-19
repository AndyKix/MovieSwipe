import hmac
import json
import time
from urllib.parse import urlencode

from django.test import Client, TestCase, override_settings
from django.urls import reverse


@override_settings(TELEGRAM_BOT_NAME="movieswipe_test_bot", TELEGRAM_BOT_TOKEN="test-only")
class LaunchTests(TestCase):
    def payload(self, age=0, code="hello_1", user_id=123):
        fields = {
            "user": json.dumps({"first_name": "Анна", "id": user_id}),
            "auth_date": int(time.time()) - age,
            "signature": "sample-signature",
        }
        if code:
            fields["start_param"] = code
        text = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
        key = hmac.digest(b"WebAppData", b"test-only", "sha256")
        fields["hash"] = hmac.digest(key, text.encode(), "sha256").hex()
        return urlencode(fields)

    def test_invite(self):
        result = self.client.post(reverse("telegram"), {"init_data": self.payload()})
        self.assertEqual(result.url, reverse("room", args=["hello_1"]))
        self.assertEqual(self.client.session["display_name"], "Анна")

    def test_invalid_or_expired(self):
        for data in [
            self.payload(310),
            self.payload().replace("hello_1", "hello_2"),
            "invalid",
        ]:
            response = self.client.post(reverse("telegram"), {"init_data": data})
            self.assertContains(response, "не прошли проверку")
            self.assertNotIn("display_name", self.client.session)

    def test_menu_launch_and_account_change(self):
        path = reverse("telegram")
        result = self.client.post(path, {"init_data": self.payload(code="")})
        self.assertRedirects(result, reverse("home"))
        self.assertContains(self.client.get(reverse("home")), "cinema/telegram.js")
        session = self.client.session
        session["viewer"] = "previous-viewer"
        session.save()
        self.client.post(path, {"init_data": self.payload(user_id=456, code="")})
        self.assertNotIn("viewer", self.client.session)
        self.assertEqual(self.client.session["telegram_user"], 456)

    def test_mini_navigation_is_scoped_to_telegram_session(self):
        for url in [reverse("home"), reverse("catalog")]:
            page = self.client.get(url)
            self.assertNotContains(page, "cinema/mini.css")
            self.assertNotContains(page, 'id="screen-mode"')
        self.client.post(reverse("telegram"), {"init_data": self.payload(code="")})
        for url in [reverse("home"), reverse("catalog"), reverse("list")]:
            page = self.client.get(url)
            self.assertContains(page, '<body class="mini">')
            self.assertContains(page, "cinema/mini.css")
            self.assertContains(page, 'id="screen-mode" hidden')
            self.assertContains(page, 'aria-current="page"')

    def test_scoped_frame_policy_and_csrf(self):
        client = Client(enforce_csrf_checks=True)
        path = reverse("telegram")
        frame = {"HTTP_SEC_FETCH_DEST": "iframe", "secure": True}
        response = client.get(path, **frame)
        self.assertContains(response, "cinema/telegram.js")
        self.assertNotContains(response, "<script>")
        policy = response["Content-Security-Policy"]
        self.assertIn("https://telegram.org/js/telegram-web-app.js", policy)
        self.assertIn("frame-ancestors https://web.telegram.org", policy)
        self.assertNotIn("X-Frame-Options", response)
        self.assertEqual(response.cookies["movieswipe_csrf"]["samesite"], "None")
        data = {"init_data": self.payload(code="")}
        self.assertEqual(client.post(path, data, **frame).status_code, 403)
        data["csrfmiddlewaretoken"] = client.cookies["movieswipe_csrf"].value
        posted = client.post(path, data, HTTP_ORIGIN="https://testserver", **frame)
        self.assertEqual(posted.status_code, 302)
        self.assertEqual(posted.cookies["movieswipe_session"]["samesite"], "None")
        self.assertTrue(posted.cookies["movieswipe_session"]["secure"])
        for page in [client.get(reverse("admin:login")), Client().get("/")]:
            self.assertEqual(page["X-Frame-Options"], "DENY")
            self.assertIn("frame-ancestors 'none'", page["Content-Security-Policy"])
            self.assertNotContains(page, "telegram-web-app.js")

    def test_join_from_signed_invitation(self):
        from cinema.models import Room, Title

        Title.objects.create(media_type="movie", tmdb_id=1, name="Фильм", is_listed=True)
        owner = Client()
        room_url = owner.post(
            reverse("setup", args=["duo"]),
            {"media_type": "movie", "name": "Саша", "size": "5"},
        ).url
        code = Room.objects.get().code
        self.assertContains(
            owner.get(room_url), f"https://t.me/movieswipe_test_bot?startapp={code}"
        )
        guest = self.client.post(
            reverse("telegram"), {"init_data": self.payload(code=code)}, follow=True
        )
        self.assertEqual(guest.redirect_chain, [(room_url, 302)])
        self.assertEqual(guest.context["form"].initial["name"], "Анна")
        self.assertEqual(Room.objects.get().members.count(), 1)

    @override_settings(TELEGRAM_BOT_TOKEN="")
    def test_disabled_without_secret(self):
        self.assertEqual(self.client.get(reverse("telegram")).status_code, 404)

    def test_android_can_load_page_without_waiting_for_sdk(self):
        page = self.client.get(reverse("telegram"))
        self.assertContains(page, 'async id="telegram-sdk"')
        self.assertContains(page, 'id="launch-status"')
        self.assertContains(page, 'name="init_data"')
        self.assertContains(page, 'name="csrfmiddlewaretoken"')
        self.assertContains(page, 'href="/"')
