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
        seen = set()
        for page in range(1, pages + 1):
            for row in client.page(kind, page):
                fields = parse_row(row, kind)
                if fields is None or row["id"] in seen:
                    counts["skipped"] += 1
                    continue
                key = row["id"]
                seen.add(key)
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
                if type(runtime) is int and 0 < runtime < 32768:
                    fields["runtime_min"] = runtime
                else:
                    fields["runtime_min"] = existing.runtime_min if existing else None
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


def homepage_catalog():
    titles = Title.objects.prefetch_related("genres")
    movies = titles.filter(media_type=Media.MOVIE)
    features = list(movies.exclude(backdrop_path="").order_by("pk")[:3])
    # Each featured title needs a matching details dialog in the shelf.
    other_movies = movies.exclude(pk__in=[t.pk for t in features]).order_by("-pk")
    series = titles.filter(media_type=Media.TV).order_by("-pk")
    limit = 18
    return {
        "titles": features
        + list(other_movies[: limit - len(features)])
        + list(series[:limit]),
        "features": features,
        "total": titles.count(),
    }


def browse_titles(*, q, kind):
    titles = Title.objects.prefetch_related("genres").order_by("-pk")
    if kind:
        titles = titles.filter(media_type=kind)
    if q:
        # SQLite LIKE ignores case only for ASCII. Match literal Cyrillic text too.
        titles = titles.filter(name__iregex=re.escape(q))
    return titles
