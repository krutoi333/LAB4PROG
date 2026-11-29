"""События aiogram: управление кнопками, текстовый ввод и страницы поиска."""

import logging
import sqlite3
from uuid import uuid4

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bookbot.application.services import BookService
from bookbot.domain.models import Book, CatalogError, SearchPage, UserInputError
from bookbot.presentation.keyboards import (
    CANCEL,
    LANGUAGES,
    MENU,
    book_keyboard,
    button_texts,
    pagination,
    settings_keyboard,
)

router = Router()
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.message.chat.type == "private")
logger = logging.getLogger(__name__)
HELP = (
    "Книжный справочник — Open Library\n\n"
    "Выберите поиск по названию, автору или ISBN и введите запрос. "
    "Можно также просто отправить название книги.\n\n"
    "Под каждой книгой есть кнопки открытия и добавления в избранное. "
    "В избранном книгу можно удалить той же кнопкой.\n\n"
    "Результаты листаются кнопками «Назад» и «Далее». "
    "Язык издания и количество книг на странице выбираются в настройках.\n\n"
    "Поиск не ограничен одной серией: каталог может находить сборники, "
    "путеводители и другие книги с похожим названием. "
    "Рейтинг может отсутствовать."
)


class Search(StatesGroup):
    query = State()


def format_book(book: Book, index: int) -> str:
    rating = f"{book.rating:.2f}/5" if book.rating is not None else "нет данных"
    return (
        f"{index}. {book.title}\nАвтор: {book.authors or 'неизвестен'}\n"
        f"Первое издание: {book.year if book.year is not None else 'неизвестно'}\n"
        f"Рейтинг: {rating}"
    )


async def show_cards(message: Message, books: list[Book], saved: set[str],
                     offset: int = 0) -> None:
    for index, book in enumerate(books, offset + 1):
        await message.answer(format_book(book, index),
                             reply_markup=book_keyboard(book, book.key in saved))


async def show_search(message: Message, result: SearchPage, token: str,
                      service: BookService, user_id: int) -> None:
    await message.answer(
        f"Найдено в каталоге: {result.total}. "
        f"Страница {result.number} из {result.pages}.\n"
        f"На странице до {result.size} книг.", reply_markup=MENU,
    )
    saved = {book.key for book in await service.repository.favorites(user_id)}
    await show_cards(message, result.books, saved, (result.number - 1) * result.size)
    if not result.books:
        await message.answer("На этой странице книг нет. Попробуйте изменить запрос.")
    await message.answer(
        "Навигация по результатам",
        reply_markup=pagination(f"page:{token}", result.number, result.pages),
    )


async def show_favorites(message: Message, user_id: int, service: BookService,
                         page: int = 1) -> None:
    books = await service.repository.favorites(user_id)
    if not books:
        await message.answer("В избранном пока пусто. Найдите книгу и нажмите "
                             "«⭐ В избранное» под её карточкой.", reply_markup=MENU)
        return
    size = (await service.repository.settings(user_id)).limit
    pages = max(1, (len(books) + size - 1) // size)
    page = min(max(1, page), pages)
    offset = (page - 1) * size
    await message.answer(f"Избранное: {len(books)}. Страница {page} из {pages}.",
                         reply_markup=MENU)
    await show_cards(message, books[offset:offset + size],
                     {book.key for book in books}, offset)
    await message.answer("Навигация по избранному",
                         reply_markup=pagination("favorites", page, pages))


async def show_settings(
    message: Message, user_id: int, service: BookService, edit: bool = False
) -> None:
    settings = await service.repository.settings(user_id)
    text = (
        f"Настройки\nЯзык издания: {LANGUAGES[settings.language]}\n"
        f"Книг на странице: {settings.limit}\n\n"
        "Выберите язык или размер страницы. Настройки сохраняются автоматически."
    )
    markup = settings_keyboard(settings)
    if edit:
        if message.text != text or message.reply_markup != markup:
            await message.edit_text(text, reply_markup=markup)
    else:
        await message.answer(text, reply_markup=markup)


@router.message(Command("start", "help"))
@router.message(F.text.in_(button_texts("Помощь")))
async def help_command(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(HELP, reply_markup=MENU)


@router.message(Command("cancel"))
@router.message(F.text.in_(button_texts("Отмена", "Главное меню")))
async def menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Выберите действие кнопками ниже.", reply_markup=MENU)


@router.message(F.text.in_(button_texts("Настройки")))
async def settings(message: Message, state: FSMContext, service: BookService) -> None:
    await state.clear()
    await message.answer("Настройте поиск кнопками ниже.", reply_markup=MENU)
    await show_settings(message, message.from_user.id, service)


@router.message(F.text.in_(button_texts("Избранное")))
async def favorites(message: Message, state: FSMContext, service: BookService) -> None:
    await state.clear()
    await show_favorites(message, message.from_user.id, service)


@router.message(F.text.in_(button_texts("По названию", "По автору", "По ISBN")))
async def begin_search(message: Message, state: FSMContext) -> None:
    fields = {"По названию": "title", "По автору": "author", "По ISBN": "isbn"}
    prompts = {"title": "Введите название книги.", "author": "Введите имя автора.",
               "isbn": "Введите ISBN-10 или ISBN-13."}
    await state.clear()
    await state.set_state(Search.query)
    field = next(value for name, value in fields.items()
                 if message.text in button_texts(name))
    await state.update_data(field=field)
    await message.answer(prompts[field], reply_markup=CANCEL)


@router.callback_query(F.data == "menu")
async def menu_callback(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    await state.clear()
    await callback.message.answer("Выберите действие кнопками ниже.", reply_markup=MENU)


@router.callback_query(F.data.regexp(r"^(language:(all|rus|eng)|size:(3|5|10))$"))
async def configure(callback: CallbackQuery, state: FSMContext,
                    service: BookService) -> None:
    await callback.answer()
    settings = await service.repository.settings(callback.from_user.id)
    kind, value = callback.data.split(":")
    language = value if kind == "language" else settings.language
    limit = int(value) if kind == "size" else settings.limit
    await service.configure(callback.from_user.id, language, limit)
    await state.clear()
    await show_settings(callback.message, callback.from_user.id, service, edit=True)


@router.callback_query(F.data.regexp(r"^favorite:(add|remove):OL\d+W$"))
async def change_favorite(callback: CallbackQuery, service: BookService) -> None:
    _, action, work_id = callback.data.split(":")
    selected = action == "add"
    key = f"/works/{work_id}"
    if not await service.set_favorite(callback.from_user.id, key, selected):
        await callback.answer(
            "Карточка устарела. Найдите книгу заново.", show_alert=True
        )
        return
    await callback.answer(
        "Добавлено в избранное" if selected else "Убрано из избранного"
    )
    # ID, а не номер выдачи, сохраняет правильную книгу даже со старой страницы.
    book = Book(key, "", "")
    markup = book_keyboard(book, selected)
    if callback.message.reply_markup != markup:
        await callback.message.edit_reply_markup(reply_markup=markup)


@router.callback_query(F.data.regexp(r"^page:[0-9a-f]{8}:[1-9]\d*$"))
async def search_page(callback: CallbackQuery, state: FSMContext,
                      service: BookService) -> None:
    _, token, number = callback.data.split(":")
    search = (await state.get_data()).get("search")
    if not search or search["token"] != token:
        await callback.answer(
            "Этот поиск завершён. Введите запрос заново.", show_alert=True
        )
        return
    await callback.answer()
    result = await service.search(callback.from_user.id, search["field"],
                                  search["query"], int(number))
    await show_search(callback.message, result, token, service, callback.from_user.id)


@router.callback_query(F.data.regexp(r"^favorites:[1-9]\d*$"))
async def favorites_page(callback: CallbackQuery, service: BookService) -> None:
    await callback.answer()
    await show_favorites(callback.message, callback.from_user.id, service,
                         int(callback.data.split(":")[1]))


@router.callback_query()
async def outdated_button(callback: CallbackQuery) -> None:
    await callback.answer("Кнопка устарела. Откройте главное меню.", show_alert=True)


@router.message(F.text.startswith("/"))
async def unknown_command(message: Message) -> None:
    await message.answer("Выберите действие кнопками ниже.", reply_markup=MENU)


@router.message(F.text)
async def text_search(message: Message, state: FSMContext,
                      service: BookService) -> None:
    field = (await state.get_data()).get("field", "title")
    result = await service.search(message.from_user.id, field, message.text)
    token = uuid4().hex[:8]
    await state.clear()
    await state.update_data(
        search={"field": field, "query": message.text, "token": token}
    )
    await show_search(message, result, token, service, message.from_user.id)


@router.message()
async def unsupported(message: Message) -> None:
    await message.answer("Для поиска отправьте текст. Действия доступны на кнопках.",
                         reply_markup=MENU)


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
    message = event.update.message
    if event.update.callback_query:
        message = event.update.callback_query.message
    if isinstance(message, Message):
        try:
            await message.answer(text, reply_markup=MENU)
        except TelegramBadRequest:
            logger.warning("Не удалось доставить сообщение об ошибке")
    return True
