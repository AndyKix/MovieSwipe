"""Small, reviewable corrections to known Russian TMDB records."""

from cinema.models import Media

MOVIE_TEXT = {
    313369: (("успех, начинает", "успех начинает"),),
    693134: (("дома Атрейдесов, Пол", "дома Атрейдесов Пол"),),
    24428: (
        ("глава «Щ.И.Т.’а»", "глава организации «Щ.И.Т.»"),
        ("придется", "придётся"),
        ("человечество ждет", "человечество ждёт"),
    ),
}


def edit_movie(kind, key, overview, minutes):
    if kind == Media.MOVIE:
        for old, new in MOVIE_TEXT.get(key, ()):
            overview = overview.replace(old, new)
        # Theatrical edition, https://www.the-numbers.com/movie/Avengers-The-(2012)
        if key == 24428 and minutes == 137:
            minutes = 143
    return overview, minutes
