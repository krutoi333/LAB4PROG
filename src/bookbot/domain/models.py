"""Сущности предметной области, независимые от Telegram и базы данных."""

from dataclasses import dataclass


class UserInputError(ValueError):
    """Ошибка пользовательского ввода."""


class CatalogError(Exception):
    """Каталог временно недоступен или вернул некорректный ответ."""


@dataclass(frozen=True)
class Book:
    key: str
    title: str
    authors: str
    year: int | None = None
    rating: float | None = None

    @property
    def url(self) -> str:
        return f"https://openlibrary.org{self.key}"


@dataclass(frozen=True)
class Settings:
    language: str = "all"
    limit: int = 5
