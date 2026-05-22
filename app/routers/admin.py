import logging
from datetime import date

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from app import db
from app.config import settings
from app.keyboards import admin_booking_actions_keyboard, admin_panel_keyboard, main_menu_keyboard
from app.texts import (
    DB_DISABLED_TEXT,
    admin_booking_text,
    admin_status_changed_text,
    client_status_changed_text,
)

router = Router()
logger = logging.getLogger(__name__)

ADMIN_PANEL_TEXT = "Админ-панель. Выберите действие:"


def _is_admin(user_id: int) -> bool:
    return user_id in settings.admins


def _admin_menu_or_reject(message: Message) -> bool:
    return message.from_user is not None and _is_admin(message.from_user.id)


async def _send_booking_cards(message: Message, rows: list) -> None:
    for row in rows:
        row_dict = dict(row)
        await message.answer(
            admin_booking_text(row_dict),
            reply_markup=admin_booking_actions_keyboard(
                int(row_dict["id"]),
                str(row_dict["status"]),
            ),
        )


@router.message(Command("admin"))
@router.message(F.text == "Админка")
async def admin_panel(message: Message) -> None:
    if not _admin_menu_or_reject(message):
        await message.answer("Команда доступна только админу.")
        return

    await message.answer(ADMIN_PANEL_TEXT, reply_markup=admin_panel_keyboard())


@router.message(Command("pending"))
@router.message(F.text == "Новые заявки")
async def show_new_bookings(message: Message) -> None:
    if not _admin_menu_or_reject(message):
        await message.answer("Команда доступна только админу.")
        return

    if not settings.database_enabled:
        await message.answer(DB_DISABLED_TEXT, reply_markup=admin_panel_keyboard())
        return

    rows = await db.get_new_bookings()
    if not rows:
        await message.answer("Новых заявок нет.", reply_markup=admin_panel_keyboard())
        return

    await _send_booking_cards(message, rows)


@router.message(F.text == "Записи на сегодня")
async def show_today_bookings(message: Message) -> None:
    if not _admin_menu_or_reject(message):
        await message.answer("Команда доступна только админу.")
        return

    if not settings.database_enabled:
        await message.answer(DB_DISABLED_TEXT, reply_markup=admin_panel_keyboard())
        return

    rows = await db.get_today_bookings(date.today())
    if not rows:
        await message.answer("На сегодня записей нет.", reply_markup=admin_panel_keyboard())
        return

    await _send_booking_cards(message, rows)


@router.message(F.text == "Главное меню")
async def return_to_main_menu(message: Message) -> None:
    if not _admin_menu_or_reject(message):
        await message.answer("Главное меню", reply_markup=main_menu_keyboard())
        return

    await message.answer("Возврат в главное меню.", reply_markup=main_menu_keyboard())


@router.callback_query(F.data.startswith("admin:"))
async def process_admin_action(callback: CallbackQuery) -> None:
    if callback.from_user is None or not _is_admin(callback.from_user.id):
        await callback.answer("Нет прав для этого действия.", show_alert=True)
        return

    if not settings.database_enabled:
        await callback.answer(DB_DISABLED_TEXT, show_alert=True)
        return

    raw_data = callback.data or ""
    parts = raw_data.split(":")
    if len(parts) != 3 or not parts[1].isdigit():
        await callback.answer("Некорректные данные кнопки.", show_alert=True)
        return

    booking_id = int(parts[1])
    action = parts[2]

    transitions = {
        "confirm": ("confirmed", ("new",)),
        "reject": ("rejected", ("new",)),
        "cancel": ("cancelled", ("confirmed")),
        "reschedule": ("reschedule", ("new", "confirmed")),
    }
    transition = transitions.get(action)
    if transition is None:
        await callback.answer("Неизвестное действие.", show_alert=True)
        return

    new_status, allowed_from = transition
    row = await db.update_booking_status(booking_id, new_status, allowed_from)
    if row is None:
        await callback.answer(
            "Запись уже была изменена или недоступна.",
            show_alert=True,
        )
        return

    try:
        await callback.bot.send_message(
            int(row["user_id"]),
            client_status_changed_text(int(row["id"]), str(row["status"])),
        )
    except Exception:
        logger.exception(
            "Failed to notify user %s about booking %s status change to %s",
            row["user_id"],
            row["id"],
            row["status"],
        )

    if callback.message is not None:
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer(
            admin_status_changed_text(int(row["id"]), str(row["status"]))
        )

    await callback.answer("Готово.")
