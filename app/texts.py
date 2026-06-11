from datetime import datetime
from html import escape

from app.booking_statuses import payment_status_label, status_label
from app.config import settings
from app.services import format_money
from app.time_utils import to_business_time


def html_escape(value: object) -> str:
    return escape(str(value), quote=True)


def _format_datetime(value: datetime) -> str:
    return value.strftime("%d.%m.%Y %H:%M")


def _format_deadline(value: datetime | None) -> str:
    if value is None:
        return "-"
    return _format_datetime(to_business_time(value))


START_TEXT = (
    "Привет. Добро пожаловать в салон «Золотые ручки».\n"
    "Здесь можно быстро записаться на услугу."
)

HELP_TEXT = (
    "Команды:\n"
    "/start - главное меню\n"
    "/help - помощь\n"
    "/book - записаться\n"
)

ADMIN_HELP_SUFFIX = "/admin - админ-панель"

ASK_FULL_NAME = "Введите ваше имя:"
ASK_PHONE = "Введите номер телефона:"
ASK_SERVICE = "Выберите услугу:"
ASK_BOOKING_DATE = "Выберите удобную дату:"
ASK_BOOKING_TIME = "Выберите свободное время:"
ASK_COMMENT = (
    "Добавьте комментарий к записи. "
    "Если он не нужен, нажмите «Пропустить»."
)
ASK_CONFIRMATION = "Проверьте данные и выберите действие:"

NO_AVAILABLE_DATES_TEXT = (
    "Свободных дат пока нет. "
    "Попробуйте позже или выберите другую услугу."
)
NO_AVAILABLE_TIMES_TEXT = (
    "На выбранную дату свободных окон нет. "
    "Выберите другую дату."
)
TEST_MODE_TEXT = (
    "Тестовый режим: заявка не сохранена в базе данных. "
    "Но весь сценарий записи уже работает."
)
INVALID_NAME_TEXT = (
    "Введите корректное имя: не короче 2 символов, "
    "без цифр и лишних символов."
)
INVALID_PHONE_TEXT = (
    "Введите корректный номер телефона. "
    "Пример: +79991234567"
)
BOOKING_CANCELLED_TEXT = "Оформление записи отменено."
SLOT_BECAME_BUSY_TEXT = (
    "Это время только что стало недоступно. "
    "Выберите другой слот."
)
DB_DISABLED_TEXT = (
    "База данных отключена. "
    "Работает только тестовый режим."
)
PAYMENTS_DISABLED_TEXT = (
    "Онлайн-оплата временно недоступна. "
    "Заявка отправлена администратору без онлайн-оплаты."
)
INVOICE_SEND_FAILED_TEXT = (
    "Не удалось отправить счет. Бронь сохранена до указанного срока. "
    "Нажмите «Отправить счет снова»."
)
PAYMENT_EXPIRED_TEXT = (
    "Срок оплаты брони истек, поэтому слот освобожден. "
    "Вы можете выбрать другое время через «Записаться»."
)
PAYMENT_CANCELLED_TEXT = "Бронь отменена, слот освобожден."
PAYMENT_ALREADY_PROCESSED_TEXT = "Этот счет уже обработан или недоступен."


def booking_created_text(request_id: int) -> str:
    return (
        "Ваша заявка отправлена на рассмотрение администратору. "
        f"Номер: <b>#{html_escape(request_id)}</b>."
    )


def pending_booking_text(row: dict) -> str:
    return (
        f"Слот забронирован. Номер записи: <b>#{html_escape(row['id'])}</b>.\n"
        f"К оплате: <b>{html_escape(format_money(row['price_amount'], row['currency']))}</b>.\n"
        f"Оплатите до <b>{html_escape(_format_deadline(row['payment_deadline_at']))}</b>. "
        "После оплаты заявка поступит администратору."
    )


def successful_payment_text(row: dict) -> str:
    return (
        f"Оплата записи <b>#{html_escape(row['id'])}</b> прошла успешно. "
        "Заявка отправлена администратору на подтверждение."
    )


def payment_manual_review_text(row: dict) -> str:
    return (
        f"Оплата записи <b>#{html_escape(row['id'])}</b> получена, "
        "но бронь требует ручной проверки. Администратор свяжется с вами."
    )


def booking_summary_text(data: dict) -> str:
    comment = data.get("comment") or "-"
    return (
        "Проверьте запись:\n"
        f"Имя: <b>{html_escape(data['full_name'])}</b>\n"
        f"Телефон: <b>{html_escape(data['phone'])}</b>\n"
        f"Услуга: <b>{html_escape(data['service'])}</b>\n"
        f"Стоимость: <b>{html_escape(format_money(int(data['price_amount']), data['currency']))}</b>\n"
        f"Дата: <b>{html_escape(data['booking_date_label'])}</b>\n"
        f"Время: <b>{html_escape(data['booking_time'])}</b>\n"
        f"Комментарий: <b>{html_escape(comment)}</b>"
    )


def admin_booking_text(row: dict) -> str:
    comment = row.get("comment") or "-"
    username = row.get("username") or "-"
    paid_at = row.get("paid_at")
    deadline = row.get("payment_deadline_at")
    payment_details = (
        f"Стоимость: <b>{html_escape(format_money(row.get('price_amount'), row.get('currency')))}</b>\n"
        f"Оплата: <b>{html_escape(payment_status_label(row.get('payment_status', 'not_required')))}</b>\n"
    )
    if paid_at is not None:
        payment_details += (
            f"Оплачено: <b>{html_escape(_format_deadline(paid_at))}</b>\n"
        )
    elif deadline is not None:
        payment_details += (
            f"Оплатить до: <b>{html_escape(_format_deadline(deadline))}</b>\n"
        )

    return (
        f"Запись <b>#{html_escape(row['id'])}</b> "
        f"({html_escape(status_label(row['status']))})\n"
        f"Клиент: <b>{html_escape(row['full_name'])}</b>\n"
        f"Телефон: <b>{html_escape(row['phone'])}</b>\n"
        f"Услуга: <b>{html_escape(row['service'])}</b>\n"
        f"{payment_details}"
        f"Начало: <b>{html_escape(_format_datetime(row['start_at']))}</b>\n"
        f"Окончание: <b>{html_escape(row['end_at'].strftime('%H:%M'))}</b>\n"
        f"Комментарий: <b>{html_escape(comment)}</b>\n"
        f"ID пользователя: <code>{html_escape(row['user_id'])}</code>\n"
        f"Имя пользователя: <code>{html_escape(username)}</code>"
    )


def admin_status_changed_text(booking_id: int, status: str) -> str:
    return (
        f"Запись #{html_escape(booking_id)} обновлена: "
        f"<b>{html_escape(status_label(status))}</b>."
    )


def client_status_changed_text(
    booking_id: int,
    status: str,
    payment_status: str = "not_required",
) -> str:
    messages = {
        "confirmed": "подтверждена",
        "rejected": "отклонена",
        "cancelled": "отменена",
        "reschedule": "требует переноса, администратор свяжется с вами",
    }
    status_text = messages.get(status, status_label(status))
    result = (
        f"Ваша запись #{html_escape(booking_id)} "
        f"{html_escape(status_text)}."
    )
    if payment_status == "paid" and status in ("rejected", "cancelled"):
        result += (
            " Оплата сохранена; возврат обрабатывается "
            "администратором вручную."
        )
    return result


def reminder_text(row: dict, kind: str) -> str:
    when = "24 часа" if kind == "24h" else "3 часа"
    return (
        f"Напоминаем: через {when} у вас запись.\n"
        f"Услуга: <b>{html_escape(row['service'])}</b>\n"
        f"Дата и время: <b>{html_escape(_format_datetime(row['start_at']))}</b>\n"
        f"Адрес: <b>{html_escape(settings.salon_address)}</b>"
    )
