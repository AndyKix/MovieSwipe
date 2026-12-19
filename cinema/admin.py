from django.contrib import admin

from .models import Genre, Participant, Room, RoomTitle, Title, Viewer, Vote

admin.site.site_header = "MovieSwipe"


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


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ["code", "mode", "state", "created_at"]
    search_fields = ["code"]
    list_filter = ["state", "mode"]


@admin.register(Participant)
class ParticipantAdmin(admin.ModelAdmin):
    list_display = ["display_name", "room", "viewer"]
    search_fields = ["display_name", "room__code"]


@admin.register(RoomTitle)
class RoomTitleAdmin(admin.ModelAdmin):
    list_display = ["room", "title", "position", "rating_snapshot"]
    search_fields = ["room__code", "title__name"]


@admin.register(Vote)
class VoteAdmin(admin.ModelAdmin):
    list_display = ["participant", "room_title", "value", "updated_at"]
    search_fields = ["participant__display_name", "room_title__title__name"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
