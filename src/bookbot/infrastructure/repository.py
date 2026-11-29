"""SQLite: настройки, последние результаты и избранные книги пользователя."""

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
            CREATE TABLE IF NOT EXISTS recent (
                user_id INTEGER PRIMARY KEY, books TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS favorites (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL, book_key TEXT NOT NULL,
                book TEXT NOT NULL, UNIQUE(user_id, book_key)
            );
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
            await self.connection.execute(
                "INSERT OR REPLACE INTO recent VALUES (?, ?)",
                (
                    user_id,
                    json.dumps([asdict(book) for book in books], ensure_ascii=False),
                ),
            )
            await self.connection.commit()

    async def add_favorite(self, user_id: int, number: int) -> bool:
        async with self._lock:
            async with self.connection.execute(
                "SELECT books FROM recent WHERE user_id=?", (user_id,)
            ) as cursor:
                row = await cursor.fetchone()
            books = json.loads(row[0]) if row else []
            if not 1 <= number <= len(books):
                return False
            book = books[number - 1]
            await self.connection.execute(
                "INSERT OR IGNORE INTO favorites(user_id, book_key, book) "
                "VALUES (?,?,?)",
                (user_id, book["key"], json.dumps(book, ensure_ascii=False)),
            )
            await self.connection.commit()
            return True

    async def favorites(self, user_id: int) -> list[Book]:
        async with self.connection.execute(
            "SELECT book FROM favorites WHERE user_id=? ORDER BY id", (user_id,)
        ) as cursor:
            return [Book(**json.loads(row[0])) for row in await cursor.fetchall()]

    async def remove_favorite(self, user_id: int, number: int) -> bool:
        async with self._lock:
            async with self.connection.execute(
                "SELECT id FROM favorites WHERE user_id=? ORDER BY id LIMIT 1 OFFSET ?",
                (user_id, max(0, number - 1)),
            ) as cursor:
                row = await cursor.fetchone()
            if row is None or number < 1:
                return False
            await self.connection.execute("DELETE FROM favorites WHERE id=?", (row[0],))
            await self.connection.commit()
            return True
