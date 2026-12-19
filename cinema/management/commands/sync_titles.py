from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from cinema.services.catalog import seed_catalog, sync_catalog
from cinema.services.tmdb import ImportFailure, TMDBClient


class Command(BaseCommand):
    help = "Обновить фильмы и сериалы из TMDB или добавить примеры без токена"

    def add_arguments(self, parser):
        modes = parser.add_mutually_exclusive_group()
        modes.add_argument("--demo", action="store_true")
        modes.add_argument(
            "--review", action="store_true", help="Проверить также старый каталог"
        )
        parser.add_argument("--pages", type=int, default=1, choices=range(1, 11))

    def handle(self, *args, **options):
        try:
            counts = (
                seed_catalog()
                if options["demo"]
                else sync_catalog(
                    TMDBClient(settings.TMDB_TOKEN),
                    options["pages"],
                    review=options["review"],
                )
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
