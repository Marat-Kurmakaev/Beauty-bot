from dataclasses import dataclass

from decouple import config


def _parse_admins(raw_admins: str) -> set[int]:
    admins: set[int] = set()
    for chunk in raw_admins.split(","):
        value = chunk.strip()
        if value.isdigit():
            admins.add(int(value))
    return admins


@dataclass(frozen=True)
class Settings:
    token: str
    database_dsn: str
    database_enabled: bool
    admins: set[int]
    payment_provider_token: str
    payment_currency: str
    payment_mode: str
    payment_deadline_minutes: int
    payment_description_prefix: str
    business_timezone: str
    salon_address: str
    scheduler_interval_seconds: int

    @property
    def payments_enabled(self) -> bool:
        return bool(self.payment_provider_token)


def load_settings() -> Settings:
    token = config("TOKEN", default="").strip()
    if not token:
        raise RuntimeError("TOKEN is empty in .env")

    database_dsn = config("DATABASE_DSN", default=config("PG_LOGIN", default="")).strip()
    admins_raw = config("ADMINS", default="")
    admins = _parse_admins(admins_raw)
    payment_currency = config("PAYMENT_CURRENCY", default="RUB").strip().upper()
    payment_deadline_minutes = config(
        "PAYMENT_DEADLINE_MINUTES",
        default=15,
        cast=int,
    )
    scheduler_interval_seconds = config(
        "SCHEDULER_INTERVAL_SECONDS",
        default=60,
        cast=int,
    )

    if len(payment_currency) != 3 or not payment_currency.isalpha():
        raise RuntimeError("PAYMENT_CURRENCY must be a three-letter currency code")
    if payment_deadline_minutes <= 0:
        raise RuntimeError("PAYMENT_DEADLINE_MINUTES must be positive")
    if scheduler_interval_seconds <= 0:
        raise RuntimeError("SCHEDULER_INTERVAL_SECONDS must be positive")

    return Settings(
        token=token,
        database_dsn=database_dsn,
        database_enabled=bool(database_dsn),
        admins=admins,
        payment_provider_token=config(
            "PAYMENT_PROVIDER_TOKEN",
            default="",
        ).strip(),
        payment_currency=payment_currency,
        payment_mode=config("PAYMENT_MODE", default="test").strip().lower(),
        payment_deadline_minutes=payment_deadline_minutes,
        payment_description_prefix=config(
            "PAYMENT_DESCRIPTION_PREFIX",
            default="Запись в салон",
        ).strip(),
        business_timezone=config(
            "BUSINESS_TIMEZONE",
            default="Europe/Moscow",
        ).strip(),
        salon_address=config(
            "SALON_ADDRESS",
            default="Адрес уточните у администратора",
        ).strip(),
        scheduler_interval_seconds=scheduler_interval_seconds,
    )


settings = load_settings()
