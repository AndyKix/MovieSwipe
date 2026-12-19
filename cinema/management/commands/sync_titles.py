from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from cinema.services.catalog import seed_catalog, sync_catalog
from cinema.services.tmdb import ImportFailure, TMDBClient


class Command(BaseCommand):
    help = "Обновить фильмы и сериалы из TMDB или добавить примеры без токена"

    def add_arguments(self, parser):
        parser.add_argument("--demo", action="store_true")
        parser.add_argument("--pages", type=int, default=1, choices=range(1, 11))

    def handle(self, *args, **options):
        try:
            counts = (
                seed_catalog()
                if options["demo"]
                else sync_catalog(TMDBClient(settings.TMDB_TOKEN), options["pages"])
            )
        except ImportFailure as error:
            raise CommandError(str(error)) from error
        self.stdout.write(
            "Добавлено: {created}, обновлено: {updated}, пропущено: {skipped}".format_map(
                counts
            )
        )
