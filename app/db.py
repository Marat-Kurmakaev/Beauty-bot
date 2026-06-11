from datetime import date, datetime
from secrets import token_urlsafe

import asyncpg
from asyncpg import Pool, Record
from asyncpg.exceptions import ExclusionViolationError

from app.booking_statuses import (
    ACTIVE_BOOKING_STATUSES,
    PAYMENT_CANCELLED,
    PAYMENT_EXPIRED,
    PAYMENT_NOT_REQUIRED,
    PAYMENT_PAID,
    PAYMENT_PENDING,
    PAYMENT_PRE_CHECKOUT,
    STATUS_CANCELLED,
    STATUS_CONFIRMED,
    STATUS_EXPIRED,
    STATUS_NEW,
    STATUS_PAYMENT_FAILED,
    STATUS_PENDING_PAYMENT,
    TODAY_VISIBLE_STATUSES,
)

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


async def _ensure_overlap_constraint(conn: asyncpg.Connection) -> None:
    constraint_definition = await conn.fetchval(
        """
        SELECT pg_get_constraintdef(oid)
        FROM pg_constraint
        WHERE conrelid = 'bookings'::regclass
          AND conname = 'bookings_no_overlap';
        """
    )
    if constraint_definition and all(
        status in constraint_definition for status in ACTIVE_BOOKING_STATUSES
    ):
        return

    conflict = await conn.fetchrow(
        """
        SELECT first_booking.id AS first_id, second_booking.id AS second_id
        FROM bookings AS first_booking
        JOIN bookings AS second_booking
          ON first_booking.id < second_booking.id
         AND first_booking.status = ANY($1::text[])
         AND second_booking.status = ANY($1::text[])
         AND tsrange(
             first_booking.start_at,
             first_booking.end_at,
             '[)'
         ) && tsrange(
             second_booking.start_at,
             second_booking.end_at,
             '[)'
         )
        LIMIT 1;
        """,
        list(ACTIVE_BOOKING_STATUSES),
    )
    if conflict is not None:
        raise RuntimeError(
            "Нельзя обновить constraint пересечения слотов: "
            f"конфликтуют записи #{conflict['first_id']} и #{conflict['second_id']}"
        )

    async with conn.transaction():
        await conn.execute(
            "ALTER TABLE bookings DROP CONSTRAINT IF EXISTS bookings_no_overlap;"
        )
        await conn.execute(
            """
            ALTER TABLE bookings
            ADD CONSTRAINT bookings_no_overlap
            EXCLUDE USING gist (
                tsrange(start_at, end_at, '[)') WITH &&
            )
            WHERE (
                status IN ('pending_payment', 'new', 'paid', 'confirmed')
            );
            """
        )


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
                ADD COLUMN IF NOT EXISTS price_amount INTEGER,
                ADD COLUMN IF NOT EXISTS currency TEXT,
                ADD COLUMN IF NOT EXISTS payment_status TEXT
                    NOT NULL DEFAULT 'not_required',
                ADD COLUMN IF NOT EXISTS payment_deadline_at TIMESTAMPTZ,
                ADD COLUMN IF NOT EXISTS paid_at TIMESTAMPTZ,
                ADD COLUMN IF NOT EXISTS reminder_24h_sent_at TIMESTAMPTZ,
                ADD COLUMN IF NOT EXISTS reminder_3h_sent_at TIMESTAMPTZ,
                ADD COLUMN IF NOT EXISTS reminder_1h_sent_at TIMESTAMPTZ,
                ADD COLUMN IF NOT EXISTS last_reminder_error TEXT;
            """
        )
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS payments (
                id BIGSERIAL PRIMARY KEY,
                booking_id BIGINT NOT NULL
                    REFERENCES bookings(id) ON DELETE CASCADE,
                user_id BIGINT NOT NULL,
                amount INTEGER NOT NULL,
                currency TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                provider TEXT NOT NULL DEFAULT 'telegram',
                invoice_payload TEXT NOT NULL UNIQUE,
                telegram_payment_charge_id TEXT UNIQUE,
                provider_payment_charge_id TEXT,
                error TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                paid_at TIMESTAMPTZ,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        await conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_bookings_status
                ON bookings(status);
            CREATE INDEX IF NOT EXISTS idx_bookings_date
                ON bookings(booking_date);
            CREATE INDEX IF NOT EXISTS idx_bookings_start_at
                ON bookings(start_at);
            CREATE INDEX IF NOT EXISTS idx_bookings_payment_deadline
                ON bookings(payment_deadline_at);
            CREATE INDEX IF NOT EXISTS idx_payments_booking_id
                ON payments(booking_id);
            CREATE INDEX IF NOT EXISTS idx_payments_status
                ON payments(status);
            CREATE INDEX IF NOT EXISTS idx_payments_payload
                ON payments(invoice_payload);
            CREATE UNIQUE INDEX IF NOT EXISTS idx_payments_provider_charge
                ON payments(provider_payment_charge_id)
                WHERE provider_payment_charge_id IS NOT NULL;
            CREATE UNIQUE INDEX IF NOT EXISTS idx_payments_active_booking
                ON payments(booking_id)
                WHERE status IN ('pending', 'pre_checkout');
            """
        )
        await _ensure_overlap_constraint(conn)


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
    price_amount: int | None = None,
    currency: str | None = None,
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
                    comment,
                    price_amount,
                    currency,
                    payment_status
                )
                VALUES (
                    $1, $2, $3, $4, $5, $6, $7, $8, $9, $10,
                    $11, $12, $13
                )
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
                price_amount,
                currency,
                PAYMENT_NOT_REQUIRED,
            )
        except ExclusionViolationError:
            return None
    return row


async def create_pending_booking(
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
    price_amount: int,
    currency: str,
    payment_deadline_at: datetime,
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
                    comment,
                    status,
                    price_amount,
                    currency,
                    payment_status,
                    payment_deadline_at
                )
                VALUES (
                    $1, $2, $3, $4, $5, $6, $7, $8, $9, $10,
                    $11, $12, $13, $14, $15
                )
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
                STATUS_PENDING_PAYMENT,
                price_amount,
                currency,
                PAYMENT_PENDING,
                payment_deadline_at,
            )
        except ExclusionViolationError:
            return None
    return row


async def get_booking(booking_id: int) -> Record | None:
    pool = _get_pool()
    async with pool.acquire() as conn:
        return await conn.fetchrow(
            "SELECT * FROM bookings WHERE id = $1;",
            booking_id,
        )


async def get_new_bookings(limit: int = 20) -> list[Record]:
    return await get_bookings_by_filter("new", limit)


async def get_bookings_by_filter(kind: str, limit: int = 50) -> list[Record]:
    filters = {
        "new": "status = 'new'",
        "paid": (
            "payment_status = 'paid' AND status IN "
            "('new', 'paid', 'confirmed', 'payment_failed')"
        ),
        "pending_payment": (
            "status = 'pending_payment' AND payment_status IN "
            "('pending', 'pre_checkout')"
        ),
        "expired": "status = 'expired' OR payment_status = 'expired'",
    }
    condition = filters.get(kind)
    if condition is None:
        raise ValueError(f"Unknown booking filter: {kind}")

    pool = _get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""
            SELECT *
            FROM bookings
            WHERE {condition}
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
    require_paid: bool = False,
) -> Record | None:
    pool = _get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                """
                UPDATE bookings
                SET status = $2,
                    payment_status = CASE
                        WHEN $2 = $5
                         AND payment_status IN ($6, $7)
                        THEN $8
                        ELSE payment_status
                    END,
                    updated_at = NOW()
                WHERE id = $1
                  AND status = ANY($3::text[])
                  AND NOT (
                      $2 = $5
                      AND payment_status = $7
                  )
                  AND (
                      NOT $4
                      OR payment_status IN ('paid', 'not_required')
                  )
                RETURNING *;
                """,
                booking_id,
                status,
                list(allowed_from),
                require_paid,
                STATUS_CANCELLED,
                PAYMENT_PENDING,
                PAYMENT_PRE_CHECKOUT,
                PAYMENT_CANCELLED,
            )
            if row is not None and status == STATUS_CANCELLED:
                await conn.execute(
                    """
                    UPDATE payments
                    SET status = $2, updated_at = NOW()
                    WHERE booking_id = $1
                      AND status IN ($3, $4);
                    """,
                    booking_id,
                    PAYMENT_CANCELLED,
                    PAYMENT_PENDING,
                    PAYMENT_PRE_CHECKOUT,
                )
    return row


async def cancel_pending_booking(booking_id: int, user_id: int) -> Record | None:
    pool = _get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                """
                UPDATE bookings
                SET status = $3,
                    payment_status = $4,
                    updated_at = NOW()
                WHERE id = $1
                  AND user_id = $2
                  AND status = $5
                  AND payment_status = $6
                RETURNING *;
                """,
                booking_id,
                user_id,
                STATUS_CANCELLED,
                PAYMENT_CANCELLED,
                STATUS_PENDING_PAYMENT,
                PAYMENT_PENDING,
            )
            if row is not None:
                await conn.execute(
                    """
                    UPDATE payments
                    SET status = $2, updated_at = NOW()
                    WHERE booking_id = $1
                      AND status = $3;
                    """,
                    booking_id,
                    PAYMENT_CANCELLED,
                    PAYMENT_PENDING,
                )
    return row


async def get_or_create_payment(booking_id: int) -> Record | None:
    pool = _get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            booking = await conn.fetchrow(
                """
                SELECT *
                FROM bookings
                WHERE id = $1
                FOR UPDATE;
                """,
                booking_id,
            )
            if (
                booking is None
                or booking["status"] != STATUS_PENDING_PAYMENT
                or booking["payment_status"] != PAYMENT_PENDING
                or booking["payment_deadline_at"] is None
                or booking["payment_deadline_at"] <= datetime.now().astimezone()
            ):
                return None

            payment = await conn.fetchrow(
                """
                SELECT *
                FROM payments
                WHERE booking_id = $1
                  AND status IN ($2, $3)
                ORDER BY id DESC
                LIMIT 1
                FOR UPDATE;
                """,
                booking_id,
                PAYMENT_PENDING,
                PAYMENT_PRE_CHECKOUT,
            )
            if payment is not None:
                return payment

            payload = f"booking:{booking_id}:attempt:{token_urlsafe(12)}"
            return await conn.fetchrow(
                """
                INSERT INTO payments (
                    booking_id,
                    user_id,
                    amount,
                    currency,
                    status,
                    invoice_payload
                )
                VALUES ($1, $2, $3, $4, $5, $6)
                RETURNING *;
                """,
                booking_id,
                booking["user_id"],
                booking["price_amount"],
                booking["currency"],
                PAYMENT_PENDING,
                payload,
            )


async def authorize_pre_checkout(
    payload: str,
    user_id: int,
    amount: int,
    currency: str,
) -> tuple[bool, str | None]:
    pool = _get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                """
                SELECT
                    payments.id AS payment_id,
                    payments.user_id,
                    payments.amount,
                    payments.currency,
                    payments.status AS payment_status,
                    bookings.id AS booking_id,
                    bookings.status AS booking_status,
                    bookings.payment_status AS booking_payment_status,
                    bookings.payment_deadline_at
                FROM payments
                JOIN bookings ON bookings.id = payments.booking_id
                WHERE payments.invoice_payload = $1
                FOR UPDATE OF payments, bookings;
                """,
                payload,
            )
            if row is None:
                return False, "Счет не найден. Запросите новый счет."
            if row["user_id"] != user_id:
                return False, "Этот счет создан для другого пользователя."
            if row["amount"] != amount or row["currency"] != currency:
                return False, "Сумма или валюта счета изменилась."
            if row["payment_status"] not in (
                PAYMENT_PENDING,
                PAYMENT_PRE_CHECKOUT,
            ):
                return False, "Этот счет уже обработан."
            if (
                row["booking_status"] != STATUS_PENDING_PAYMENT
                or row["booking_payment_status"] not in (
                    PAYMENT_PENDING,
                    PAYMENT_PRE_CHECKOUT,
                )
            ):
                return False, "Бронь уже недоступна для оплаты."
            if (
                row["payment_deadline_at"] is None
                or row["payment_deadline_at"] <= datetime.now().astimezone()
            ):
                return False, "Срок оплаты истек. Выберите время заново."

            await conn.execute(
                """
                UPDATE payments
                SET status = $2, updated_at = NOW()
                WHERE id = $1;
                """,
                row["payment_id"],
                PAYMENT_PRE_CHECKOUT,
            )
            await conn.execute(
                """
                UPDATE bookings
                SET payment_status = $2,
                    payment_deadline_at = GREATEST(
                        payment_deadline_at,
                        NOW() + INTERVAL '5 minutes'
                    ),
                    updated_at = NOW()
                WHERE id = $1;
                """,
                row["booking_id"],
                PAYMENT_PRE_CHECKOUT,
            )
    return True, None


async def complete_payment(
    payload: str,
    user_id: int,
    amount: int,
    currency: str,
    telegram_charge_id: str,
    provider_charge_id: str,
) -> tuple[Record | None, bool, bool]:
    pool = _get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            payment = await conn.fetchrow(
                """
                SELECT *
                FROM payments
                WHERE invoice_payload = $1
                FOR UPDATE;
                """,
                payload,
            )
            if payment is None:
                return None, False, False
            if (
                payment["status"] == PAYMENT_PAID
                and payment["telegram_payment_charge_id"] == telegram_charge_id
            ):
                booking = await conn.fetchrow(
                    "SELECT * FROM bookings WHERE id = $1;",
                    payment["booking_id"],
                )
                return booking, False, True
            if (
                payment["status"] not in (
                    PAYMENT_PENDING,
                    PAYMENT_PRE_CHECKOUT,
                    PAYMENT_EXPIRED,
                )
                or payment["user_id"] != user_id
                or payment["amount"] != amount
                or payment["currency"] != currency
            ):
                return None, False, False

            booking = await conn.fetchrow(
                """
                SELECT *
                FROM bookings
                WHERE id = $1
                FOR UPDATE;
                """,
                payment["booking_id"],
            )
            if booking is None:
                return None, False, False

            slot_conflict = await conn.fetchval(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM bookings
                    WHERE id <> $1
                      AND status = ANY($2::text[])
                      AND tsrange(start_at, end_at, '[)')
                          && tsrange($3, $4, '[)')
                );
                """,
                booking["id"],
                list(ACTIVE_BOOKING_STATUSES),
                booking["start_at"],
                booking["end_at"],
            )
            next_status = STATUS_PAYMENT_FAILED if slot_conflict else STATUS_NEW

            await conn.execute(
                """
                UPDATE payments
                SET status = $2,
                    telegram_payment_charge_id = $3,
                    provider_payment_charge_id = $4,
                    paid_at = NOW(),
                    error = NULL,
                    updated_at = NOW()
                WHERE id = $1;
                """,
                payment["id"],
                PAYMENT_PAID,
                telegram_charge_id,
                provider_charge_id,
            )
            booking = await conn.fetchrow(
                """
                UPDATE bookings
                SET status = $2,
                    payment_status = $3,
                    paid_at = NOW(),
                    updated_at = NOW()
                WHERE id = $1
                RETURNING *;
                """,
                booking["id"],
                next_status,
                PAYMENT_PAID,
            )
    return booking, True, True


async def expire_unpaid_bookings() -> list[Record]:
    pool = _get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            rows = await conn.fetch(
                """
                UPDATE bookings
                SET status = $1,
                    payment_status = $2,
                    updated_at = NOW()
                WHERE status = $3
                  AND payment_status = ANY($4::text[])
                  AND payment_deadline_at < NOW()
                RETURNING *;
                """,
                STATUS_EXPIRED,
                PAYMENT_EXPIRED,
                STATUS_PENDING_PAYMENT,
                [PAYMENT_PENDING, PAYMENT_PRE_CHECKOUT],
            )
            if rows:
                await conn.execute(
                    """
                    UPDATE payments
                    SET status = $1, updated_at = NOW()
                    WHERE booking_id = ANY($2::bigint[])
                      AND status = ANY($3::text[]);
                    """,
                    PAYMENT_EXPIRED,
                    [row["id"] for row in rows],
                    [PAYMENT_PENDING, PAYMENT_PRE_CHECKOUT],
                )
    return list(rows)


async def get_due_reminders(
    now_local: datetime,
    kind: str,
    limit: int = 50,
) -> list[Record]:
    if kind == "24h":
        condition = (
            "start_at <= $1::timestamp + INTERVAL '24 hours' "
            "AND start_at > $1::timestamp + INTERVAL '3 hours' "
            "AND reminder_24h_sent_at IS NULL"
        )
    elif kind == "3h":
        condition = (
            "start_at <= $1::timestamp + INTERVAL '3 hours' "
            "AND start_at > $1::timestamp "
            "AND reminder_3h_sent_at IS NULL"
        )
    else:
        raise ValueError(f"Unknown reminder kind: {kind}")

    pool = _get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""
            SELECT *
            FROM bookings
            WHERE status = $2
              AND payment_status IN ($3, $4)
              AND {condition}
            ORDER BY start_at ASC
            LIMIT $5;
            """,
            now_local,
            STATUS_CONFIRMED,
            PAYMENT_PAID,
            PAYMENT_NOT_REQUIRED,
            limit,
        )
    return list(rows)


async def mark_reminder_sent(booking_id: int, kind: str) -> None:
    column = {
        "24h": "reminder_24h_sent_at",
        "3h": "reminder_3h_sent_at",
    }.get(kind)
    if column is None:
        raise ValueError(f"Unknown reminder kind: {kind}")

    pool = _get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            f"""
            UPDATE bookings
            SET {column} = NOW(),
                last_reminder_error = NULL,
                updated_at = NOW()
            WHERE id = $1
              AND {column} IS NULL;
            """,
            booking_id,
        )


async def mark_reminder_error(booking_id: int, error: str) -> None:
    pool = _get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            UPDATE bookings
            SET last_reminder_error = $2, updated_at = NOW()
            WHERE id = $1;
            """,
            booking_id,
            error[:1000],
        )
