"""A single pending file wakes the restricted systemd worker on the VPS."""

from django.conf import settings
from django.utils import timezone


def request_refresh():
    settings.REFRESH_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        (settings.REFRESH_DIR / "pending").touch(exist_ok=False)
    except FileExistsError:
        return False
    return True


def refresh_status():
    root = settings.REFRESH_DIR
    if (root / "pending").exists():
        return {
            "busy": True,
            "text": "Обновление в очереди или выполняется. Обновите страницу через пару минут.",
        }
    try:
        message = (root / "result").read_text(encoding="utf-8")
    except FileNotFoundError:
        message = ""
    return {"busy": False, "text": message}


def finish_refresh(message):
    root = settings.REFRESH_DIR
    now = timezone.localtime().strftime("%d.%m %H:%M UTC")
    temp = root / "result.tmp"
    temp.write_text(f"{now} · {message}", encoding="utf-8")
    temp.replace(root / "result")
    (root / "pending").unlink(missing_ok=True)
