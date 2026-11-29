"""Кнопки главного меню, карточек, настроек и страниц."""

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from bookbot.domain.models import Book, Settings

LANGUAGES = {"all": "Любой язык", "rus": "Русский", "eng": "Английский"}
BUTTONS = {
    "По названию": "📚 По названию",
    "По автору": "✍️ По автору",
    "По ISBN": "🔎 По ISBN",
    "Избранное": "⭐ Избранное",
    "Настройки": "⚙️ Настройки",
    "Помощь": "❓ Помощь",
    "Главное меню": "🏠 Главное меню",
    "Отмена": "❌ Отмена",
}
LANGUAGE_EMOJI = {"all": "🌐", "rus": "🇷🇺", "eng": "🇬🇧"}


def button_texts(*names: str) -> set[str]:
    """Распознаём также кнопки, оставшиеся в чате до обновления бота."""
    return set(names) | {BUTTONS[name] for name in names}


MENU = ReplyKeyboardMarkup(
    keyboard=[
        [
            KeyboardButton(text=BUTTONS["По названию"]),
            KeyboardButton(text=BUTTONS["По автору"]),
        ],
        [
            KeyboardButton(text=BUTTONS["По ISBN"]),
            KeyboardButton(text=BUTTONS["Избранное"]),
        ],
        [
            KeyboardButton(text=BUTTONS["Настройки"]),
            KeyboardButton(text=BUTTONS["Помощь"]),
        ],
        [KeyboardButton(text=BUTTONS["Главное меню"])],
    ],
    resize_keyboard=True,
)
CANCEL = ReplyKeyboardMarkup(
    keyboard=[[
        KeyboardButton(text=BUTTONS["Отмена"]),
        KeyboardButton(text=BUTTONS["Главное меню"]),
    ]],
    resize_keyboard=True,
)


def book_keyboard(book: Book, saved: bool) -> InlineKeyboardMarkup:
    action = "remove" if saved else "add"
    label = "🗑️ Убрать из избранного" if saved else "⭐ В избранное"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📖 Открыть книгу", url=book.url)],
        [InlineKeyboardButton(text=label,
                              callback_data=f"favorite:{action}:{book.key[7:]}")],
    ])


def settings_keyboard(settings: Settings) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(
        text=("✅ " if settings.language == code else "")
             + f"{LANGUAGE_EMOJI[code]} {name}",
        callback_data=f"language:{code}",
    )] for code, name in LANGUAGES.items()]
    rows.append([InlineKeyboardButton(
        text=("✅ " if settings.limit == limit else "📚 ") + str(limit),
        callback_data=f"size:{limit}",
    ) for limit in (3, 5, 10)])
    rows.append([InlineKeyboardButton(text="🏠 В главное меню", callback_data="menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def pagination(prefix: str, page: int, pages: int) -> InlineKeyboardMarkup:
    buttons = []
    if page > 1:
        buttons.append(InlineKeyboardButton(
            text="⬅️ Назад", callback_data=f"{prefix}:{page - 1}"))
    if page < pages:
        buttons.append(InlineKeyboardButton(
            text="Далее ➡️", callback_data=f"{prefix}:{page + 1}"))
    rows = [buttons] if buttons else []
    rows.append([InlineKeyboardButton(text="🏠 В главное меню", callback_data="menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)
