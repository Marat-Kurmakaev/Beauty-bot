from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup


def _build_keyboard_rows(items: list[str], row_width: int = 2) -> list[list[KeyboardButton]]:
    rows: list[list[KeyboardButton]] = []
    for index in range(0, len(items), row_width):
        chunk = items[index:index + row_width]
        rows.append([KeyboardButton(text=item) for item in chunk])
    return rows


def main_menu_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Записаться")],
            [KeyboardButton(text="Цены"), KeyboardButton(text="Адрес")],
            [KeyboardButton(text="Помощь")],
        ],
        resize_keyboard=True,
    )


def services_keyboard(services: list[str]) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=_build_keyboard_rows(services, row_width=1),
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def booking_dates_keyboard(dates: list[str]) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=_build_keyboard_rows(dates, row_width=1),
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def booking_times_keyboard(times: list[str]) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=_build_keyboard_rows(times, row_width=3),
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def skip_comment_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="Пропустить")]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def admin_decision_keyboard(request_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Подтвердить",
                    callback_data=f"request:{request_id}:approve",
                ),
                InlineKeyboardButton(
                    text="Отклонить",
                    callback_data=f"request:{request_id}:reject",
                ),
            ]
        ]
    )
