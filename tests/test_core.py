import os
import unittest
from datetime import datetime, timedelta, timezone

os.environ.setdefault("TOKEN", "1234567890:AAExampleTokenHere")
os.environ.setdefault("DATABASE_DSN", "")

from app.booking_statuses import payment_status_label, status_label
from app.reminders import is_reminder_due
from app.routers.booking import _is_slot_busy, _validate_name, _validate_phone
from app.services import format_money
from app.time_utils import payment_deadline_from


class ValidationTests(unittest.TestCase):
    def test_validate_name(self) -> None:
        self.assertEqual(_validate_name("  Анна   Мария  "), "Анна Мария")
        self.assertIsNone(_validate_name("A"))
        self.assertIsNone(_validate_name("Анна123"))

    def test_validate_phone(self) -> None:
        self.assertEqual(_validate_phone("8 (999) 123-45-67"), "+79991234567")
        self.assertEqual(_validate_phone("9991234567"), "+79991234567")
        self.assertIsNone(_validate_phone("phone"))


class BookingLogicTests(unittest.TestCase):
    def test_slot_overlap(self) -> None:
        busy = [
            (
                datetime(2026, 6, 12, 10, 0),
                datetime(2026, 6, 12, 11, 0),
            )
        ]
        self.assertTrue(
            _is_slot_busy(
                datetime(2026, 6, 12, 10, 30),
                datetime(2026, 6, 12, 11, 30),
                busy,
            )
        )
        self.assertFalse(
            _is_slot_busy(
                datetime(2026, 6, 12, 11, 0),
                datetime(2026, 6, 12, 12, 0),
                busy,
            )
        )

    def test_payment_deadline(self) -> None:
        now = datetime(2026, 6, 11, 10, 0, tzinfo=timezone.utc)
        deadline = payment_deadline_from(now)
        self.assertEqual(deadline - now, timedelta(minutes=15))

    def test_money_and_status_labels(self) -> None:
        self.assertEqual(format_money(250_000, "RUB"), "2 500 RUB")
        self.assertEqual(status_label("pending_payment"), "ожидает оплату")
        self.assertEqual(payment_status_label("paid"), "оплачено")


class ReminderTests(unittest.TestCase):
    def test_reminder_windows(self) -> None:
        now = datetime(2026, 6, 11, 10, 0)
        self.assertTrue(
            is_reminder_due(now + timedelta(hours=24), now, "24h")
        )
        self.assertFalse(
            is_reminder_due(now + timedelta(hours=3), now, "24h")
        )
        self.assertTrue(
            is_reminder_due(now + timedelta(hours=3), now, "3h")
        )
        self.assertFalse(
            is_reminder_due(now - timedelta(minutes=1), now, "3h")
        )


if __name__ == "__main__":
    unittest.main()
