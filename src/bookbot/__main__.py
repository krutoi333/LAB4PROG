"""Точка сборки зависимостей и запуска long polling."""

import asyncio
import logging
import os

import aiosqlite
import httpx
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage, SimpleEventIsolation
from dotenv import load_dotenv

from bookbot.application.services import BookService
from bookbot.infrastructure.catalog import OpenLibraryCatalog
from bookbot.infrastructure.repository import SQLiteRepository
from bookbot.presentation.handlers import router


async def run() -> None:
    load_dotenv()
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise ValueError("Задайте BOT_TOKEN в .env (см. .env.example).")
    contact = os.getenv("OPENLIBRARY_CONTACT", "").strip()
    async with aiosqlite.connect(os.getenv("DATABASE_PATH", "books.sqlite3")) as db:
        repository = SQLiteRepository(db)
        await repository.initialize()
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(15),
            headers={"User-Agent": f"BookReferenceLab/1.0 {contact}".strip()},
        ) as client:
            service = BookService(OpenLibraryCatalog(client), repository)
            dispatcher = Dispatcher(
                storage=MemoryStorage(),
                events_isolation=SimpleEventIsolation(),
                service=service,
            )
            dispatcher.include_router(router)
            async with Bot(token) as bot:
                await dispatcher.start_polling(bot)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    # HTTP-логи могут содержать токен Telegram в URL.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        asyncio.run(run())
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc)) from exc
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
