import re
import logging
from datetime import date, datetime, time, timedelta

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from app import db
from app.config import settings
from app.keyboards import (
    booking_confirmation_keyboard,
    booking_dates_keyboard,
    booking_times_keyboard,
    main_menu_keyboard,
    payment_booking_keyboard,
    services_keyboard,
    skip_comment_keyboard,
    admin_booking_actions_keyboard,
)
from app.routers.payments import send_booking_invoice
from app.services import SERVICES
from app.states import BookingStates
from app.texts import (
    ASK_BOOKING_DATE,
    ASK_BOOKING_TIME,
    ASK_COMMENT,
    ASK_CONFIRMATION,
    ASK_FULL_NAME,
    ASK_PHONE,
    ASK_SERVICE,
    BOOKING_CANCELLED_TEXT,
    INVALID_NAME_TEXT,
    INVALID_PHONE_TEXT,
    NO_AVAILABLE_DATES_TEXT,
    NO_AVAILABLE_TIMES_TEXT,
    SLOT_BECAME_BUSY_TEXT,
    TEST_MODE_TEXT,
    booking_created_text,
    booking_summary_text,
    admin_booking_text,
    INVOICE_SEND_FAILED_TEXT,
    pending_booking_text,
)
from app.time_utils import business_now_naive, payment_deadline_from

router = Router()
logger = logging.getLogger(__name__)

MONTH_NAMES = {
    1: "января",
    2: "февраля",
    3: "марта",
    4: "апреля",
    5: "мая",
    6: "июня",
    7: "июля",
    8: "августа",
    9: "сентября",
    10: "октября",
    11: "ноября",
    12: "декабря",
}

WORK_START = time(hour=10, minute=0)
WORK_END = time(hour=20, minute=0)
SLOT_STEP_MINUTES = 30
LOOKAHEAD_DAYS = 7

CONFIRM_TEXT = "Подтвердить"
EDIT_SERVICE_TEXT = "Изменить услугу"
EDIT_DATE_TEXT = "Изменить дату"
EDIT_TIME_TEXT = "Изменить время"
CANCEL_TEXT = "Отменить"
SKIP_TEXT = "Пропустить"


def _clean_spaces(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _validate_name(value: str) -> str | None:
    cleaned = _clean_spaces(value)
    if len(cleaned) < 2 or len(cleaned) > 50:
        return None
    if not re.fullmatch(r"[A-Za-zА-Яа-яЁё -]+", cleaned):
        return None
    return cleaned


def _validate_phone(value: str) -> str | None:
    cleaned = _clean_spaces(value)
    if re.search(r"[A-Za-zА-Яа-яЁё]", cleaned):
        return None

    digits = re.sub(r"\D", "", cleaned)
    if len(digits) == 10:
        digits = f"7{digits}"
    elif len(digits) == 11 and digits.startswith("8"):
        digits = f"7{digits[1:]}"

    if len(digits) < 11 or len(digits) > 15:
        return None
    return f"+{digits}"


def _format_date_label(day: date) -> str:
    today = business_now_naive().date()
    base = f"{day.day} {MONTH_NAMES[day.month]}"
    if day == today:
        return f"Сегодня, {base}"
    if day == today + timedelta(days=1):
        return f"Завтра, {base}"
    return base


async def _busy_windows_for_day(day: date) -> list[tuple[datetime, datetime]]:
    if not settings.database_enabled:
        return []

    rows = await db.get_busy_windows(day)
    return [(row["start_at"], row["end_at"]) for row in rows]


def _is_slot_busy(
    slot_start: datetime,
    slot_end: datetime,
    busy_windows: list[tuple[datetime, datetime]],
) -> bool:
    for busy_start, busy_end in busy_windows:
        if slot_start < busy_end and slot_end > busy_start:
            return True
    return False


async def _available_slots_for_day(day: date, duration_minutes: int) -> list[str]:
    slots: list[str] = []
    now = business_now_naive()
    current = datetime.combine(day, WORK_START)
    end_of_day = datetime.combine(day, WORK_END)
    busy_windows = await _busy_windows_for_day(day)

    while current + timedelta(minutes=duration_minutes) <= end_of_day:
        slot_end = current + timedelta(minutes=duration_minutes)
        is_future = day > now.date() or current > now
        if is_future and not _is_slot_busy(current, slot_end, busy_windows):
            slots.append(current.strftime("%H:%M"))
        current += timedelta(minutes=SLOT_STEP_MINUTES)

    return slots


async def _available_dates(duration_minutes: int) -> dict[str, str]:
    dates: dict[str, str] = {}
    today = business_now_naive().date()
    for offset in range(LOOKAHEAD_DAYS):
        day = today + timedelta(days=offset)
        if await _available_slots_for_day(day, duration_minutes):
            dates[_format_date_label(day)] = day.isoformat()
    return dates


async def _send_confirmation(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    await message.answer(booking_summary_text(data))
    await message.answer(
        ASK_CONFIRMATION,
        reply_markup=booking_confirmation_keyboard(),
    )


@router.message(Command("book"))
@router.message(F.text == "Записаться")
async def start_booking(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(BookingStates.full_name)
    await message.answer(ASK_FULL_NAME, reply_markup=main_menu_keyboard())


@router.message(BookingStates.full_name)
async def booking_full_name(message: Message, state: FSMContext) -> None:
    if not message.text:
        await message.answer(ASK_FULL_NAME)
        return

    full_name = _validate_name(message.text)
    if full_name is None:
        await message.answer(INVALID_NAME_TEXT)
        return

    await state.update_data(full_name=full_name)
    await state.set_state(BookingStates.phone)
    await message.answer(ASK_PHONE)


@router.message(BookingStates.phone)
async def booking_phone(message: Message, state: FSMContext) -> None:
    if not message.text:
        await message.answer(ASK_PHONE)
        return

    phone = _validate_phone(message.text)
    if phone is None:
        await message.answer(INVALID_PHONE_TEXT)
        return

    await state.update_data(phone=phone)
    await state.set_state(BookingStates.service)
    await message.answer(
        ASK_SERVICE,
        reply_markup=services_keyboard(list(SERVICES.keys())),
    )


@router.message(BookingStates.service)
async def booking_service(message: Message, state: FSMContext) -> None:
    if not message.text:
        await message.answer(
            ASK_SERVICE,
            reply_markup=services_keyboard(list(SERVICES.keys())),
        )
        return

    service_name = message.text.strip()
    if service_name not in SERVICES:
        await message.answer(
            "Пожалуйста, выберите услугу кнопкой ниже.",
            reply_markup=services_keyboard(list(SERVICES.keys())),
        )
        return

    service = SERVICES[service_name]
    available_dates = await _available_dates(service.duration_minutes)
    if not available_dates:
        await message.answer(
            NO_AVAILABLE_DATES_TEXT,
            reply_markup=main_menu_keyboard(),
        )
        await state.clear()
        return

    await state.update_data(
        service=service_name,
        service_duration_minutes=service.duration_minutes,
        price_amount=service.price_amount,
        currency=service.currency,
        available_dates=available_dates,
    )
    await state.set_state(BookingStates.booking_date)
    await message.answer(
        ASK_BOOKING_DATE,
        reply_markup=booking_dates_keyboard(list(available_dates.keys())),
    )


@router.message(BookingStates.booking_date)
async def booking_date(message: Message, state: FSMContext) -> None:
    if not message.text:
        data = await state.get_data()
        available_dates = data.get("available_dates", {})
        await message.answer(
            ASK_BOOKING_DATE,
            reply_markup=booking_dates_keyboard(list(available_dates.keys())),
        )
        return

    data = await state.get_data()
    available_dates: dict[str, str] = data.get("available_dates", {})
    date_label = message.text.strip()
    selected_date_iso = available_dates.get(date_label)

    if selected_date_iso is None:
        await message.answer(
            "Пожалуйста, выберите дату кнопкой ниже.",
            reply_markup=booking_dates_keyboard(list(available_dates.keys())),
        )
        return

    selected_date = date.fromisoformat(selected_date_iso)
    available_times = await _available_slots_for_day(
        selected_date,
        int(data["service_duration_minutes"]),
    )

    if not available_times:
        await message.answer(
            NO_AVAILABLE_TIMES_TEXT,
            reply_markup=booking_dates_keyboard(list(available_dates.keys())),
        )
        return

    await state.update_data(
        booking_date_iso=selected_date_iso,
        booking_date_label=date_label,
        available_times=available_times,
    )
    await state.set_state(BookingStates.booking_time)
    await message.answer(
        ASK_BOOKING_TIME,
        reply_markup=booking_times_keyboard(available_times),
    )


@router.message(BookingStates.booking_time)
async def booking_time(message: Message, state: FSMContext) -> None:
    if not message.text:
        data = await state.get_data()
        available_times = data.get("available_times", [])
        await message.answer(
            ASK_BOOKING_TIME,
            reply_markup=booking_times_keyboard(available_times),
        )
        return

    time_label = message.text.strip()
    data = await state.get_data()
    available_times: list[str] = data.get("available_times", [])

    if time_label not in available_times:
        await message.answer(
            "Пожалуйста, выберите время кнопкой ниже.",
            reply_markup=booking_times_keyboard(available_times),
        )
        return

    await state.update_data(booking_time=time_label)
    await state.set_state(BookingStates.comment)
    await message.answer(ASK_COMMENT, reply_markup=skip_comment_keyboard())


@router.message(BookingStates.comment)
async def booking_comment(message: Message, state: FSMContext) -> None:
    comment_text = _clean_spaces(message.text or "")
    comment = "" if comment_text == SKIP_TEXT else comment_text
    await state.update_data(comment=comment)
    await state.set_state(BookingStates.confirmation)
    await _send_confirmation(message, state)


@router.message(BookingStates.confirmation)
async def booking_confirmation(message: Message, state: FSMContext) -> None:
    action = _clean_spaces(message.text or "")
    data = await state.get_data()

    if action == CONFIRM_TEXT:
        if message.from_user is None:
            await state.clear()
            await message.answer(
                "Не удалось определить пользователя.",
                reply_markup=main_menu_keyboard(),
            )
            return

        booking_date = date.fromisoformat(data["booking_date_iso"])
        booking_time = datetime.strptime(data["booking_time"], "%H:%M").time()
        start_at = datetime.combine(booking_date, booking_time)
        end_at = start_at + timedelta(minutes=int(data["service_duration_minutes"]))

        available_times = await _available_slots_for_day(
            booking_date,
            int(data["service_duration_minutes"]),
        )
        if data["booking_time"] not in available_times:
            await state.update_data(available_times=available_times)
            await state.set_state(BookingStates.booking_time)
            await message.answer(
                SLOT_BECAME_BUSY_TEXT,
                reply_markup=booking_times_keyboard(available_times),
            )
            return

        if settings.database_enabled:
            common_booking_data = {
                "user_id": message.from_user.id,
                "username": message.from_user.username,
                "full_name": data["full_name"],
                "phone": data["phone"],
                "service": data["service"],
                "service_duration_minutes": int(data["service_duration_minutes"]),
                "booking_date": booking_date,
                "start_at": start_at,
                "end_at": end_at,
                "comment": data.get("comment") or None,
                "price_amount": int(data["price_amount"]),
                "currency": data["currency"],
            }
            if settings.payments_enabled:
                row = await db.create_pending_booking(
                    **common_booking_data,
                    payment_deadline_at=payment_deadline_from(),
                )
            else:
                row = await db.create_booking(**common_booking_data)
            if row is None:
                refreshed_times = await _available_slots_for_day(
                    booking_date,
                    int(data["service_duration_minutes"]),
                )

                if not refreshed_times:
                    available_dates = await _available_dates(
                        int(data["service_duration_minutes"])
                    )
                    await state.update_data(available_dates=available_dates)
                    await state.set_state(BookingStates.booking_date)
                    await message.answer(
                        NO_AVAILABLE_TIMES_TEXT,
                        reply_markup=booking_dates_keyboard(list(available_dates.keys())),
                    )
                    return

                await state.update_data(available_times=refreshed_times)
                await state.set_state(BookingStates.booking_time)
                await message.answer(
                    SLOT_BECAME_BUSY_TEXT,
                    reply_markup=booking_times_keyboard(refreshed_times),
                )
                return

            row_dict = dict(row)
            if settings.payments_enabled:
                await message.answer(
                    pending_booking_text(row_dict),
                    reply_markup=payment_booking_keyboard(int(row["id"])),
                )
                try:
                    await send_booking_invoice(message.bot, row_dict)
                except Exception:
                    logger.exception(
                        "Failed to send invoice for booking %s",
                        row_dict["id"],
                    )
                    await message.answer(
                        INVOICE_SEND_FAILED_TEXT,
                        reply_markup=payment_booking_keyboard(int(row["id"])),
                    )
                await state.clear()
                return

            await message.answer(
                booking_created_text(int(row["id"])),
                reply_markup=main_menu_keyboard(),
            )
            for admin_id in settings.admins:
                try:
                    await message.bot.send_message(
                        admin_id,
                        admin_booking_text(row_dict),
                        reply_markup=admin_booking_actions_keyboard(
                            int(row_dict["id"]),
                            str(row_dict["status"]),
                            str(row_dict["payment_status"]),
                        ),
                    )
                except Exception:
                    logger.exception(
                        "Failed to send booking %s notification to admin %s",
                        row_dict["id"],
                        admin_id,
                    )
                    continue

            await state.clear()
            return

        await message.answer(TEST_MODE_TEXT, reply_markup=main_menu_keyboard())
        await state.clear()
        return


    if action == EDIT_SERVICE_TEXT:
        await state.set_state(BookingStates.service)
        await message.answer(
            ASK_SERVICE,
            reply_markup=services_keyboard(list(SERVICES.keys())),
        )
        return

    if action == EDIT_DATE_TEXT:
        available_dates = await _available_dates(int(data["service_duration_minutes"]))
        await state.update_data(available_dates=available_dates)
        await state.set_state(BookingStates.booking_date)
        await message.answer(
            ASK_BOOKING_DATE,
            reply_markup=booking_dates_keyboard(list(available_dates.keys())),
        )
        return

    if action == EDIT_TIME_TEXT:
        booking_date = date.fromisoformat(data["booking_date_iso"])
        available_times = await _available_slots_for_day(
            booking_date,
            int(data["service_duration_minutes"]),
        )
        await state.update_data(available_times=available_times)
        await state.set_state(BookingStates.booking_time)
        await message.answer(
            ASK_BOOKING_TIME,
            reply_markup=booking_times_keyboard(available_times),
        )
        return

    if action == CANCEL_TEXT:
        await state.clear()
        await message.answer(
            BOOKING_CANCELLED_TEXT,
            reply_markup=main_menu_keyboard(),
        )
        return

    await _send_confirmation(message, state)
