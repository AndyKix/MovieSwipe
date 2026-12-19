from django.contrib.admin import AdminSite
from django.db.models import Count, Q
from django.urls import reverse_lazy

from .models import CatalogProgress, Media, Room, Title, Vote

SECTIONS = {
    "Title": "Описания, рейтинги и постеры",
    "Genre": "Жанры для фильтров",
    "CatalogProgress": "Последний обход и новые страницы",
    "Room": "Подборки и ход голосования",
    "Participant": "Кто вошёл в комнату",
    "RoomTitle": "Порядок и рейтинг при старте",
    "Vote": "Ответы участников",
    "Viewer": "Анонимные ID и даты создания",
    "User": "Учётные записи Django",
    "Group": "Наборы прав доступа",
}


class MovieSwipeAdminSite(AdminSite):
    site_header = site_title = "MovieSwipe"
    site_url = reverse_lazy("home")
    index_title = "Обзор"
    index_template = "admin/overview.html"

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
        if Room in allowed:
            context["room_count"] = Room.objects.count()
        if Vote in allowed:
            context["vote_count"] = Vote.objects.count()
        if CatalogProgress in allowed:
            context["imports"] = CatalogProgress.objects.order_by("media_type")
        return response
