"""Validate the signed launch data before reading the invitation or name."""

import hashlib
import hmac
import json
import re
import time
from urllib.parse import parse_qsl

from django.conf import settings
from django.core.exceptions import ValidationError


def enabled():
    return bool(settings.TELEGRAM_BOT_NAME and settings.TELEGRAM_BOT_TOKEN)


def verify_launch(raw):
    invalid = ValidationError(
        "Ссылка устарела или данные не прошли проверку. Откройте приложение заново в Telegram."
    )
    try:
        pairs = parse_qsl(raw, strict_parsing=True, keep_blank_values=True, max_num_fields=30)
        fields = dict(pairs)
        if not enabled() or len(fields) != len(pairs):
            raise invalid
        signature = fields.pop("hash")
        check = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
        secret = hmac.digest(
            b"WebAppData", settings.TELEGRAM_BOT_TOKEN.encode(), hashlib.sha256
        )
        expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise invalid
        if not -30 <= time.time() - int(fields["auth_date"]) <= 300:
            raise invalid
        user = json.loads(fields["user"])
        user_id = user["id"]
        if type(user_id) is not int or user_id < 1:
            raise invalid
        name = user["first_name"]
        code = fields.get("start_param", "")
        if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{0,20}", code):
            raise invalid
        return name.strip()[:32], code, user_id
    except (ValueError, TypeError, KeyError) as error:
        raise invalid from error
