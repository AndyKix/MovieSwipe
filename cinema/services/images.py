"""MovieSwipe image URLs and bounded, atomic downloads from the TMDB image host."""

import re
from pathlib import Path
from tempfile import NamedTemporaryFile

import requests
from django.conf import settings
from django.urls import reverse

POSTER = "w500"
BACKDROP = "w1280"
FORMATS = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
MAX_BYTES = 4 * 1024 * 1024


def image_path(value):
    if isinstance(value, str) and re.fullmatch(
        r"/[a-zA-Z0-9_-]{1,150}\.(jpg|png|webp)", value
    ):
        return value
    return ""


def image_url(size, path):
    return reverse("artwork", args=[size, path[1:]]) if image_path(path) else ""


def cache_file(size, filename):
    if size not in (POSTER, BACKDROP) or not image_path("/" + filename):
        raise ValueError("Invalid image name or size")
    return settings.IMAGE_CACHE / size / filename


def valid_image(data, mime):
    if mime == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9")
    if mime == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n") and data[-8:-4] == b"IEND"
    return data.startswith(b"RIFF") and data[8:12] == b"WEBP" and len(data) > 12


def download_image(client, size, filename):
    target = cache_file(size, filename)
    mime = FORMATS[target.suffix[1:]]
    url = f"https://image.tmdb.org/t/p/{size}/{filename}"
    with client.get(url, stream=True, timeout=(3, 5), allow_redirects=False) as response:
        if (
            response.status_code != 200
            or response.headers.get("Content-Type", "").split(";")[0] != mime
        ):
            return False
        data = bytearray()
        for chunk in response.iter_content(65536):
            if len(data) + len(chunk) > MAX_BYTES:
                return False
            data.extend(chunk)
    if not valid_image(data, mime):
        return False

    target.parent.mkdir(parents=True, exist_ok=True)
    # Readers must never see a partially written poster.
    tmp = NamedTemporaryFile(dir=target.parent, delete=False)
    pending = Path(tmp.name)
    try:
        with tmp:
            tmp.write(data)
        pending.replace(target)
    finally:
        pending.unlink(missing_ok=True)
    return True


def find_image(size, filename):
    from cinema.models import Title

    try:
        target = cache_file(size, filename)
    except ValueError:
        return None
    if target.is_file():
        return target
    # A cold cache may only fetch a path supplied by the published catalog.
    field = "poster_path" if size == POSTER else "backdrop_path"
    if not Title.listed.filter(**{field: "/" + filename}).exists():
        return None
    try:
        with requests.Session() as client:
            if download_image(client, size, filename):
                return target
    except OSError:
        # Includes requests.RequestException. The UI can still show the title.
        pass
    return None
