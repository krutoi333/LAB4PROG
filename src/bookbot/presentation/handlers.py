"""Событийный слой aiogram: команды, клавиатура и диалоговый ввод."""

import logging
import sqlite3

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import KeyboardButton, Message, ReplyKeyboardMarkup

from bookbot.application.services import BookService
from bookbot.domain.models import Book, CatalogError, UserInputError

router = Router()
router.message.filter(F.chat.type == "private")
logger = logging.getLogger(__name__)
HELP = """Книжный справочник — Open Library
/search название — поиск книги (или просто отправьте название)
/author имя — поиск по автору
/isbn номер — поиск по ISBN-10/13
/settings — показать настройки
/settings rus 5 — язык издания all/rus/eng и число результатов 3/5/10
/save N — сохранить книгу из последней выдачи
/favorites — избранное
/remove N — удалить книгу из избранного
/cancel — отменить диалог
/help — справка
Рейтинг Open Library может отсутствовать и отличается от Goodbooks-10k."""
KEYBOARD = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="По названию"), KeyboardButton(text="По автору")],
        [KeyboardButton(text="По ISBN"), KeyboardButton(text="Избранное")],
    ],
    resize_keyboard=True,
)


class Search(StatesGroup):
    query = State()


def format_book(book: Book, index: int) -> str:
    rating = f"{book.rating:.2f}/5" if book.rating is not None else "нет данных"
    return (
        f"{index}. {book.title}\nАвтор: {book.authors or 'неизвестен'}\n"
        f"Первое издание: {book.year if book.year is not None else 'неизвестно'}\n"
        f"Рейтинг: {rating}\n{book.url}"
    )


async def send_books(message: Message, books: list[Book]) -> None:
    if not books:
        await message.answer("Книги не найдены.")
    for index, book in enumerate(books, 1):
        await message.answer(
            format_book(book, index), link_preview_options={"is_disabled": True}
        )


@router.message(Command("start", "help"))
async def help_command(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(HELP, reply_markup=KEYBOARD)


@router.message(Command("cancel"))
async def cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Ввод отменён.", reply_markup=KEYBOARD)


@router.message(Command("settings"))
async def settings(message: Message, service: BookService) -> None:
    args = message.text.split()[1:]
    if args:
        if len(args) != 2 or not args[1].isdigit():
            raise UserInputError("Формат: /settings all|rus|eng 3|5|10")
        result = await service.configure(message.from_user.id, args[0], int(args[1]))
    else:
        result = await service.repository.settings(message.from_user.id)
    await message.answer(
        f"Язык издания: {result.language}; результатов: {result.limit}."
    )


@router.message(Command("favorites"))
@router.message(F.text == "Избранное")
async def favorites(message: Message, service: BookService) -> None:
    await send_books(message, await service.repository.favorites(message.from_user.id))


@router.message(Command("save", "remove"))
async def change_favorite(message: Message, service: BookService) -> None:
    parts = message.text.split()
    if len(parts) != 2 or not parts[1].isdigit() or not 1 <= int(parts[1]) <= 10000:
        raise UserInputError(
            "Укажите положительный номер книги: /save 1 или /remove 1."
        )
    remove = parts[0].split("@")[0] == "/remove"
    action = (
        service.repository.remove_favorite
        if remove
        else service.repository.add_favorite
    )
    success = await action(message.from_user.id, int(parts[1]))
    await message.answer(
        ("Удалено." if remove else "Сохранено в избранное.")
        if success
        else "Нет книги с таким номером."
    )


@router.message(F.text.in_({"По названию", "По автору", "По ISBN"}))
async def begin_search(message: Message, state: FSMContext) -> None:
    field = {"По названию": "title", "По автору": "author", "По ISBN": "isbn"}
    await state.set_state(Search.query)
    await state.update_data(field=field[message.text])
    await message.answer("Введите запрос. Для отмены: /cancel")


@router.message(Command("search", "author", "isbn"))
async def search_command(
    message: Message, state: FSMContext, service: BookService
) -> None:
    parts = message.text.split(maxsplit=1)
    field = {"/search": "title", "/author": "author", "/isbn": "isbn"}[
        parts[0].split("@")[0]
    ]
    if len(parts) == 1:
        await state.set_state(Search.query)
        await state.update_data(field=field)
        await message.answer("Введите запрос. Для отмены: /cancel")
        return
    books = await service.search(message.from_user.id, field, parts[1])
    await state.clear()
    await send_books(message, books)


@router.message(F.text.startswith("/"))
async def unknown_command(message: Message) -> None:
    await message.answer("Неизвестная команда. Список: /help")


@router.message(F.text)
async def text_search(
    message: Message, state: FSMContext, service: BookService
) -> None:
    field = (await state.get_data()).get("field", "title")
    books = await service.search(message.from_user.id, field, message.text)
    await state.clear()
    await send_books(message, books)


@router.message()
async def unsupported(message: Message) -> None:
    await message.answer("Отправьте текст, команду или воспользуйтесь кнопками /start.")


@router.errors()
async def handle_error(event) -> bool:
    exc = event.exception
    if isinstance(exc, (UserInputError, CatalogError)):
        text = str(exc)
    elif isinstance(exc, sqlite3.Error):
        logger.exception("Ошибка хранилища", exc_info=exc)
        text = "Не удалось обратиться к хранилищу. Попробуйте позже."
    else:
        logger.exception("Ошибка обработки события", exc_info=exc)
        text = "Не удалось обработать запрос. Попробуйте позже."
    if event.update.message:
        try:
            await event.update.message.answer(text)
        except TelegramBadRequest:
            logger.warning("Не удалось доставить сообщение об ошибке")
    return True
