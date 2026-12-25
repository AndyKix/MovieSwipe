import re
from collections import Counter
from datetime import date
from pathlib import Path

from django.db import transaction

from cinema.models import Genre, Media, Room, RoomTitle, Title

from .editorial import edit_movie
from .images import image_path
from .quality import EXCLUDED_GENRES, MIN_RATING, approved_fields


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


def refresh_title(client, kind, key, names):
    row = client.details(kind, key)
    fields = approved_fields(row, kind) if row.get("id") == key else None
    poster = image_path(row.get("poster_path"))
    if fields and poster:
        ids = fields.pop("genre_ids")
        genres = {i: names[i] for i in ids if i in names}
        existing = Title.objects.filter(media_type=kind, tmdb_id=key, demo=False).first()
        previous = existing.runtime_min if existing else None
        if kind == Media.TV:
            runtime = previous or client.episode_runtime(key)
        else:
            runtime = row.get("runtime")
        if type(runtime) is not int or not 0 < runtime < 32768:
            runtime = previous
        if genres and (kind == Media.TV or (runtime and runtime >= 60)):
            fields["overview"], runtime = edit_movie(kind, key, fields["overview"], runtime)
            fields.update(
                runtime_min=runtime,
                poster_path=poster,
                backdrop_path=image_path(row.get("backdrop_path")),
                is_listed=True,
                demo=False,
            )
            return store_title(kind, key, fields, genres)

    Title.objects.filter(media_type=kind, tmdb_id=key).update(is_listed=False)
    return "skipped"


def sync_catalog(client, pages, *, review=False):
    counts = import_titles(client, pages, review=review)
    reconcile_rooms()
    return counts


def reconcile_rooms():
    from .rooms import finish_if_complete

    # A removed card may have been the last one waiting for votes.
    affected = Room.objects.exclude(state=Room.State.DONE).filter(
        cards__in=RoomTitle.objects.exclude(title__in=Title.listed.all())
    )
    for room in affected.distinct():
        finish_if_complete(room)


def valid_id(row):
    key = row.get("id") if isinstance(row, dict) else None
    return type(key) is int and 0 < key < 2**31


def refresh_rows(client, kind, names, rows, seen, counts):
    for row in rows:
        if not valid_id(row) or row["id"] in seen:
            counts["skipped"] += 1
            continue
        key = row["id"]
        seen.add(key)
        counts[refresh_title(client, kind, key, names)] += 1


def import_titles(client, pages, *, review):
    counts = Counter()
    for kind in Media.values:
        names = client.genres(kind)
        seen = set()
        for page in range(1, pages + 1):
            refresh_rows(client, kind, names, client.page(kind, page), seen, counts)

        # Review legacy records once. On later runs recheck published titles even
        # when they have dropped off the discovery pages.
        if review:
            old = Title.objects.filter(rating__gte=MIN_RATING[kind]).exclude(
                genres__tmdb_id__in=EXCLUDED_GENRES
            )
        else:
            old = Title.listed.all()
        keys = set(old.filter(media_type=kind).values_list("tmdb_id", flat=True))
        for key in sorted(keys - seen):
            counts[refresh_title(client, kind, key, names)] += 1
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
        if (
            Title.objects.filter(media_type=kind, tmdb_id=key)
            .exclude(demo=True, is_listed=False)
            .exists()
        ):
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
            is_listed=True,
        )
        counts[
            store_title(kind, key, fields, {int(i): GENRES[int(i)] for i in ids.split()})
        ] += 1
    reconcile_rooms()
    return counts


def candidates(data):
    titles = Title.listed.filter(media_type=data["media_type"])
    if data["genres"]:
        # DISTINCT and random ordering together can repeat a multi-genre title.
        matching = titles.filter(genres__in=data["genres"]).values("pk")
        titles = titles.filter(pk__in=matching)
    if data["rating"] is not None:
        titles = titles.filter(rating__gte=data["rating"])
    if data["minutes"]:
        titles = titles.filter(runtime_min__lte=data["minutes"])
    return titles


def featured_movies(titles):
    return titles.filter(media_type=Media.MOVIE).exclude(backdrop_path="").order_by("pk")[:3]


def homepage_catalog():
    titles = Title.listed.defer("overview")
    movies = titles.filter(media_type=Media.MOVIE)
    features = list(featured_movies(titles))
    # Show featured titles first, once each.
    other_movies = movies.exclude(pk__in=[t.pk for t in features]).order_by(
        "-vote_count", "pk"
    )
    series = titles.filter(media_type=Media.TV).order_by("-vote_count", "pk")
    limit = 18
    return {
        "titles": features
        + list(other_movies[: limit - len(features)])
        + list(series[:limit]),
        "features": features,
        "total": titles.count(),
    }


def browse_titles(*, q, kind):
    titles = Title.listed.defer("overview").order_by("-rating", "-vote_count", "pk")
    if kind:
        titles = titles.filter(media_type=kind)
    if q:
        # SQLite LIKE ignores case only for ASCII. Match literal Cyrillic text too.
        titles = titles.filter(name__iregex=re.escape(q))
    return titles
