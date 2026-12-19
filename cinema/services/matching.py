from collections import Counter, defaultdict
from itertools import combinations

from django.db.models import Count, F, Q, Sum

from cinema.models import Room, Title, Vote


class MatchEngine:
    def __init__(self, room):
        self.room = room
        self.people = room.active_members.count()

    def scores(self):
        return (
            self.room.cards.filter(
                title__in=Title.listed.all(), votes__participant__removed_at__isnull=True
            )
            .select_related("title")
            .annotate(
                responses=Count("votes"),
                points=Sum("votes__value"),
                yes=Count("votes", filter=Q(votes__value=Vote.Choice.YES)),
                maybe=Count("votes", filter=Q(votes__value=Vote.Choice.MAYBE)),
                no=Count("votes", filter=Q(votes__value=Vote.Choice.NO)),
            )
        )

    def rank(self):
        if self.room.state != Room.State.DONE or not self.people:
            return []
        rows = self.scores().filter(responses=self.people, yes__gt=0)
        if self.room.result_mode == Room.Result.ALL:
            rows = rows.filter(yes=self.people)
        ordered = rows.order_by(
            "-points", "no", F("rating_snapshot").desc(nulls_last=True), "position"
        )
        results = list(ordered)
        for card in results:
            percent = 100 * card.points / (Vote.Choice.YES * self.people)
            card.percent = f"{percent:.1f}".removesuffix(".0").replace(".", ",")
        return results

    def compatibility(self, members):
        """Compare reactions, independently of the movie ranking and its mode."""
        if self.room.state != Room.State.DONE or self.room.mode == Room.Mode.SOLO:
            return []
        votes = Vote.objects.filter(
            participant__room=self.room,
            participant__removed_at__isnull=True,
            room_title__room=self.room,
            room_title__title__in=Title.listed.all(),
        ).values_list("participant_id", "room_title_id", "value")
        answers = defaultdict(dict)
        for person, card, value in votes:
            answers[person][card] = value

        pairs = []
        for left, right in combinations(members, 2):
            a, b = answers[left.pk], answers[right.pk]
            common = a.keys() & b.keys()
            if not common:
                continue
            gaps = Counter(abs(a[key] - b[key]) for key in common)
            score = (2 * gaps[0] + gaps[1]) / (2 * len(common))
            pairs.append(
                {
                    "left": left.label,
                    "right": right.label,
                    "total": len(common),
                    "equal": gaps[0],
                    "close": gaps[1],
                    "opposite": gaps[2],
                    "shared_likes": sum(
                        a[key] == b[key] == Vote.Choice.YES for key in common
                    ),
                    "percent": round(100 * score, 1),
                }
            )
        return sorted(pairs, key=lambda pair: pair["percent"], reverse=True)
