from time import time

import requests
from django.conf import settings
from django.core.management.base import BaseCommand

from cinema.models import Title
from cinema.services.catalog import featured_movies
from cinema.services.images import BACKDROP, POSTER, cache_file, download_image, image_path


class Command(BaseCommand):
    help = "Загрузить недостающие постеры и фоны главной страницы"

    def handle(self, *args, **options):
        posters = Title.listed.values_list("poster_path", flat=True)
        backgrounds = featured_movies(Title.listed.all()).values_list(
            "backdrop_path", flat=True
        )
        with requests.Session() as client:
            for size, paths in [(BACKDROP, backgrounds), (POSTER, posters)]:
                names = {p[1:] for p in paths if image_path(p)}
                saved = failed = consecutive_errors = 0
                for name in sorted(names):
                    if cache_file(size, name).is_file():
                        continue
                    try:
                        if download_image(client, size, name):
                            saved += 1
                            consecutive_errors = 0
                            continue
                    except OSError as exc:
                        self.stderr.write(f"{name} — {type(exc).__name__}")
                    failed += 1
                    consecutive_errors += 1
                    if consecutive_errors == 5:
                        self.stderr.write(
                            f"{size} — прерываем загрузку после пяти ошибок подряд"
                        )
                        break
                self.stdout.write(
                    f"{size} — всего {len(names)}, загружено {saved}, ошибок {failed}"
                )
                # Keep recently replaced artwork for already opened pages.
                cutoff = time() - 7 * 86400
                for file in (settings.IMAGE_CACHE / size).glob("*"):
                    if (
                        file.name not in names
                        and image_path("/" + file.name)
                        and file.stat().st_mtime < cutoff
                    ):
                        file.unlink(missing_ok=True)
