import asyncio
import logging
from contextlib import suppress
from datetime import datetime, timedelta

from aiogram import Bot

from app import db
from app.config import settings
from app.texts import PAYMENT_EXPIRED_TEXT, reminder_text
from app.time_utils import business_now_naive

logger = logging.getLogger(__name__)


def is_reminder_due(start_at: datetime, now: datetime, kind: str) -> bool:
    time_left = start_at - now
    if kind == "24h":
        return timedelta(hours=3) < time_left <= timedelta(hours=24)
    if kind == "3h":
        return timedelta(0) < time_left <= timedelta(hours=3)
    raise ValueError(f"Unknown reminder kind: {kind}")


async def expire_unpaid_bookings(bot: Bot) -> int:
    rows = await db.expire_unpaid_bookings()
    for row in rows:
        try:
            await bot.send_message(int(row["user_id"]), PAYMENT_EXPIRED_TEXT)
        except Exception:
            logger.exception(
                "Failed to notify user %s about expired booking %s",
                row["user_id"],
                row["id"],
            )
    return len(rows)


async def send_due_reminders(bot: Bot) -> int:
    sent = 0
    now_local = business_now_naive()
    for kind in ("24h", "3h"):
        rows = await db.get_due_reminders(now_local, kind)
        for row in rows:
            if not is_reminder_due(row["start_at"], now_local, kind):
                continue
            try:
                await bot.send_message(
                    int(row["user_id"]),
                    reminder_text(dict(row), kind),
                )
                await db.mark_reminder_sent(int(row["id"]), kind)
                sent += 1
            except Exception as exc:
                logger.exception(
                    "Failed to send %s reminder for booking %s",
                    kind,
                    row["id"],
                )
                with suppress(Exception):
                    await db.mark_reminder_error(
                        int(row["id"]),
                        f"{type(exc).__name__}: {exc}",
                    )
    return sent


async def scheduler_loop(bot: Bot) -> None:
    while True:
        try:
            await expire_unpaid_bookings(bot)
        except Exception:
            logger.exception("Failed to expire unpaid bookings")

        try:
            await send_due_reminders(bot)
        except Exception:
            logger.exception("Failed to process reminders")

        await asyncio.sleep(settings.scheduler_interval_seconds)
