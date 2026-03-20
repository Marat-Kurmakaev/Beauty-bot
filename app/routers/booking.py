from datetime import date, datetime, time, timedelta

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from app import db
from app.config import settings
from app.keyboards import (
    admin_decision_keyboard,
    booking_dates_keyboard,
    booking_times_keyboard,
    main_menu_keyboard,
    services_keyboard,
    skip_comment_keyboard,
)
from app.states import BookingStates
from app.texts import (
    ASK_BOOKING_DATE,
    ASK_BOOKING_TIME,
    ASK_COMMENT,
    ASK_FULL_NAME,
    ASK_PHONE,
    ASK_SERVICE,
    NO_AVAILABLE_DATES_TEXT,
    NO_AVAILABLE_TIMES_TEXT,
    TEST_MODE_TEXT,
    admin_request_text,
    booking_created_text,
    booking_summary_text,
)

router = Router()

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

SERVICES = {
    "Маникюр": 60,
    "Маникюр + покрытие": 90,
    "Снятие + маникюр + покрытие": 120,
}

WORK_START = time(hour=10, minute=0)
WORK_END = time(hour=20, minute=0)
SLOT_STEP_MINUTES = 30
LOOKAHEAD_DAYS = 7


def _format_date_label(day: date) -> str:
    today = date.today()
    base = f"{day.day} {MONTH_NAMES[day.month]}"
    if day == today:
        return f"Сегодня, {base}"
    if day == today + timedelta(days=1):
        return f"Завтра, {base}"
    return base


def _available_slots_for_day(day: date, duration_minutes: int) -> list[str]:
    slots: list[str] = []
    now = datetime.now()
    current = datetime.combine(day, WORK_START)
    end_of_day = datetime.combine(day, WORK_END)

    while current + timedelta(minutes=duration_minutes) <= end_of_day:
        if day > now.date() or current > now:
            slots.append(current.strftime("%H:%M"))
        current += timedelta(minutes=SLOT_STEP_MINUTES)

    return slots


def _available_dates(duration_minutes: int) -> dict[str, str]:
    dates: dict[str, str] = {}
    for offset in range(LOOKAHEAD_DAYS):
        day = date.today() + timedelta(days=offset)
        if _available_slots_for_day(day, duration_minutes):
            dates[_format_date_label(day)] = day.isoformat()
    return dates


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
    await state.update_data(full_name=message.text.strip())
    await state.set_state(BookingStates.phone)
    await message.answer(ASK_PHONE)


@router.message(BookingStates.phone)
async def booking_phone(message: Message, state: FSMContext) -> None:
    if not message.text:
        await message.answer(ASK_PHONE)
        return
    await state.update_data(phone=message.text.strip())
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

    available_dates = _available_dates(SERVICES[service_name])
    if not available_dates:
        await message.answer(
            NO_AVAILABLE_DATES_TEXT,
            reply_markup=main_menu_keyboard(),
        )
        await state.clear()
        return

    await state.update_data(
        service=service_name,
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
    service_name = data["service"]
    available_times = _available_slots_for_day(selected_date, SERVICES[service_name])

    if not available_times:
        await message.answer(
            NO_AVAILABLE_TIMES_TEXT,
            reply_markup=booking_dates_keyboard(list(available_dates.keys())),
        )
        return

    await state.update_data(
        booking_date=date_label,
        booking_date_iso=selected_date_iso,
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
    comment_text = (message.text or "").strip()
    comment = "" if comment_text == "Пропустить" else comment_text
    await state.update_data(comment=comment)
    data = await state.get_data()

    if message.from_user is None:
        await state.clear()
        await message.answer(
            "Не удалось определить пользователя.",
            reply_markup=main_menu_keyboard(),
        )
        return

    if settings.database_enabled:
        preferred_time = f"{data['booking_date']}, {data['booking_time']}"
        request_id = await db.insert_request(
            user_id=message.from_user.id,
            username=message.from_user.username,
            full_name=data["full_name"],
            phone=data["phone"],
            service=data["service"],
            preferred_time=preferred_time,
            comment=data.get("comment") or None,
        )
    else:
        request_id = int(datetime.now().timestamp())

    await message.answer(booking_summary_text(data))

    if settings.database_enabled:
        await message.answer(
            booking_created_text(request_id),
            reply_markup=main_menu_keyboard(),
        )
    else:
        await message.answer(
            TEST_MODE_TEXT,
            reply_markup=main_menu_keyboard(),
        )

    await state.clear()

    if not settings.database_enabled:
        return

    admin_text = admin_request_text(
        request_id=request_id,
        data=data,
        user_id=message.from_user.id,
        username=message.from_user.username or "",
    )
    keyboard = admin_decision_keyboard(request_id)

    for admin_id in settings.admins:
        try:
            await message.bot.send_message(admin_id, admin_text, reply_markup=keyboard)
        except Exception:
            continue
