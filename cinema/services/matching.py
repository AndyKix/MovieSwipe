from django.db.models import Count, F, Q, Sum

from cinema.models import Room, Vote


class MatchEngine:
    def __init__(self, room):
        self.room = room
        self.people = room.active_members.count()

    def scores(self):
        return (
            self.room.cards.filter(
                title__is_listed=True, votes__participant__removed_at__isnull=True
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
