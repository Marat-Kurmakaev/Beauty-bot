import logging

from aiogram import F, Bot, Router
from aiogram.types import CallbackQuery, LabeledPrice, Message, PreCheckoutQuery

from app import db
from app.booking_statuses import STATUS_PAYMENT_FAILED
from app.config import settings
from app.keyboards import admin_booking_actions_keyboard
from app.texts import (
    PAYMENT_ALREADY_PROCESSED_TEXT,
    PAYMENT_CANCELLED_TEXT,
    admin_booking_text,
    payment_manual_review_text,
    successful_payment_text,
)

router = Router()
logger = logging.getLogger(__name__)


async def send_booking_invoice(bot: Bot, booking: dict) -> None:
    if not settings.payments_enabled:
        raise RuntimeError("PAYMENT_PROVIDER_TOKEN is not configured")

    payment = await db.get_or_create_payment(int(booking["id"]))
    if payment is None:
        raise RuntimeError("Booking is no longer available for payment")

    title = str(booking["service"])[:32]
    description = (
        f"{settings.payment_description_prefix}. "
        f"Запись #{booking['id']} на "
        f"{booking['start_at'].strftime('%d.%m.%Y %H:%M')}"
    )[:255]
    await bot.send_invoice(
        chat_id=int(booking["user_id"]),
        title=title,
        description=description,
        payload=str(payment["invoice_payload"]),
        provider_token=settings.payment_provider_token,
        currency=str(payment["currency"]),
        prices=[
            LabeledPrice(
                label=str(booking["service"])[:32],
                amount=int(payment["amount"]),
            )
        ],
    )


@router.pre_checkout_query()
async def process_pre_checkout(query: PreCheckoutQuery) -> None:
    if not settings.database_enabled:
        await query.answer(
            ok=False,
            error_message="Оплата временно недоступна.",
        )
        return

    try:
        is_valid, error_message = await db.authorize_pre_checkout(
            payload=query.invoice_payload,
            user_id=query.from_user.id,
            amount=query.total_amount,
            currency=query.currency,
        )
    except Exception:
        logger.exception(
            "Pre-checkout validation failed for user %s",
            query.from_user.id,
        )
        await query.answer(
            ok=False,
            error_message="Не удалось проверить бронь. Попробуйте еще раз.",
        )
        return

    if is_valid:
        await query.answer(ok=True)
    else:
        await query.answer(
            ok=False,
            error_message=error_message or "Оплата недоступна.",
        )


@router.message(F.successful_payment)
async def process_successful_payment(message: Message) -> None:
    payment = message.successful_payment
    if payment is None or message.from_user is None:
        return
    if not settings.database_enabled:
        logger.error("Successful payment received while database is disabled")
        await message.answer(
            "Оплата получена. Администратор проверит платеж вручную."
        )
        return

    try:
        booking, changed, accepted = await db.complete_payment(
            payload=payment.invoice_payload,
            user_id=message.from_user.id,
            amount=payment.total_amount,
            currency=payment.currency,
            telegram_charge_id=payment.telegram_payment_charge_id,
            provider_charge_id=payment.provider_payment_charge_id,
        )
    except Exception:
        logger.exception(
            "Failed to persist successful payment for user %s",
            message.from_user.id,
        )
        await message.answer(
            "Оплата получена. Администратор проверит платеж вручную."
        )
        return
    if booking is None or not accepted:
        logger.error(
            "Successful payment could not be matched: user=%s payload=%s",
            message.from_user.id,
            payment.invoice_payload,
        )
        await message.answer(
            "Оплата получена, но ее не удалось автоматически связать с записью. "
            "Администратор проверит платеж."
        )
        return

    row = dict(booking)
    if row["status"] == STATUS_PAYMENT_FAILED:
        await message.answer(payment_manual_review_text(row))
    else:
        await message.answer(successful_payment_text(row))

    if not changed:
        return

    for admin_id in settings.admins:
        try:
            await message.bot.send_message(
                admin_id,
                admin_booking_text(row),
                reply_markup=admin_booking_actions_keyboard(
                    int(row["id"]),
                    str(row["status"]),
                    str(row["payment_status"]),
                ),
            )
        except Exception:
            logger.exception(
                "Failed to notify admin %s about paid booking %s",
                admin_id,
                row["id"],
            )


@router.callback_query(F.data.startswith("payment:"))
async def process_payment_action(callback: CallbackQuery) -> None:
    raw_data = callback.data or ""
    parts = raw_data.split(":")
    if len(parts) != 3 or not parts[1].isdigit():
        await callback.answer("Некорректные данные кнопки.", show_alert=True)
        return

    booking_id = int(parts[1])
    action = parts[2]
    booking = await db.get_booking(booking_id)
    if booking is None or int(booking["user_id"]) != callback.from_user.id:
        await callback.answer("Бронь не найдена.", show_alert=True)
        return

    if action == "retry":
        try:
            await send_booking_invoice(callback.bot, dict(booking))
        except Exception:
            logger.exception(
                "Failed to resend invoice for booking %s",
                booking_id,
            )
            await callback.answer(
                PAYMENT_ALREADY_PROCESSED_TEXT,
                show_alert=True,
            )
            return
        await callback.answer("Счет отправлен.")
        return

    if action == "cancel":
        row = await db.cancel_pending_booking(
            booking_id,
            callback.from_user.id,
        )
        if row is None:
            await callback.answer(
                PAYMENT_ALREADY_PROCESSED_TEXT,
                show_alert=True,
            )
            return
        if callback.message is not None:
            await callback.message.edit_reply_markup(reply_markup=None)
            await callback.message.answer(PAYMENT_CANCELLED_TEXT)
        await callback.answer("Бронь отменена.")
        return

    await callback.answer("Неизвестное действие.", show_alert=True)
