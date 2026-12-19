from django.contrib import admin
from django.utils.html import format_html

from .models import (
    CatalogProgress,
    Genre,
    Media,
    Participant,
    Room,
    RoomTitle,
    Title,
    Viewer,
    Vote,
)


@admin.register(CatalogProgress)
class CatalogProgressAdmin(admin.ModelAdmin):
    list_display = ["media_type", "next_page", "completed_on"]
    search_fields = ["media_type"]
    readonly_fields = list_display

    def has_add_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Title)
class TitleAdmin(admin.ModelAdmin):
    list_display = ["summary", "rating", "vote_count", "is_listed", "demo"]
    list_display_links = ["summary"]
    list_per_page = 30
    ordering = ["-pk"]
    search_help_text = "Поиск по названию или ID в TMDB"
    fieldsets = (
        (
            "Карточка",
            {
                "description": "Импорт из TMDB может заменить ручные правки. Публикацию определяют правила отбора.",
                "fields": (
                    "name",
                    "media_type",
                    "tmdb_id",
                    "overview",
                    "release_date",
                    "runtime_min",
                    "genres",
                ),
            },
        ),
        (
            "Данные TMDB",
            {
                "fields": (
                    "rating",
                    "vote_count",
                    "original_language",
                    "countries",
                    "is_listed",
                    "demo",
                    "updated_at",
                )
            },
        ),
        ("Изображения", {"fields": ("cover", "poster_path", "backdrop_path")}),
    )

    @admin.display(description="Постер")
    def cover(self, obj):
        if not obj or not obj.poster:
            return "—"
        return format_html(
            '<img class="ms-cover" loading="lazy" src="{}" width="32" height="48" alt="{}">',
            obj.poster,
            obj.name,
        )

    @admin.display(description="Название", ordering="name")
    def summary(self, obj):
        kind = "Фильм" if obj.media_type == Media.MOVIE else "Сериал"
        year = f" · {obj.release_date.year}" if obj.release_date else ""
        return format_html(
            '<span class="ms-title">{}<span>{}<small>{}{}</small></span></span>',
            self.cover(obj) if obj.poster else "",
            obj.name,
            kind,
            year,
        )

    search_fields = ["name", "=tmdb_id"]
    list_filter = ["is_listed", "media_type", "demo"]
    readonly_fields = [
        "cover",
        "updated_at",
        "is_listed",
        "countries",
        "original_language",
        "vote_count",
    ]
    filter_horizontal = ["genres"]


@admin.register(Genre)
class GenreAdmin(admin.ModelAdmin):
    list_display = ["name", "media_type", "tmdb_id"]
    search_fields = ["name"]


@admin.register(Viewer)
class ViewerAdmin(admin.ModelAdmin):
    list_display = ["id", "created_at"]
    search_fields = ["id"]


class MemberInline(admin.TabularInline):
    model = Participant
    fields = ("display_name", "viewer", "removed_at")
    readonly_fields = fields
    verbose_name_plural = "Участники"
    can_delete = False
    extra = 0

    def has_add_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("viewer")


class CardInline(admin.TabularInline):
    model = RoomTitle
    fields = ("position", "title", "rating_snapshot")
    readonly_fields = fields
    verbose_name_plural = "Карточки раунда"
    can_delete = False
    extra = 0

    def has_add_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("title", "room")


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ["code", "mode", "media_type", "state", "created_at"]
    search_fields = ["code", "members__display_name"]
    inlines = [MemberInline, CardInline]
    readonly_fields = ["code", "created_at"]
    search_help_text = "Поиск по коду комнаты или имени участника"
    raw_id_fields = ["owner"]
    list_filter = ["state", "mode"]


@admin.register(Participant)
class ParticipantAdmin(admin.ModelAdmin):
    list_display = ["display_name", "room", "viewer", "removed_at"]
    readonly_fields = ["removed_at"]
    list_select_related = ["room", "viewer"]
    list_filter = [("removed_at", admin.EmptyFieldListFilter)]
    search_fields = ["display_name", "room__code"]


@admin.register(RoomTitle)
class RoomTitleAdmin(admin.ModelAdmin):
    list_display = ["room", "title", "position", "rating_snapshot"]
    search_fields = ["room__code", "title__name"]
    list_select_related = ["room", "title"]


@admin.register(Vote)
class VoteAdmin(admin.ModelAdmin):
    list_display = ["participant", "room_title", "value", "updated_at"]
    search_fields = [
        "participant__display_name",
        "room_title__title__name",
        "participant__room__code",
    ]
    list_select_related = ["participant", "room_title__title", "room_title__room"]
    search_help_text = "Поиск по имени, названию фильма или коду комнаты"
    list_filter = [
        "value",
        "participant__room__mode",
        ("participant__removed_at", admin.EmptyFieldListFilter),
    ]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
