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


def booking_confirmation_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Подтвердить")],
            [KeyboardButton(text="Изменить услугу"), KeyboardButton(text="Изменить дату")],
            [KeyboardButton(text="Изменить время"), KeyboardButton(text="Отменить")],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def admin_panel_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Новые заявки")],
            [
                KeyboardButton(text="Оплаченные заявки"),
                KeyboardButton(text="Ожидают оплату"),
            ],
            [KeyboardButton(text="Истекшие оплаты")],
            [KeyboardButton(text="Записи на сегодня")],
            [KeyboardButton(text="Главное меню")],
        ],
        resize_keyboard=True,
    )


def payment_booking_keyboard(booking_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Отправить счет снова",
                    callback_data=f"payment:{booking_id}:retry",
                )
            ],
            [
                InlineKeyboardButton(
                    text="Отменить бронь",
                    callback_data=f"payment:{booking_id}:cancel",
                )
            ],
        ]
    )


def admin_booking_actions_keyboard(
    booking_id: int,
    status: str,
    payment_status: str = "not_required",
) -> InlineKeyboardMarkup | None:
    if status == "pending_payment":
        actions = [
            InlineKeyboardButton(
                text="Отправить счет повторно",
                callback_data=f"admin:{booking_id}:resend_invoice",
            ),
            InlineKeyboardButton(
                text="Отменить",
                callback_data=f"admin:{booking_id}:cancel",
            ),
        ]
    elif status == "new":
        actions = []
        if payment_status in ("paid", "not_required"):
            actions.append(
                InlineKeyboardButton(
                    text="Подтвердить",
                    callback_data=f"admin:{booking_id}:confirm",
                )
            )
        actions.extend(
            [
                InlineKeyboardButton(
                    text="Отклонить",
                    callback_data=f"admin:{booking_id}:reject",
                ),
                InlineKeyboardButton(
                    text="Перенести",
                    callback_data=f"admin:{booking_id}:reschedule",
                ),
            ]
        )
    elif status in ("paid", "confirmed", "reschedule"):
        actions = [
            InlineKeyboardButton(text="Перенести", callback_data=f"admin:{booking_id}:reschedule"),
            InlineKeyboardButton(text="Отменить", callback_data=f"admin:{booking_id}:cancel"),
        ]
    elif status == "payment_failed":
        actions = [
            InlineKeyboardButton(
                text="Отменить",
                callback_data=f"admin:{booking_id}:cancel",
            )
        ]
    else:
        return None

    rows = [actions[:2]]
    if actions[2:]:
        rows.append(actions[2:])

    return InlineKeyboardMarkup(inline_keyboard=rows)
