from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand

from cinema.services.manual_refresh import finish_refresh


class Command(BaseCommand):
    help = "Выполнить заявку на ручное обновление каталога"

    def handle(self, *args, **options):
        if not (settings.REFRESH_DIR / "pending").exists():
            return
        try:
            # Manual import refreshes current titles without moving daily cursors.
            call_command("sync_titles", pages=10, stdout=self.stdout, stderr=self.stderr)
        except Exception:
            finish_refresh("Ошибка обновления. Проверьте журнал movieswipe-refresh.")
            raise
        finish_refresh("Ручное обновление завершено")
