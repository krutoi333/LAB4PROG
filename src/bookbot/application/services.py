"""Сценарии использования и проверка бизнес-ограничений."""

import re

from bookbot.application.ports import Catalog, Repository
from bookbot.domain.models import Book, Settings, UserInputError


def normalize_query(field: str, query: str) -> str:
    query = " ".join(query.split())
    if field not in {"title", "author", "isbn"}:
        raise UserInputError("Неизвестный способ поиска.")
    if field == "isbn":
        query = query.replace("-", "").replace(" ", "").upper()
        valid = False
        if re.fullmatch(r"[0-9]{9}[0-9X]", query):
            digits = [int(c) if c != "X" else 10 for c in query]
            valid = sum((10 - i) * d for i, d in enumerate(digits)) % 11 == 0
        elif re.fullmatch(r"97[89][0-9]{10}", query):
            valid = (
                sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(query)) % 10
                == 0
            )
        if not valid:
            raise UserInputError(
                "Укажите ISBN-10 или ISBN-13 с верной контрольной цифрой."
            )
    elif not 2 <= len(query) <= 200:
        raise UserInputError("Запрос должен содержать от 2 до 200 символов.")
    return query


class BookService:
    def __init__(self, catalog: Catalog, repository: Repository):
        self.catalog = catalog
        self.repository = repository

    async def search(self, user_id: int, field: str, query: str) -> list[Book]:
        query = normalize_query(field, query)
        settings = await self.repository.settings(user_id)
        books = await self.catalog.search(field, query, settings)
        await self.repository.remember(user_id, books)
        return books

    async def configure(self, user_id: int, language: str, limit: int) -> Settings:
        if language not in {"all", "rus", "eng"} or limit not in {3, 5, 10}:
            raise UserInputError("Формат: /settings all|rus|eng 3|5|10")
        settings = Settings(language, limit)
        await self.repository.save_settings(user_id, settings)
        return settings
