from datetime import date, datetime

import asyncpg
from asyncpg import Pool, Record
from asyncpg.exceptions import ExclusionViolationError

ACTIVE_BOOKING_STATUSES = ("new", "confirmed")
TODAY_VISIBLE_STATUSES = ("new", "confirmed", "reschedule")

_pool: Pool | None = None


def _get_pool() -> Pool:
    if _pool is None:
        raise RuntimeError("Пул базы данных не инициализирован")
    return _pool


async def connect(dsn: str) -> None:
    global _pool
    if _pool is None:
        _pool = await asyncpg.create_pool(dsn=dsn, min_size=1, max_size=10)


async def close() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


async def init_schema() -> None:
    pool = _get_pool()
    async with pool.acquire() as conn:
        await conn.execute("CREATE EXTENSION IF NOT EXISTS btree_gist;")
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS bookings (
                id BIGSERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL,
                username TEXT,
                full_name TEXT NOT NULL,
                phone TEXT NOT NULL,
                service TEXT NOT NULL,
                service_duration_minutes INTEGER NOT NULL,
                booking_date DATE NOT NULL,
                start_at TIMESTAMP NOT NULL,
                end_at TIMESTAMP NOT NULL,
                comment TEXT,
                status TEXT NOT NULL DEFAULT 'new',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        await conn.execute(
            """
            ALTER TABLE bookings
            DROP CONSTRAINT IF EXISTS bookings_no_overlap;
            """
        )
        await conn.execute(
            """
            ALTER TABLE bookings
            ADD CONSTRAINT bookings_no_overlap
            EXCLUDE USING gist (
                tsrange(start_at, end_at, '[)') WITH &&
            )
            WHERE (status IN ('new', 'confirmed'));
            """
        )
        await conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_bookings_status ON bookings(status);
            CREATE INDEX IF NOT EXISTS idx_bookings_date ON bookings(booking_date);
            CREATE INDEX IF NOT EXISTS idx_bookings_start_at ON bookings(start_at);
            """
        )


async def get_busy_windows(day: date) -> list[Record]:
    pool = _get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT start_at, end_at
            FROM bookings
            WHERE booking_date = $1
              AND status = ANY($2::text[])
            ORDER BY start_at;
            """,
            day,
            list(ACTIVE_BOOKING_STATUSES),
        )
    return list(rows)


async def create_booking(
    user_id: int,
    username: str | None,
    full_name: str,
    phone: str,
    service: str,
    service_duration_minutes: int,
    booking_date: date,
    start_at: datetime,
    end_at: datetime,
    comment: str | None,
) -> Record | None:
    pool = _get_pool()
    async with pool.acquire() as conn:
        try:
            row = await conn.fetchrow(
                """
                INSERT INTO bookings (
                    user_id,
                    username,
                    full_name,
                    phone,
                    service,
                    service_duration_minutes,
                    booking_date,
                    start_at,
                    end_at,
                    comment
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
                RETURNING *;
                """,
                user_id,
                username,
                full_name,
                phone,
                service,
                service_duration_minutes,
                booking_date,
                start_at,
                end_at,
                comment,
            )
        except ExclusionViolationError:
            return None
    return row


async def get_booking(booking_id: int) -> Record | None:
    pool = _get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM bookings WHERE id = $1;",
            booking_id,
        )
    return row


async def get_new_bookings(limit: int = 20) -> list[Record]:
    pool = _get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT *
            FROM bookings
            WHERE status = 'new'
            ORDER BY start_at ASC
            LIMIT $1;
            """,
            limit,
        )
    return list(rows)


async def get_today_bookings(day: date, limit: int = 50) -> list[Record]:
    pool = _get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT *
            FROM bookings
            WHERE booking_date = $1
              AND status = ANY($2::text[])
            ORDER BY start_at ASC
            LIMIT $3;
            """,
            day,
            list(TODAY_VISIBLE_STATUSES),
            limit,
        )
    return list(rows)


async def update_booking_status(
    booking_id: int,
    status: str,
    allowed_from: tuple[str, ...],
) -> Record | None:
    pool = _get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            UPDATE bookings
            SET status = $2, updated_at = NOW()
            WHERE id = $1
              AND status = ANY($3::text[])
            RETURNING *;
            """,
            booking_id,
            status,
            list(allowed_from),
        )
    return row
