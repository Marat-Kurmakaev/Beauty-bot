import os
import unittest
from datetime import timedelta

import asyncpg

from app import db
from app.booking_statuses import (
    PAYMENT_EXPIRED,
    PAYMENT_PAID,
    STATUS_CONFIRMED,
    STATUS_EXPIRED,
    STATUS_NEW,
)
from app.time_utils import business_now_naive, utc_now

TEST_DATABASE_DSN = os.environ.get("TEST_DATABASE_DSN", "")


@unittest.skipUnless(
    TEST_DATABASE_DSN,
    "TEST_DATABASE_DSN is required for database integration tests",
)
class DatabaseFlowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        conn = await asyncpg.connect(TEST_DATABASE_DSN)
        try:
            await conn.execute("CREATE EXTENSION IF NOT EXISTS btree_gist;")
            await conn.execute(
                """
                CREATE TABLE bookings (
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
                ALTER TABLE bookings
                ADD CONSTRAINT bookings_no_overlap
                EXCLUDE USING gist (
                    tsrange(start_at, end_at, '[)') WITH &&
                )
                WHERE (status IN ('new', 'confirmed'));
                INSERT INTO bookings (
                    user_id,
                    full_name,
                    phone,
                    service,
                    service_duration_minutes,
                    booking_date,
                    start_at,
                    end_at
                )
                VALUES (
                    100,
                    'Старая запись',
                    '+79990000000',
                    'Маникюр',
                    60,
                    DATE '2035-01-01',
                    TIMESTAMP '2035-01-01 10:00',
                    TIMESTAMP '2035-01-01 11:00'
                );
                """
            )
        finally:
            await conn.close()

        await db.connect(TEST_DATABASE_DSN)
        await db.init_schema()
        await db.init_schema()

    async def asyncTearDown(self) -> None:
        await db.close()

    async def test_payment_expiration_and_reminders(self) -> None:
        legacy_booking = await db.get_booking(1)
        self.assertEqual(legacy_booking["full_name"], "Старая запись")
        self.assertEqual(legacy_booking["payment_status"], "not_required")

        start_at = business_now_naive() + timedelta(hours=23)
        end_at = start_at + timedelta(hours=1)
        deadline = utc_now() + timedelta(minutes=15)

        booking = await db.create_pending_booking(
            user_id=101,
            username="client",
            full_name="Анна",
            phone="+79991234567",
            service="Маникюр",
            service_duration_minutes=60,
            booking_date=start_at.date(),
            start_at=start_at,
            end_at=end_at,
            comment=None,
            price_amount=250_000,
            currency="RUB",
            payment_deadline_at=deadline,
        )
        self.assertIsNotNone(booking)

        conflict = await db.create_pending_booking(
            user_id=102,
            username=None,
            full_name="Мария",
            phone="+79991234568",
            service="Маникюр",
            service_duration_minutes=60,
            booking_date=start_at.date(),
            start_at=start_at,
            end_at=end_at,
            comment=None,
            price_amount=250_000,
            currency="RUB",
            payment_deadline_at=deadline,
        )
        self.assertIsNone(conflict)

        payment = await db.get_or_create_payment(int(booking["id"]))
        self.assertIsNotNone(payment)
        same_payment = await db.get_or_create_payment(int(booking["id"]))
        self.assertEqual(payment["id"], same_payment["id"])

        authorized, _ = await db.authorize_pre_checkout(
            str(payment["invoice_payload"]),
            101,
            250_001,
            "RUB",
        )
        self.assertFalse(authorized)
        authorized, error = await db.authorize_pre_checkout(
            str(payment["invoice_payload"]),
            101,
            250_000,
            "RUB",
        )
        self.assertTrue(authorized)
        self.assertIsNone(error)
        self.assertIsNone(
            await db.cancel_pending_booking(int(booking["id"]), 101)
        )

        paid_booking, changed, accepted = await db.complete_payment(
            str(payment["invoice_payload"]),
            101,
            250_000,
            "RUB",
            "telegram-charge-1",
            "provider-charge-1",
        )
        self.assertTrue(accepted)
        self.assertTrue(changed)
        self.assertEqual(paid_booking["status"], STATUS_NEW)
        self.assertEqual(paid_booking["payment_status"], PAYMENT_PAID)

        duplicate_booking, changed, accepted = await db.complete_payment(
            str(payment["invoice_payload"]),
            101,
            250_000,
            "RUB",
            "telegram-charge-1",
            "provider-charge-1",
        )
        self.assertTrue(accepted)
        self.assertFalse(changed)
        self.assertEqual(duplicate_booking["id"], booking["id"])

        confirmed = await db.update_booking_status(
            int(booking["id"]),
            STATUS_CONFIRMED,
            (STATUS_NEW,),
            require_paid=True,
        )
        self.assertIsNotNone(confirmed)

        reminders = await db.get_due_reminders(
            business_now_naive(),
            "24h",
        )
        self.assertEqual([row["id"] for row in reminders], [booking["id"]])
        await db.mark_reminder_sent(int(booking["id"]), "24h")
        self.assertEqual(
            await db.get_due_reminders(business_now_naive(), "24h"),
            [],
        )

        expired_start = end_at + timedelta(hours=1)
        expired_booking = await db.create_pending_booking(
            user_id=103,
            username=None,
            full_name="Ольга",
            phone="+79991234569",
            service="Маникюр",
            service_duration_minutes=60,
            booking_date=expired_start.date(),
            start_at=expired_start,
            end_at=expired_start + timedelta(hours=1),
            comment=None,
            price_amount=250_000,
            currency="RUB",
            payment_deadline_at=utc_now() + timedelta(minutes=15),
        )
        expired_payment = await db.get_or_create_payment(
            int(expired_booking["id"])
        )
        self.assertIsNotNone(expired_payment)

        conn = await asyncpg.connect(TEST_DATABASE_DSN)
        try:
            await conn.execute(
                """
                UPDATE bookings
                SET payment_deadline_at = NOW() - INTERVAL '1 minute'
                WHERE id = $1;
                """,
                expired_booking["id"],
            )
        finally:
            await conn.close()

        expired_rows = await db.expire_unpaid_bookings()
        self.assertEqual(
            [row["id"] for row in expired_rows],
            [expired_booking["id"]],
        )
        stored_expired = await db.get_booking(int(expired_booking["id"]))
        self.assertEqual(stored_expired["status"], STATUS_EXPIRED)
        self.assertEqual(stored_expired["payment_status"], PAYMENT_EXPIRED)

        late_booking, changed, accepted = await db.complete_payment(
            str(expired_payment["invoice_payload"]),
            103,
            250_000,
            "RUB",
            "telegram-charge-late",
            "provider-charge-late",
        )
        self.assertTrue(accepted)
        self.assertTrue(changed)
        self.assertEqual(late_booking["status"], STATUS_NEW)
        self.assertEqual(late_booking["payment_status"], PAYMENT_PAID)
