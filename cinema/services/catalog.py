import re
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from django.db import transaction
from django.utils import timezone

from cinema.models import Genre, Media, Title


def image_path(value):
    return (
        value
        if isinstance(value, str) and re.fullmatch(r"/[\w-]{1,150}\.(jpg|png|webp)", value)
        else ""
    )


def parse_row(row, kind):
    if not isinstance(row, dict) or row.get("adult"):
        return None
    name = row.get("title" if kind == Media.MOVIE else "name")
    key = row.get("id")
    ids = row.get("genre_ids")
    if (
        type(key) is not int
        or not 0 < key < 2**31
        or not isinstance(name, str)
        or not name.strip()
        or not isinstance(ids, list)
        or not all(type(i) is int for i in ids)
    ):
        return None
    rating = row.get("vote_average")
    if (
        type(rating) not in (int, float)
        or not 0 <= rating <= 10
        or row.get("vote_count") == 0
    ):
        rating = None
    try:
        released = date.fromisoformat(
            row.get("release_date" if kind == Media.MOVIE else "first_air_date")
        )
    except (ValueError, TypeError):
        released = None
    return dict(
        name=name.strip()[:300],
        rating=rating,
        release_date=released,
        poster_path=image_path(row.get("poster_path")),
        backdrop_path=image_path(row.get("backdrop_path")),
        overview=row["overview"] if isinstance(row.get("overview"), str) else "",
    )


@transaction.atomic
def store_title(kind, key, fields, genres):
    title, created = Title.objects.update_or_create(
        media_type=kind, tmdb_id=key, defaults=fields
    )
    title.genres.set(
        [
            Genre.objects.update_or_create(
                media_type=kind, tmdb_id=i, defaults={"name": name}
            )[0]
            for i, name in genres.items()
        ]
    )
    return "created" if created else "updated"


def sync_catalog(client, pages):
    counts = Counter()
    for kind in Media.values:
        names = client.genres(kind)
        for page in range(1, pages + 1):
            for row in client.page(kind, page):
                fields = parse_row(row, kind)
                if fields is None:
                    counts["skipped"] += 1
                    continue
                key = row["id"]
                existing = Title.objects.filter(
                    media_type=kind, tmdb_id=key, demo=False
                ).first()
                if (
                    existing
                    and existing.runtime_min
                    and existing.updated_at > timezone.now() - timedelta(days=1)
                ):
                    runtime = existing.runtime_min
                else:
                    runtime = client.runtime(kind, key)
                fields["runtime_min"] = (
                    runtime if type(runtime) is int and 0 < runtime < 32768 else None
                )
                fields["demo"] = False
                genres = {i: names[i] for i in row["genre_ids"] if i in names}
                counts[store_title(kind, key, fields, genres)] += 1
    return counts


def seed_catalog():
    from cinema.demo_data import BACKDROPS, GENRES

    counts = Counter()
    for line in (
        (Path(__file__).parents[1] / "demo.txt").read_text(encoding="utf-8").splitlines()
    ):
        if not line:
            continue
        kind, key, name, year, minutes, rating, poster, ids, overview = line.split("|")
        key = int(key)
        if Title.objects.filter(media_type=kind, tmdb_id=key).exists():
            counts["skipped"] += 1
            continue
        fields = dict(
            name=name,
            runtime_min=int(minutes),
            rating=float(rating),
            release_date=date(int(year), 1, 1),
            poster_path=image_path("/" + poster + ".jpg"),
            backdrop_path=BACKDROPS.get(key, ""),
            overview=overview,
            demo=True,
        )
        counts[
            store_title(kind, key, fields, {int(i): GENRES[int(i)] for i in ids.split()})
        ] += 1
    return counts


def candidates(data):
    titles = Title.objects.filter(media_type=data["media_type"])
    if data["genres"]:
        # DISTINCT and random ordering together can repeat a multi-genre title.
        matching = titles.filter(genres__in=data["genres"]).values("pk")
        titles = titles.filter(pk__in=matching)
    if data["rating"] is not None:
        titles = titles.filter(rating__gte=data["rating"])
    if data["minutes"]:
        titles = titles.filter(runtime_min__lte=data["minutes"])
    return titles
