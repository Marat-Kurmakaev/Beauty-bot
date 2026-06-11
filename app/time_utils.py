from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.config import settings


try:
    BUSINESS_TIMEZONE = ZoneInfo(settings.business_timezone)
except ZoneInfoNotFoundError as exc:
    raise RuntimeError(
        f"Unknown BUSINESS_TIMEZONE: {settings.business_timezone}"
    ) from exc


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def business_now() -> datetime:
    return utc_now().astimezone(BUSINESS_TIMEZONE)


def business_now_naive() -> datetime:
    return business_now().replace(tzinfo=None)


def payment_deadline_from(now: datetime | None = None) -> datetime:
    current = now or utc_now()
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return current + timedelta(minutes=settings.payment_deadline_minutes)


def to_business_time(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=BUSINESS_TIMEZONE)
    return value.astimezone(BUSINESS_TIMEZONE)
