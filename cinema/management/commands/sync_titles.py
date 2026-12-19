from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from cinema.services.catalog import seed_catalog, sync_catalog
from cinema.services.schedule import sync_daily
from cinema.services.tmdb import ImportFailure, TMDBClient


class Command(BaseCommand):
    help = "Обновить фильмы и сериалы из TMDB или добавить примеры без токена"

    def add_arguments(self, parser):
        modes = parser.add_mutually_exclusive_group()
        modes.add_argument("--demo", action="store_true")
        modes.add_argument(
            "--scheduled", action="store_true", help="Ежедневный обход каталога"
        )
        modes.add_argument(
            "--review", action="store_true", help="Проверить также старый каталог"
        )
        parser.add_argument("--pages", type=int, choices=range(1, 11))

    def handle(self, *args, **options):
        if options["scheduled"] and options["pages"]:
            raise CommandError("Число страниц для --scheduled задаётся расписанием.")
        try:
            if options["demo"]:
                counts = seed_catalog()
            elif options["scheduled"]:
                counts = sync_daily(TMDBClient(settings.TMDB_TOKEN), self.stdout.write)
            else:
                counts = sync_catalog(
                    TMDBClient(settings.TMDB_TOKEN),
                    options["pages"] or 1,
                    review=options["review"],
                )
        except ImportFailure as error:
            raise CommandError(str(error)) from error
        self.stdout.write(
            "Добавлено: {created}, обновлено: {updated}, пропущено: {skipped}".format_map(
                counts
            )
        )
        if not options["demo"]:
            call_command("cache_images", stdout=self.stdout, stderr=self.stderr)
