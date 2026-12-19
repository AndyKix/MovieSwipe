import secrets
import uuid

from django.db import models
from django.db.models import Q

from .services.images import BACKDROP, POSTER, image_url


def invite_code():
    return secrets.token_urlsafe(12)


class Media(models.TextChoices):
    MOVIE = "movie", "Фильмы"
    TV = "tv", "Сериалы"


class CatalogProgress(models.Model):
    media_type = models.CharField("Формат", max_length=5, choices=Media, primary_key=True)
    next_page = models.PositiveSmallIntegerField("Следующая страница")
    completed_on = models.DateField("Последний успешный обход")

    class Meta:
        verbose_name = "Прогресс импорта"
        verbose_name_plural = "Прогресс импорта"

    def __str__(self):
        return self.get_media_type_display()


class Viewer(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return str(self.pk)


class Genre(models.Model):
    media_type = models.CharField(max_length=5, choices=Media)
    tmdb_id = models.PositiveIntegerField()
    name = models.CharField(max_length=100)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["media_type", "tmdb_id"], name="genre_external_id"
            )
        ]
        ordering = ["name"]

    def __str__(self):
        return self.name


class ListedTitles(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(is_listed=True)


class Title(models.Model):
    objects = models.Manager()
    listed = ListedTitles()
    is_listed = models.BooleanField(default=False, verbose_name="В каталоге")
    vote_count = models.PositiveIntegerField(default=0)
    original_language = models.CharField(max_length=2, blank=True)
    countries = models.JSONField(default=list, blank=True)
    media_type = models.CharField(max_length=5, choices=Media)
    tmdb_id = models.PositiveIntegerField()
    name = models.CharField(max_length=300)
    overview = models.TextField(blank=True)
    poster_path = models.CharField(max_length=200, blank=True)
    backdrop_path = models.CharField(max_length=200, blank=True)
    release_date = models.DateField(null=True, blank=True)
    runtime_min = models.PositiveSmallIntegerField(null=True, blank=True)
    rating = models.FloatField(null=True, blank=True)
    genres = models.ManyToManyField(Genre, related_name="titles", blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    demo = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["media_type", "tmdb_id"], name="title_external_id"
            ),
            models.CheckConstraint(condition=Q(runtime_min__gt=0), name="positive_minutes"),
            models.CheckConstraint(condition=Q(rating__range=(0, 10)), name="rating_range"),
        ]

    def __str__(self):
        return self.name

    @property
    def duration(self):
        if not self.runtime_min:
            return "Длительность неизвестна"
        prefix = "1 серия · " if self.media_type == Media.TV else ""
        return f"{prefix}{self.runtime_min} мин"

    @property
    def poster(self):
        return image_url(POSTER, self.poster_path)

    @property
    def backdrop(self):
        return image_url(BACKDROP, self.backdrop_path)


class Room(models.Model):
    class Mode(models.TextChoices):
        SOLO = "solo", "Для себя"
        DUO = "duo", "Вдвоём"
        PARTY = "party", "С компанией"

    class State(models.TextChoices):
        LOBBY = "lobby", "Сбор участников"
        ACTIVE = "active", "Голосование"
        DONE = "done", "Результаты"

    class Result(models.TextChoices):
        BEST = "best", "Компромисс"
        ALL = "all", "Единогласно"

    code = models.CharField(max_length=20, unique=True, default=invite_code, editable=False)
    owner = models.ForeignKey(Viewer, on_delete=models.CASCADE)
    mode = models.CharField(max_length=8, choices=Mode)
    state = models.CharField(max_length=8, choices=State, default=State.LOBBY)
    media_type = models.CharField(max_length=5, choices=Media)
    filters = models.JSONField(default=dict)
    result_mode = models.CharField(max_length=8, choices=Result, default=Result.BEST)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def active_members(self):
        return self.members.filter(removed_at__isnull=True)

    def __str__(self):
        return self.code


class Participant(models.Model):
    room = models.ForeignKey(Room, related_name="members", on_delete=models.CASCADE)
    viewer = models.ForeignKey(Viewer, related_name="memberships", on_delete=models.CASCADE)
    display_name = models.CharField(max_length=32)
    removed_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["room", "viewer"], name="single_participation")
        ]

    def __str__(self):
        return self.display_name


class RoomTitle(models.Model):
    room = models.ForeignKey(Room, related_name="cards", on_delete=models.CASCADE)
    title = models.ForeignKey(Title, related_name="cards", on_delete=models.PROTECT)
    position = models.PositiveSmallIntegerField()
    rating_snapshot = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(fields=["room", "title"], name="unique_card"),
            models.UniqueConstraint(fields=["room", "position"], name="unique_position"),
        ]

    def __str__(self):
        return f"{self.room_id} · {self.title}"


class Vote(models.Model):
    class Choice(models.IntegerChoices):
        NO = 0, "Нет"
        MAYBE = 1, "Возможно"
        YES = 2, "Да"

    participant = models.ForeignKey(
        Participant, related_name="votes", on_delete=models.CASCADE
    )
    room_title = models.ForeignKey(RoomTitle, related_name="votes", on_delete=models.CASCADE)
    value = models.PositiveSmallIntegerField(choices=Choice)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["participant", "room_title"], name="one_vote"),
            models.CheckConstraint(condition=Q(value__in=[0, 1, 2]), name="valid_reaction"),
        ]
