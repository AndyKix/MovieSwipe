from collections import defaultdict
from statistics import mean

from django.db.models import F

from cinema.models import Room, Title, Vote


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


def recommendations(viewer, kind):
    history = personal_list(viewer, kind)
    likes = [title for title, value in history.items() if value == Vote.Choice.YES]
    unseen = (
        Title.listed.filter(media_type=kind)
        .exclude(pk__in=[t.pk for t in history])
        .prefetch_related("genres")
        .order_by(F("rating").desc(nulls_last=True), "pk")
    )
    weights = defaultdict(list)
    for title, value in history.items():
        for genre in title.genres.all():
            weights[genre].append(value)
    scores = {g: mean(values) / Vote.Choice.YES for g, values in weights.items()}
    ranked = []
    if len(history) >= 3 and any(history.values()):
        for title in unseen:
            known = [g for g in title.genres.all() if g in scores]
            if not known:
                continue
            best = max(known, key=scores.get)
            if not scores[best]:
                continue
            title.reason = (
                f"{best.name} · «Да» {weights[best].count(2)} из {len(weights[best])}"
            )
            ranked.append((mean(scores[g] for g in known), title))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return {
        "likes": likes,
        "suggestions": [t for _, t in ranked[:6]] or list(unseen[:6]),
        "personal": bool(ranked),
    }
