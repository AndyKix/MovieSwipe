"""Daily popular titles, rotating discovery pages and rolling weekly reviews."""

from collections import Counter
from datetime import timedelta

from django.utils import timezone

from cinema.models import CatalogProgress, Media, Title

from .catalog import reconcile_rooms, refresh_rows, refresh_title, valid_id
from .tmdb import ImportFailure

POPULAR_PAGES = 10
EXTRA_PAGES = 5
FIRST_EXTRA = POPULAR_PAGES + 1
REVIEW_AGE = timedelta(days=7)


def sync_daily(client, report, *, today=None):
    today = today or timezone.localdate()
    counts = Counter()
    try:
        for kind in Media.values:
            progress = CatalogProgress.objects.filter(media_type=kind).first()
            if progress and progress.completed_on >= today:
                report(f"{kind} — уже обработано за {today}")
                continue
            start = progress.next_page if progress else FIRST_EXTRA
            next_page = sync_format(client, kind, start, today, counts, report)
            # Never advance on a partial batch. Replaying title upserts is safe.
            CatalogProgress.objects.update_or_create(
                media_type=kind, defaults={"next_page": next_page, "completed_on": today}
            )
    finally:
        reconcile_rooms()
    return counts


def sync_format(client, kind, start, today, counts, report):
    names = client.genres(kind)
    if not names:
        raise ImportFailure(f"Пустой список жанров для {kind}.")
    seen = set()

    def process(page):
        rows, total = client.discover(kind, page)
        if type(total) is not int or total < 1 or not rows or not all(map(valid_id, rows)):
            raise ImportFailure(f"Некорректная выдача TMDB для {kind}, страница {page}.")
        refresh_rows(client, kind, names, rows, seen, counts)
        return total

    total = process(1)
    popular = min(POPULAR_PAGES, total)
    for page in range(2, popular + 1):
        process(page)

    # TMDB popularity changes between runs. Read the current end from page one.
    if start > total:
        start = FIRST_EXTRA
    last = min(start + EXTRA_PAGES - 1, total)
    for page in range(start, last + 1):
        process(page)
    next_page = last + 1 if last < total else FIRST_EXTRA

    # A title seen in discovery already has fresh details. Spread old reviews
    # across days instead of rechecking the entire archive on the same night.
    due = Title.listed.filter(media_type=kind, updated_at__date__lte=today - REVIEW_AGE)
    keys = set(due.values_list("tmdb_id", flat=True)) - seen
    for key in sorted(keys):
        counts[refresh_title(client, kind, key, names)] += 1
    extra = f"{start}–{last}" if last >= start else "нет"
    report(
        f"{kind} — популярные 1–{popular}, дополнительно {extra} из {total}, "
        f"проверено старых {len(keys)}, следующая страница {next_page}"
    )
    return next_page
