"""HTTP-адаптер Open Library с ограничением частоты запросов."""

import asyncio
import re
import time

import httpx

from bookbot.domain.models import Book, CatalogError, SearchPage, Settings


class OpenLibraryCatalog:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client
        self._lock = asyncio.Lock()
        self._last_request = 0.0

    async def search(
        self, field: str, query: str, settings: Settings, page: int = 1
    ) -> SearchPage:
        params = {
            field: query,
            "limit": settings.limit,
            "page": page,
            "fields": "key,title,author_name,first_publish_year,ratings_average",
        }
        if settings.language != "all":
            params["q"] = f"language:{settings.language}"
        try:
            # Не более одного запроса в секунду для всех пользователей процесса.
            async with self._lock:
                await asyncio.sleep(max(0, 1 - (time.monotonic() - self._last_request)))
                self._last_request = time.monotonic()
                response = await self.client.get(
                    "https://openlibrary.org/search.json", params=params
                )
            response.raise_for_status()
            payload = response.json()
            docs = payload["docs"]
            total = payload.get("numFound", payload.get("num_found"))
            if type(total) is not int or total < 0:
                raise ValueError("Invalid total")
            if not isinstance(docs, list):
                raise ValueError("docs must be a list")
            books = []
            for doc in docs[: settings.limit]:
                key, title = doc.get("key"), doc.get("title")
                if not isinstance(key, str) or not re.fullmatch(r"/works/OL\d+W", key):
                    continue
                if not isinstance(title, str) or not title.strip():
                    continue
                authors = doc.get("author_name") or []
                if not isinstance(authors, list):
                    raise ValueError("Invalid authors")
                year = doc.get("first_publish_year")
                rating = doc.get("ratings_average")
                if year is not None and type(year) is not int:
                    raise ValueError("Invalid year")
                if rating is not None:
                    rating = float(rating)
                    if not 0 <= rating <= 5:
                        raise ValueError("Invalid rating")
                books.append(
                    Book(key, title[:500], ", ".join(authors)[:500], year, rating)
                )
            return SearchPage(books, total, page, settings.limit)
        except (
            httpx.HTTPError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
        ) as exc:
            raise CatalogError("Каталог недоступен. Повторите запрос позже.") from exc
