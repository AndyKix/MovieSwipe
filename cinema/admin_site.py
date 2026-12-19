from django.conf import settings
from django.contrib import messages
from django.contrib.admin import AdminSite
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import redirect
from django.urls import path, reverse_lazy
from django.views.decorators.http import require_POST

from .models import CatalogProgress, DailyTraffic, Media, Room, Title, Vote
from .services.manual_refresh import refresh_status, request_refresh
from .services.metrics import most_liked, traffic_report

SECTIONS = {
    "Title": "Описания, рейтинги и постеры",
    "Genre": "Жанры для фильтров",
    "CatalogProgress": "Последний обход и новые страницы",
    "Room": "Подборки и ход голосования",
    "Participant": "Кто вошёл в комнату",
    "RoomTitle": "Порядок и рейтинг при старте",
    "Vote": "Ответы участников",
    "DailyTraffic": "Сайт и Telegram по дням",
    "Viewer": "Анонимные ID и даты создания",
    "User": "Учётные записи Django",
    "Group": "Наборы прав доступа",
}


class MovieSwipeAdminSite(AdminSite):
    site_header = site_title = "MovieSwipe"
    site_url = reverse_lazy("home")
    index_title = "Обзор"
    index_template = "admin/overview.html"

    def get_urls(self):
        return [
            path("refresh/", self.admin_view(require_POST(self.refresh)), name="refresh"),
            *super().get_urls(),
        ]

    def refresh(self, request):
        if not request.user.is_superuser:
            raise PermissionDenied
        if not settings.TMDB_TOKEN:
            messages.error(request, "Для импорта нужен токен TMDB.")
        elif request_refresh():
            messages.success(request, "Запрос на обновление передан в очередь.")
        else:
            messages.info(request, "Обновление уже запрошено.")
        return redirect("admin:index")

    def get_app_list(self, request, app_label=None):
        apps = super().get_app_list(request, app_label)
        order = {name: index for index, name in enumerate(SECTIONS)}
        for app in apps:
            for model in app["models"]:
                model["hint"] = SECTIONS.get(model["object_name"], "")
            app["models"].sort(key=lambda m: order.get(m["object_name"], len(order)))
        return apps

    def index(self, request, extra_context=None):
        response = super().index(request, extra_context)
        context = response.context_data
        # The overview must respect the same per-model permissions as each list.
        allowed = {
            model["model"]
            for app in context["app_list"]
            for model in app["models"]
            if model["admin_url"]
        }
        if Title in allowed:
            context["totals"] = Title.listed.aggregate(
                movies=Count("pk", filter=Q(media_type=Media.MOVIE)),
                series=Count("pk", filter=Q(media_type=Media.TV)),
            )
            context["recent_titles"] = Title.listed.order_by("-pk")[:6]
            context["blocked_count"] = Title.objects.filter(blocked=True).count()
        if DailyTraffic in allowed:
            context["traffic"] = traffic_report()
        if Vote in allowed and Title in allowed:
            context["favorites"] = most_liked()
        if request.user.is_superuser:
            context["refresh"] = refresh_status()
        if Room in allowed:
            context["room_count"] = Room.objects.count()
        if Vote in allowed:
            context["vote_count"] = Vote.objects.count()
        if CatalogProgress in allowed:
            context["imports"] = CatalogProgress.objects.order_by("media_type")
        return response
