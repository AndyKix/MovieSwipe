from django.contrib import admin
from django.urls import reverse_lazy

from .models import CatalogProgress, Genre, Participant, Room, RoomTitle, Title, Viewer, Vote

admin.site.site_header = "MovieSwipe"
admin.site.site_title = "MovieSwipe"
admin.site.index_title = "Управление сервисом"
admin.site.site_url = reverse_lazy("home")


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
    list_display = ["name", "media_type", "rating", "vote_count", "is_listed", "demo"]
    search_fields = ["name", "=tmdb_id"]
    list_filter = ["is_listed", "media_type", "demo"]
    readonly_fields = ["is_listed", "countries", "original_language", "vote_count"]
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
        return super().get_queryset(request).select_related("title")


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ["code", "mode", "media_type", "state", "created_at"]
    search_fields = ["code", "members__display_name"]
    inlines = [MemberInline, CardInline]
    readonly_fields = ["created_at"]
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
    list_select_related = ["participant", "room_title__title"]
    list_filter = [
        "value",
        "participant__room__mode",
        ("participant__removed_at", admin.EmptyFieldListFilter),
    ]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
