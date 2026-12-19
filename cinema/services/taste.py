from collections import Counter, defaultdict
from statistics import mean

from cinema.models import Vote

from .recommendations import personal_list, watched_ids


def group_score(name, items):
    points = sum(value for _, value in items)
    return {
        "name": name,
        "total": len(items),
        "percent": round(100 * points / (Vote.Choice.YES * len(items)), 1),
        "items": [(title, Vote.Choice(value).label) for title, value in items],
    }


def taste_report(viewer, kind=None):
    history = personal_list(viewer, kind) if viewer else {}
    if not history:
        return {"total": 0}
    watched = watched_ids(viewer)
    genres = defaultdict(list)
    decades = defaultdict(list)
    ratings = []
    picks = []
    for title, value in history.items():
        for genre in title.genres.all():
            genres[genre.name].append((title, value))
        if title.release_date:
            decade = title.release_date.year // 10 * 10
            decades[decade].append((title, value))
        if value == Vote.Choice.YES and title.pk not in watched:
            picks.append(title)
            if title.rating is not None:
                ratings.append(title.rating)

    reactions = Counter(history.values())
    yes = reactions[Vote.Choice.YES]
    maybe = reactions[Vote.Choice.MAYBE]
    total = len(history)
    return {
        "total": total,
        "yes": yes,
        "maybe": maybe,
        "no": reactions[Vote.Choice.NO],
        "picks": picks[:4],
        "rating": mean(ratings) if ratings else None,
        "rated": len(ratings),
        "genres": sorted(
            (group_score(name, items) for name, items in genres.items()),
            key=lambda row: (-row["percent"], -row["total"], row["name"]),
        ),
        "decades": [
            group_score(f"{year}-е", decades[year]) for year in sorted(decades, reverse=True)
        ],
    }
