"""Small TMDB v3 client. Keep network I/O out of database transactions."""

import requests

from .quality import discovery_filters


class ImportFailure(Exception):
    pass


class TMDBClient:
    def __init__(self, token):
        if not token:
            raise ImportFailure("Укажите TMDB_TOKEN либо используйте --demo.")
        self.session = requests.Session()
        self.session.headers.update({"Authorization": f"Bearer {token}"})

    def get(self, path, *, optional=False, **params):
        try:
            response = self.session.get(
                "https://api.themoviedb.org/3/" + path,
                params={"language": "ru-RU", **params},
                timeout=(4, 10),
            )
            if optional and response.status_code == 404:
                return {}
            if response.status_code == 429:
                raise ImportFailure("Достигнут лимит TMDB. Повторите импорт позже.")
            response.raise_for_status()
            body = response.json()
        except requests.HTTPError as error:
            raise ImportFailure(
                f"Ошибка TMDB (HTTP {error.response.status_code})."
            ) from error
        except requests.RequestException as error:
            raise ImportFailure("Не удалось получить ответ TMDB.") from error
        except ValueError as error:
            raise ImportFailure("Некорректный JSON от TMDB.") from error
        if not isinstance(body, dict):
            raise ImportFailure("Неожиданный формат ответа TMDB.")
        return body

    def genres(self, kind):
        items = self.get(f"genre/{kind}/list").get("genres")
        if not isinstance(items, list):
            raise ImportFailure("Отсутствует список жанров.")
        names = {
            r["id"]: r["name"].strip()
            for r in items
            if isinstance(r, dict)
            and type(r.get("id")) is int
            and isinstance(r.get("name"), str)
            and r["name"].strip()
        }
        if not names:
            raise ImportFailure("TMDB вернул пустой справочник жанров.")
        return names

    def discover(self, kind, page):
        data = self.get(
            f"discover/{kind}",
            page=page,
            include_adult="false",
            sort_by="popularity.desc",
            **discovery_filters(kind),
        )
        rows = data.get("results")
        if not isinstance(rows, list) or data.get("page", page) != page:
            raise ImportFailure("Отсутствует список результатов.")
        return rows, data.get("total_pages")

    def page(self, kind, page):
        rows, _ = self.discover(kind, page)
        return rows

    def details(self, kind, external_id):
        return self.get(f"{kind}/{external_id}", optional=True)

    def episode_runtime(self, external_id):
        return self.get(f"tv/{external_id}/season/1/episode/1", optional=True).get("runtime")
