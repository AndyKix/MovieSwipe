from collections import defaultdict
from statistics import mean

from django.db.models import F

from cinema.models import Media, Room, Title, Vote


def personal_list(viewer, kind=None):
    votes = Vote.objects.filter(
        participant__viewer=viewer,
        participant__room__mode=Room.Mode.SOLO,
        room_title__title__in=Title.listed.all(),
    )
    if kind:
        votes = votes.filter(room_title__title__media_type=kind)
    latest = {}
    for vote in (
        votes.select_related("room_title__title")
        .prefetch_related("room_title__title__genres")
        .order_by("-updated_at", "-pk")
    ):
        latest.setdefault(vote.room_title.title, vote.value)
    return latest


def watched_ids(viewer):
    if not viewer:
        return set()
    return set(Title.listed.filter(watched_by=viewer).values_list("pk", flat=True))


def to_watch(history, watched):
    return [
        t for t, value in history.items() if value == Vote.Choice.YES and t.pk not in watched
    ]


def recommendations(viewer, kind):
    history = personal_list(viewer, kind)
    watched = watched_ids(viewer)
    return {
        "likes": to_watch(history, watched),
        "watched_ids": watched,
        **suggest(kind, history, watched),
    }


def has_preferences(votes):
    return len(votes) >= 3 and any(votes.values())


def list_sections(viewer):
    history = personal_list(viewer) if viewer else {}
    watched = watched_ids(viewer)
    sections = []
    ready = False
    for kind, label in Media.choices:
        votes = {t: v for t, v in history.items() if t.media_type == kind}
        if has_preferences(votes):
            ready = True
            result = suggest(kind, votes, watched)
            if result["personal"]:
                sections.append((label, result["suggestions"]))
    return {
        "likes": to_watch(history, watched),
        "watched_ids": watched,
        "watched": Title.listed.filter(pk__in=watched)
        .prefetch_related("genres")
        .order_by("name"),
        "sections": sections,
        "ready": ready,
    }


def suggest(kind, history, watched):
    unseen = (
        Title.listed.filter(media_type=kind)
        .exclude(pk__in=watched | {t.pk for t in history})
        .prefetch_related("genres")
        .order_by(F("rating").desc(nulls_last=True), "pk")
    )
    weights = defaultdict(list)
    for title, value in history.items():
        for genre in title.genres.all():
            weights[genre].append(value)
    scores = {g: mean(values) / Vote.Choice.YES for g, values in weights.items()}
    ranked = []
    if has_preferences(history):
        for title in unseen:
            known = [g for g in title.genres.all() if g in scores]
            if not known:
                continue
            best = max(known, key=scores.get)
            if not scores[best]:
                continue
            score = mean(scores[g] for g in known)
            title.reason = f"{best.name} · {round(scores[best] * 100)}%"
            ranked.append((score, title))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return {
        "suggestions": [t for _, t in ranked[:6]] or list(unseen[:6]),
        "personal": bool(ranked),
    }
