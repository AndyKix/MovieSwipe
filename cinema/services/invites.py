import segno
from django.conf import settings

from . import telegram


def invitation(url, code):
    """Use the browser URL so the camera works without Telegram installed."""
    qr = segno.make_qr(url, error="m")
    links = {"invite": url, "invite_qr": qr.png_data_uri(scale=8, border=4)}
    if telegram.enabled():
        links["telegram_link"] = f"https://t.me/{settings.TELEGRAM_BOT_NAME}?startapp={code}"
    return links
