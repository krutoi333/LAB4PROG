"""SQLite: настройки, просмотренные книги и избранное пользователя."""

import asyncio
import json
from dataclasses import asdict

import aiosqlite

from bookbot.domain.models import Book, Settings


class SQLiteRepository:
    def __init__(self, connection: aiosqlite.Connection):
        self.connection = connection
        self._lock = asyncio.Lock()

    async def initialize(self) -> None:
        await self.connection.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS settings (
                user_id INTEGER PRIMARY KEY,
                language TEXT NOT NULL CHECK(language IN ('all', 'rus', 'eng')),
                result_limit INTEGER NOT NULL CHECK(result_limit IN (3, 5, 10))
            );
            CREATE TABLE IF NOT EXISTS seen_books (
                user_id INTEGER NOT NULL, book_key TEXT NOT NULL,
                book TEXT NOT NULL, PRIMARY KEY(user_id, book_key)
            );
            CREATE TABLE IF NOT EXISTS favorites (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL, book_key TEXT NOT NULL,
                book TEXT NOT NULL, UNIQUE(user_id, book_key)
            );
            INSERT OR IGNORE INTO seen_books(user_id, book_key, book)
                SELECT user_id, book_key, book FROM favorites;
        """)
        await self.connection.commit()

    async def settings(self, user_id: int) -> Settings:
        async with self.connection.execute(
            "SELECT language, result_limit FROM settings WHERE user_id=?", (user_id,)
        ) as cursor:
            row = await cursor.fetchone()
        return Settings(*row) if row else Settings()

    async def save_settings(self, user_id: int, settings: Settings) -> None:
        async with self._lock:
            await self.connection.execute(
                "INSERT OR REPLACE INTO settings VALUES (?, ?, ?)",
                (user_id, settings.language, settings.limit),
            )
            await self.connection.commit()

    async def remember(self, user_id: int, books: list[Book]) -> None:
        async with self._lock:
            # ID книги сохраняется независимо от страницы: старые кнопки безопасны.
            await self.connection.executemany(
                "INSERT OR REPLACE INTO seen_books VALUES (?, ?, ?)",
                [(user_id, book.key, json.dumps(asdict(book), ensure_ascii=False))
                 for book in books],
            )
            await self.connection.commit()

    async def set_favorite(self, user_id: int, key: str, selected: bool) -> bool:
        async with self._lock:
            if selected:
                async with self.connection.execute(
                    "SELECT book FROM seen_books WHERE user_id=? AND book_key=?",
                    (user_id, key),
                ) as cursor:
                    row = await cursor.fetchone()
                if row is None:
                    return False
                await self.connection.execute(
                    "INSERT OR IGNORE INTO favorites(user_id, book_key, book) "
                    "VALUES (?, ?, ?)", (user_id, key, row[0]),
                )
            else:
                await self.connection.execute(
                    "DELETE FROM favorites WHERE user_id=? AND book_key=?",
                    (user_id, key),
                )
            await self.connection.commit()
            return True

    async def favorites(self, user_id: int) -> list[Book]:
        async with self.connection.execute(
            "SELECT book FROM favorites WHERE user_id=? ORDER BY id", (user_id,)
        ) as cursor:
            return [Book(**json.loads(row[0])) for row in await cursor.fetchall()]
