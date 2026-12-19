from datetime import timedelta

from django.db.models import Count, F, Q
from django.utils import timezone

from cinema.models import DailyTraffic, Media, Title, Vote


def record_page(session):
    today = timezone.localdate()
    channel = "telegram" if session.get("telegram_user") else "web"
    marker = f"traffic_{channel}"
    first = session.get(marker) != today.isoformat()
    views = f"{channel}_views"
    updates = {views: F(views) + 1}
    if first:
        sessions = f"{channel}_sessions"
        updates[sessions] = F(sessions) + 1
    if not DailyTraffic.objects.filter(day=today).update(**updates):
        DailyTraffic.objects.get_or_create(day=today)
        DailyTraffic.objects.filter(day=today).update(**updates)
    if first:
        session[marker] = today.isoformat()


def traffic_report():
    today = timezone.localdate()
    start = today - timedelta(days=13)
    rows = DailyTraffic.objects.filter(day__range=(start, today)).in_bulk()
    first_record = DailyTraffic.objects.order_by("day").values_list("day", flat=True).first()
    days = []
    for offset in range(14):
        day = start + timedelta(days=offset)
        row = rows.get(day, DailyTraffic(day=day))
        days.append(
            {
                "day": day,
                "measured": bool(first_record and day >= first_record),
                "web": row.web_sessions,
                "telegram": row.telegram_sessions,
                "total": row.web_sessions + row.telegram_sessions,
            }
        )
    peak = max(1, max(d["total"] for d in days))
    for day in days:
        for channel in ("web", "telegram"):
            day[channel + "_height"] = round(100 * day[channel] / peak, 2)
    return {
        "days": days,
        "web": sum(d["web"] for d in days),
        "telegram": sum(d["telegram"] for d in days),
        "web_views": sum(r.web_views for r in rows.values()),
        "telegram_views": sum(r.telegram_views for r in rows.values()),
    }


def most_liked():
    return (
        Title.listed.filter(media_type=Media.MOVIE)
        .annotate(
            likes=Count(
                "cards__votes__participant__viewer",
                filter=Q(
                    cards__votes__value=Vote.Choice.YES,
                    cards__votes__participant__removed_at__isnull=True,
                ),
                distinct=True,
            )
        )
        .filter(likes__gt=0)
        .order_by("-likes", "name", "pk")[:5]
    )
