from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from app.config import settings
from app.keyboards import main_menu_keyboard
from app.services import price_list_text
from app.texts import ADMIN_HELP_SUFFIX, HELP_TEXT, START_TEXT, html_escape

router = Router()


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(START_TEXT, reply_markup=main_menu_keyboard())


def _is_admin(user_id: int) -> bool:
    return user_id in settings.admins

@router.message(Command("help"))
@router.message(F.text == "Помощь")
async def cmd_help(message: Message) -> None:
    help_text = HELP_TEXT
    if message.from_user is not None and _is_admin(message.from_user.id):
        help_text = f"{HELP_TEXT}\n{ADMIN_HELP_SUFFIX}"
    await message.answer(help_text, reply_markup=main_menu_keyboard())

@router.message(F.text == "Цены")
async def show_prices(message: Message) -> None:
    await message.answer(price_list_text(), reply_markup=main_menu_keyboard())


@router.message(F.text == "Адрес")
async def show_address(message: Message) -> None:
    await message.answer(
        f"Адрес: {html_escape(settings.salon_address)}",
        reply_markup=main_menu_keyboard(),
    )
