from dataclasses import dataclass

from app.config import settings


@dataclass(frozen=True)
class Service:
    duration_minutes: int
    price_amount: int
    currency: str


SERVICES: dict[str, Service] = {
    "Маникюр": Service(
        duration_minutes=60,
        price_amount=250_000,
        currency=settings.payment_currency,
    ),
    "Маникюр + покрытие": Service(
        duration_minutes=90,
        price_amount=350_000,
        currency=settings.payment_currency,
    ),
    "Снятие + маникюр + покрытие": Service(
        duration_minutes=120,
        price_amount=450_000,
        currency=settings.payment_currency,
    ),
}


def format_money(amount: int | None, currency: str | None) -> str:
    if amount is None or not currency:
        return "-"

    major, minor = divmod(amount, 100)
    formatted = f"{major:,}".replace(",", " ")
    if minor:
        formatted = f"{formatted},{minor:02d}"
    return f"{formatted} {currency}"


def price_list_text() -> str:
    lines = ["Прайс:"]
    for name, service in SERVICES.items():
        lines.append(
            f"• {name} — {format_money(service.price_amount, service.currency)}, "
            f"{service.duration_minutes} мин."
        )
    return "\n".join(lines)
