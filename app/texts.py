from html import escape
from datetime import datetime


def html_escape(value: object) -> str:
    return escape(str(value), quote=True)


def _status_label(status: str) -> str:
    labels = {
        "new": "новая",
        "confirmed": "подтверждена",
        "rejected": "отклонена",
        "cancelled": "отменена",
        "reschedule": "нужно перенести",
    }
    return labels.get(status, status)


def _format_datetime(dt: datetime) -> str:
    return dt.strftime("%d.%m.%Y %H:%M")


START_TEXT = (
    "Привет. Добро пожаловать в салон 'Золотые ручки'.\n"
    "Здесь можно быстро оставить заявку на запись."
)

HELP_TEXT = (
    "Команды:\n"
    "/start - главное меню\n"
    "/help - помощь\n"
    "/book - оставить заявку\n"
)

ADMIN_HELP_SUFFIX = "/admin - админ-панель"

ASK_FULL_NAME = "Введите ваше имя:"
ASK_PHONE = "Введите номер телефона:"
ASK_SERVICE = "Выберите услугу:"
ASK_BOOKING_DATE = "Выберите удобную дату:"
ASK_BOOKING_TIME = "Выберите свободное время:"
ASK_COMMENT = (
    "Добавьте комментарий к заявке. "
    "Если он не нужен, нажмите «Пропустить»."
)
ASK_CONFIRMATION = "Проверьте заявку и выберите действие:"

NO_AVAILABLE_DATES_TEXT = (
    "Свободных дат пока нет. "
    "Попробуйте позже или выберите другую услугу."
)

NO_AVAILABLE_TIMES_TEXT = (
    "На выбранную дату свободных окон нет. "
    "Выберите другую дату."
)

TEST_MODE_TEXT = (
    "Тестовый режим: заявка не сохранена в базу данных. "
    "Но весь сценарий записи уже работает."
)

INVALID_NAME_TEXT = (
    "Введите корректное имя: не короче 2 символов, "
    "без цифр и мусорных символов."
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


def booking_created_text(request_id: int) -> str:
    return (
        f"Ваша заявка отправлена на рассмотрение администратору. "
        f"Номер: <b>#{html_escape(request_id)}</b>. "
    )


def booking_summary_text(data: dict[str, str]) -> str:
    comment = data.get("comment") or "-"
    return (
        "Проверьте заявку:\n"
        f"Имя: <b>{html_escape(data['full_name'])}</b>\n"
        f"Телефон: <b>{html_escape(data['phone'])}</b>\n"
        f"Услуга: <b>{html_escape(data['service'])}</b>\n"
        f"Дата: <b>{html_escape(data['booking_date_label'])}</b>\n"
        f"Время: <b>{html_escape(data['booking_time'])}</b>\n"
        f"Комментарий: <b>{html_escape(comment)}</b>"
    )


def admin_booking_text(row: dict) -> str:
    comment = row.get("comment") or "-"
    username = row.get("username") or "-"

    return (
        f"Запись <b>#{html_escape(row['id'])}</b> "
        f"({html_escape(_status_label(row['status']))})\n"
        f"Клиент: <b>{html_escape(row['full_name'])}</b>\n"
        f"Телефон: <b>{html_escape(row['phone'])}</b>\n"
        f"Услуга: <b>{html_escape(row['service'])}</b>\n"
        f"Начало: <b>{html_escape(_format_datetime(row['start_at']))}</b>\n"
        f"Окончание: <b>{html_escape(row['end_at'].strftime('%H:%M'))}</b>\n"
        f"Комментарий: <b>{html_escape(comment)}</b>\n"
        f"ID пользователя: <code>{html_escape(row['user_id'])}</code>\n"
        f"Имя пользователя: <code>{html_escape(username)}</code>"
    )


def admin_status_changed_text(booking_id: int, status: str) -> str:
    return (
        f"Запись #{html_escape(booking_id)} обновлена: "
        f"<b>{html_escape(_status_label(status))}</b>."
    )


def client_status_changed_text(booking_id: int, status: str) -> str:
    messages = {
        "confirmed": "подтверждена",
        "rejected": "отклонена",
        "cancelled": "отменена",
        "reschedule": "требует переноса, администратор свяжется с вами",
    }

    status_text = messages.get(status, status)

    return (
        f"Ваша запись #{html_escape(booking_id)} "
        f"{html_escape(status_text)}."
    )
