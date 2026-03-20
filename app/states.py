from aiogram.fsm.state import State, StatesGroup


class BookingStates(StatesGroup):
    full_name = State()
    phone = State()
    service = State()
    booking_date = State()
    booking_time = State()
    comment = State()
    confirmation = State()
