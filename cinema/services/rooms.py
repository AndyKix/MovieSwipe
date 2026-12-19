from collections import Counter

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone

from cinema.models import Room, RoomTitle, Title, Vote

from .catalog import candidates


class RoomError(Exception):
    """A recoverable change in room state."""


def create(viewer, mode, data):
    queryset = candidates(data)
    if mode == Room.Mode.SOLO:
        queryset = queryset.exclude(watched_by=viewer)
        seen = Vote.objects.filter(
            participant__viewer=viewer, participant__room__mode=mode
        ).values("room_title__title_id")
        if queryset.exclude(pk__in=seen).exists():
            queryset = queryset.exclude(pk__in=seen)
    deck = list(queryset.order_by("?")[: data["size"]])
    if not deck:
        if mode == Room.Mode.SOLO:
            raise RoomError(
                "Ничего не нашлось. Измените фильтры или снимите отметку "
                "«Уже смотрел» в «Моём списке»."
            )
        raise RoomError(
            "Ничего не нашлось. Уберите один из фильтров или выберите другой жанр."
        )
    with transaction.atomic():
        room = Room.objects.create(
            owner=viewer,
            mode=mode,
            media_type=data["media_type"],
            filters={
                "size": data["size"],
                "genres": [g.pk for g in data["genres"]],
                "rating": data["rating"],
                "minutes": data["minutes"],
            },
            state=Room.State.ACTIVE if mode == Room.Mode.SOLO else Room.State.LOBBY,
        )
        room.members.create(viewer=viewer, display_name=data.get("name", "Я"))
        RoomTitle.objects.bulk_create(
            [
                RoomTitle(
                    room=room, title=title, position=index, rating_snapshot=title.rating
                )
                for index, title in enumerate(deck, 1)
            ]
        )
    return room


def locked(code):
    return get_object_or_404(Room.objects.select_for_update(), code=code)


def check_owner(room, viewer):
    if viewer.pk != room.owner_id:
        raise PermissionDenied


def can_join(room):
    return room.state == Room.State.LOBBY and (
        room.mode == Room.Mode.PARTY or room.active_members.count() < 2
    )


@transaction.atomic
def join(code, viewer, name):
    room = locked(code)
    existing = room.members.filter(viewer=viewer).first()
    if existing:
        if existing.removed_at:
            raise RoomError("Организатор исключил вас из комнаты.")
        return
    if not can_join(room):
        raise RoomError("Эта комната уже закрыта для новых зрителей.")
    room.members.create(viewer=viewer, display_name=name)


@transaction.atomic
def start(code, viewer):
    room = locked(code)
    check_owner(room, viewer)
    if room.state != Room.State.LOBBY or room.active_members.count() < 2:
        raise RoomError("Для старта нужны минимум два участника в открытой комнате.")
    room.state = Room.State.ACTIVE
    room.save(update_fields=["state"])


@transaction.atomic
def remove_member(code, viewer, participant):
    room = locked(code)
    check_owner(room, viewer)
    if room.mode == Room.Mode.SOLO or room.state == Room.State.DONE:
        raise RoomError("Состав этой комнаты изменить нельзя.")
    member = get_object_or_404(room.active_members, pk=participant)
    if member.viewer_id == room.owner_id:
        raise RoomError("Организатор должен остаться в комнате.")
    member.removed_at = timezone.now()
    member.save(update_fields=["removed_at"])
    if room.state == Room.State.ACTIVE:
        if room.active_members.count() == 1:
            room.state = Room.State.LOBBY
            room.save(update_fields=["state"])
        else:
            finish_if_complete(room)


@transaction.atomic
def change_result(code, viewer, mode):
    room = locked(code)
    check_owner(room, viewer)
    if room.state != Room.State.DONE or room.mode == Room.Mode.SOLO:
        raise RoomError("Режим доступен только в результатах группы.")
    room.result_mode = mode
    room.save(update_fields=["result_mode"])


@transaction.atomic
def skip_watched(code, viewer, card):
    room = locked(code)
    if room.mode != Room.Mode.SOLO or room.owner_id != viewer.pk:
        raise PermissionDenied
    item = get_object_or_404(room.cards, pk=card, title__in=Title.listed.all())
    if item.skipped:
        return
    if room.state != Room.State.ACTIVE or item.votes.exists():
        raise RoomError("Эта карточка уже закрыта.")
    viewer.watched.add(item.title_id)
    # This round keeps its progress even if the viewer later clears the mark.
    item.skipped = True
    item.save(update_fields=["skipped"])
    finish_if_complete(room)


@transaction.atomic
def vote(code, viewer, card, value):
    room = locked(code)
    member = get_object_or_404(room.active_members, viewer=viewer)
    item = get_object_or_404(room.cards, pk=card, skipped=False, title__in=Title.listed.all())
    if room.state != Room.State.ACTIVE:
        if member.votes.filter(room_title=item, value=value).exists():
            return
        raise RoomError("Голосование закрыто.")
    Vote.objects.update_or_create(
        participant=member, room_title=item, defaults={"value": value}
    )
    finish_if_complete(room)


def finish_if_complete(room):
    total = room.cards.filter(title__in=Title.listed.all(), skipped=False).count()
    votes = Vote.objects.filter(
        participant__room=room,
        participant__removed_at__isnull=True,
        room_title__title__in=Title.listed.all(),
    )
    if not total or (
        room.state == Room.State.ACTIVE
        and votes.count() == room.active_members.count() * total
    ):
        room.state = Room.State.DONE
        room.save(update_fields=["state"])


def progress(room):
    total = room.cards.filter(title__in=Title.listed.all()).count()
    members = list(
        room.active_members.annotate(
            answered=Count("votes", filter=Q(votes__room_title__title__in=Title.listed.all()))
        ).order_by("id")
    )
    if room.mode == Room.Mode.SOLO and members:
        members[0].answered += room.cards.filter(
            skipped=True, title__in=Title.listed.all()
        ).count()
    names = Counter(m.display_name for m in members)
    for position, person in enumerate(members, 1):
        person.label = person.display_name
        if names[person.display_name] > 1:
            person.label += f" · №{position}"
    roster = ",".join(str(m.pk) for m in members)
    finished = sum(m.answered == total for m in members)
    return {
        "members": members,
        "total": total,
        "finished": finished,
        "can_start": len(members) >= 2,
        "revision": f"{room.state}:{room.result_mode}:{total}:{roster}",
    }


def current_card(room, member, edit):
    votes = member.votes.filter(room_title__title__in=Title.listed.all())
    previous = votes.order_by("-updated_at").first()
    deck = (
        room.cards.filter(title__in=Title.listed.all())
        .select_related("title")
        .prefetch_related("title__genres")
    )
    pending = deck.filter(skipped=False).exclude(pk__in=votes.values("room_title_id"))
    card = deck.get(pk=previous.room_title_id) if edit and previous else pending.first()
    return {
        "card": card,
        "position": deck.filter(position__lte=card.position).count() if card else None,
        "previous": previous,
        "editing": bool(edit and previous),
    }
