import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from app import db
from app.config import settings
from app.routers.admin import router as admin_router
from app.routers.booking import router as booking_router
from app.routers.payments import router as payments_router
from app.routers.start import router as start_router
from app.reminders import scheduler_loop


async def main() -> None:
    logging.basicConfig(level=logging.INFO)

    if settings.database_enabled:
        await db.connect(settings.database_dsn)
        await db.init_schema()
    else:
        logging.warning("База данных отключена. Бот работает в тестовом режиме.")

    bot = Bot(
        token=settings.token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()

    dp.include_router(start_router)
    dp.include_router(booking_router)
    dp.include_router(payments_router)
    dp.include_router(admin_router)

    scheduler_task: asyncio.Task | None = None
    if settings.database_enabled:
        scheduler_task = asyncio.create_task(
            scheduler_loop(bot),
            name="payments-reminders-scheduler",
        )

    try:
        await bot.delete_webhook(drop_pending_updates=False)
        await dp.start_polling(bot)
    finally:
        if scheduler_task is not None:
            scheduler_task.cancel()
            try:
                await scheduler_task
            except asyncio.CancelledError:
                pass
        if settings.database_enabled:
            await db.close()
        await bot.session.close()


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
