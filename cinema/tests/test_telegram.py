import hmac
import json
import time
from urllib.parse import urlencode

from django.test import TestCase, override_settings
from django.urls import reverse


@override_settings(TELEGRAM_BOT_NAME="movieswipe_test_bot", TELEGRAM_BOT_TOKEN="test-only")
class LaunchTests(TestCase):
    def payload(self, age=0):
        fields = {
            "user": json.dumps({"first_name": "Анна", "id": 123}),
            "auth_date": int(time.time()) - age,
            "start_param": "hello_1",
        }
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
