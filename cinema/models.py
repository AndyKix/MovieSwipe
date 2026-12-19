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
    watched = models.ManyToManyField(
        "Title", related_name="watched_by", verbose_name="Уже смотрел", blank=True
    )
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField("Дата создания", auto_now_add=True)

    class Meta:
        verbose_name = "зритель"
        verbose_name_plural = "зрители"

    def __str__(self):
        return str(self.pk)


class Genre(models.Model):
    media_type = models.CharField("Формат", max_length=5, choices=Media)
    tmdb_id = models.PositiveIntegerField(
        "ID в TMDB",
    )
    name = models.CharField("Название", max_length=100)

    class Meta:
        verbose_name = "жанр"
        verbose_name_plural = "жанры"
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
        return super().get_queryset().filter(is_listed=True, blocked=False)


class Title(models.Model):
    objects = models.Manager()
    listed = ListedTitles()
    is_listed = models.BooleanField(default=False, verbose_name="Прошёл отбор")
    blocked = models.BooleanField(
        "В чёрном списке",
        default=False,
        help_text="Скрывает карточку из каталога, комнат и рекомендаций. Импорт сохранит блокировку.",
    )
    vote_count = models.PositiveIntegerField("Оценок в TMDB", default=0)
    original_language = models.CharField("Язык оригинала", max_length=2, blank=True)
    countries = models.JSONField("Страны производства", default=list, blank=True)
    media_type = models.CharField("Формат", max_length=5, choices=Media)
    tmdb_id = models.PositiveIntegerField(
        "ID в TMDB",
    )
    name = models.CharField("Название", max_length=300)
    overview = models.TextField("Описание", blank=True)
    poster_path = models.CharField("Путь к постеру", max_length=200, blank=True)
    backdrop_path = models.CharField("Путь к фону", max_length=200, blank=True)
    release_date = models.DateField("Дата премьеры", null=True, blank=True)
    runtime_min = models.PositiveSmallIntegerField("Длительность, мин", null=True, blank=True)
    rating = models.FloatField("Рейтинг TMDB", null=True, blank=True)
    genres = models.ManyToManyField(
        Genre, verbose_name="Жанры", related_name="titles", blank=True
    )
    updated_at = models.DateTimeField("Дата обновления", auto_now=True)
    demo = models.BooleanField("Демоверсия", default=False)

    class Meta:
        verbose_name = "фильм или сериал"
        verbose_name_plural = "фильмы и сериалы"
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

    code = models.CharField(
        "Код комнаты", max_length=20, unique=True, default=invite_code, editable=False
    )
    owner = models.ForeignKey(Viewer, verbose_name="Организатор", on_delete=models.CASCADE)
    mode = models.CharField("Режим", max_length=8, choices=Mode)
    state = models.CharField("Этап", max_length=8, choices=State, default=State.LOBBY)
    media_type = models.CharField("Формат", max_length=5, choices=Media)
    filters = models.JSONField("Фильтры", default=dict)
    result_mode = models.CharField(
        "Правило выбора", max_length=8, choices=Result, default=Result.BEST
    )
    created_at = models.DateTimeField("Дата создания", auto_now_add=True)

    @property
    def active_members(self):
        return self.members.filter(removed_at__isnull=True)

    class Meta:
        verbose_name = "комната"
        verbose_name_plural = "комнаты"

    def __str__(self):
        return self.code


class Participant(models.Model):
    room = models.ForeignKey(
        Room, verbose_name="Комната", related_name="members", on_delete=models.CASCADE
    )
    viewer = models.ForeignKey(
        Viewer, verbose_name="Зритель", related_name="memberships", on_delete=models.CASCADE
    )
    display_name = models.CharField("Имя", max_length=32)
    removed_at = models.DateTimeField(
        "Дата исключения", null=True, blank=True, editable=False
    )

    class Meta:
        verbose_name = "участник"
        verbose_name_plural = "участники"
        constraints = [
            models.UniqueConstraint(fields=["room", "viewer"], name="single_participation")
        ]

    def __str__(self):
        return self.display_name


class RoomTitle(models.Model):
    skipped = models.BooleanField("Пропущено без оценки", default=False, editable=False)
    room = models.ForeignKey(
        Room, verbose_name="Комната", related_name="cards", on_delete=models.CASCADE
    )
    title = models.ForeignKey(
        Title, verbose_name="Фильм или сериал", related_name="cards", on_delete=models.PROTECT
    )
    position = models.PositiveSmallIntegerField(
        "Позиция",
    )
    rating_snapshot = models.FloatField("Рейтинг на старте", null=True, blank=True)

    class Meta:
        verbose_name = "карточка раунда"
        verbose_name_plural = "карточки раунда"
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(fields=["room", "title"], name="unique_card"),
            models.UniqueConstraint(fields=["room", "position"], name="unique_position"),
        ]

    def __str__(self):
        return f"{self.room.code} · {self.title}"


class Vote(models.Model):
    class Choice(models.IntegerChoices):
        NO = 0, "Нет"
        MAYBE = 1, "Возможно"
        YES = 2, "Да"

    participant = models.ForeignKey(
        Participant, verbose_name="Участник", related_name="votes", on_delete=models.CASCADE
    )
    room_title = models.ForeignKey(
        RoomTitle,
        verbose_name="Карточка раунда",
        related_name="votes",
        on_delete=models.CASCADE,
    )
    value = models.PositiveSmallIntegerField("Ответ", choices=Choice)
    updated_at = models.DateTimeField("Дата обновления", auto_now=True)

    class Meta:
        verbose_name = "голос"
        verbose_name_plural = "голоса"
        constraints = [
            models.UniqueConstraint(fields=["participant", "room_title"], name="one_vote"),
            models.CheckConstraint(condition=Q(value__in=[0, 1, 2]), name="valid_reaction"),
        ]

    def __str__(self):
        return f"{self.participant} · {self.room_title.title} · {self.get_value_display()}"


class DailyTraffic(models.Model):
    day = models.DateField("Дата", primary_key=True)
    web_sessions = models.PositiveIntegerField("Сессии сайта", default=0)
    telegram_sessions = models.PositiveIntegerField("Сессии Telegram", default=0)
    web_views = models.PositiveIntegerField("Просмотры сайта", default=0)
    telegram_views = models.PositiveIntegerField("Просмотры Telegram", default=0)

    class Meta:
        verbose_name = "статистика за день"
        verbose_name_plural = "посещаемость"
        ordering = ["-day"]

    def __str__(self):
        return self.day.strftime("%d.%m.%Y")
