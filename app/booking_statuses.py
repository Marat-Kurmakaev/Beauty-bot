STATUS_PENDING_PAYMENT = "pending_payment"
STATUS_NEW = "new"
STATUS_PAID = "paid"
STATUS_CONFIRMED = "confirmed"
STATUS_REJECTED = "rejected"
STATUS_CANCELLED = "cancelled"
STATUS_RESCHEDULE = "reschedule"
STATUS_EXPIRED = "expired"
STATUS_PAYMENT_FAILED = "payment_failed"
STATUS_REFUNDED = "refunded"

PAYMENT_NOT_REQUIRED = "not_required"
PAYMENT_PENDING = "pending"
PAYMENT_PRE_CHECKOUT = "pre_checkout"
PAYMENT_PAID = "paid"
PAYMENT_EXPIRED = "expired"
PAYMENT_FAILED = "failed"
PAYMENT_CANCELLED = "cancelled"
PAYMENT_REFUNDED = "refunded"

ACTIVE_BOOKING_STATUSES = (
    STATUS_PENDING_PAYMENT,
    STATUS_NEW,
    STATUS_PAID,
    STATUS_CONFIRMED,
)

TODAY_VISIBLE_STATUSES = (
    STATUS_PENDING_PAYMENT,
    STATUS_NEW,
    STATUS_PAID,
    STATUS_CONFIRMED,
    STATUS_RESCHEDULE,
)

ADMIN_TRANSITIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    "confirm": (STATUS_CONFIRMED, (STATUS_NEW, STATUS_PAID)),
    "reject": (STATUS_REJECTED, (STATUS_NEW, STATUS_PAID)),
    "cancel": (
        STATUS_CANCELLED,
        (
            STATUS_PENDING_PAYMENT,
            STATUS_NEW,
            STATUS_PAID,
            STATUS_CONFIRMED,
            STATUS_RESCHEDULE,
            STATUS_PAYMENT_FAILED,
        ),
    ),
    "reschedule": (
        STATUS_RESCHEDULE,
        (STATUS_NEW, STATUS_PAID, STATUS_CONFIRMED),
    ),
}

STATUS_LABELS = {
    STATUS_PENDING_PAYMENT: "ожидает оплату",
    STATUS_NEW: "новая",
    STATUS_PAID: "оплачена",
    STATUS_CONFIRMED: "подтверждена",
    STATUS_REJECTED: "отклонена",
    STATUS_CANCELLED: "отменена",
    STATUS_RESCHEDULE: "нужно перенести",
    STATUS_EXPIRED: "срок оплаты истек",
    STATUS_PAYMENT_FAILED: "оплата требует проверки",
    STATUS_REFUNDED: "возвращена",
}

PAYMENT_STATUS_LABELS = {
    PAYMENT_NOT_REQUIRED: "не требуется",
    PAYMENT_PENDING: "ожидается",
    PAYMENT_PRE_CHECKOUT: "обрабатывается",
    PAYMENT_PAID: "оплачено",
    PAYMENT_EXPIRED: "срок истек",
    PAYMENT_FAILED: "ошибка",
    PAYMENT_CANCELLED: "отменено",
    PAYMENT_REFUNDED: "возвращено",
}


def status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status)


def payment_status_label(status: str) -> str:
    return PAYMENT_STATUS_LABELS.get(status, status)
