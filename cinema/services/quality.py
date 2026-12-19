"""Publication rules shared by discovery and the local catalog."""

import re
from datetime import date

from cinema.models import Media

# Animation, documentary, made-for-TV films, kids, news, reality, soaps and talk shows.
EXCLUDED_GENRES = {16, 99, 10770, 10762, 10763, 10764, 10766, 10767}
# Every origin and production country must be on the list, including co-productions.
ALLOWED_COUNTRIES = frozenset(
    "US AD AL AT BA BE BG BY CH CY CZ DE DK EE ES FI FR GB GR HR HU IE IS IT LI LT LU "
    "LV MC MD ME MK MT NL NO PL PT RO RS SE SI SK SM UA VA XK".split()
)
MIN_RATING = {Media.MOVIE: 7.0, Media.TV: 7.5}
MIN_VOTES = {Media.MOVIE: 1000, Media.TV: 500}


def discovery_filters(kind):
    date_field = "primary_release_date" if kind == Media.MOVIE else "first_air_date"
    return {
        "vote_average.gte": MIN_RATING[kind],
        "vote_count.gte": MIN_VOTES[kind],
        "without_genres": ",".join(map(str, sorted(EXCLUDED_GENRES))),
        f"{date_field}.lte": date.today().isoformat(),
    }


def approved_fields(row, kind):
    """Use full details since discovery lacks movie production countries and TV type."""
    if not row or row.get("adult") is not False:
        return None
    language = row.get("original_language")
    origins = row.get("origin_country")
    producers = row.get("production_countries")
    if (
        not isinstance(language, str)
        or not re.fullmatch("[a-z]{2}", language)
        or language in {"ru", "ko"}
        or not isinstance(origins, list)
        or not origins
        or not isinstance(producers, list)
        or not all(isinstance(item, dict) for item in producers)
    ):
        return None
    countries = origins + [item.get("iso_3166_1") for item in producers]
    if not countries or not all(
        isinstance(c, str) and re.fullmatch("[A-Z]{2}", c) for c in countries
    ):
        return None
    if not set(countries).issubset(ALLOWED_COUNTRIES):
        return None
    genres = row.get("genres")
    if (
        not isinstance(genres, list)
        or not genres
        or not all(isinstance(g, dict) and type(g.get("id")) is int for g in genres)
    ):
        return None
    ids = {g["id"] for g in genres}
    if ids & EXCLUDED_GENRES:
        return None
    if kind == Media.TV and row.get("type") not in ("Scripted", "Miniseries"):
        return None
    name = row.get("title" if kind == Media.MOVIE else "name")
    description = row.get("overview")
    rating, votes = row.get("vote_average"), row.get("vote_count")
    try:
        released = date.fromisoformat(
            row.get("release_date" if kind == Media.MOVIE else "first_air_date")
        )
    except (ValueError, TypeError):
        return None
    if (
        released > date.today()
        or type(rating) not in (int, float)
        or not MIN_RATING[kind] <= rating <= 10
        or type(votes) is not int
        or votes < MIN_VOTES[kind]
        or not isinstance(name, str)
        or not re.search("[А-Яа-яЁёA-Za-z0-9]", name)
        or re.search(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", name)
        or not isinstance(description, str)
        or not re.search("[А-Яа-яЁё]", description)
    ):
        return None
    return {
        "name": name.strip()[:300],
        "rating": rating,
        "vote_count": votes,
        "original_language": language,
        "countries": sorted(set(countries)),
        "release_date": released,
        "overview": description.strip(),
        "genre_ids": ids,
    }
