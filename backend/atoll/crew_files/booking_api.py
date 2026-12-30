"""The booking API of Tideline. One record for each booking: guest, room and night."""

import stripe
from pymongo import MongoClient

db = MongoClient("mongodb://bookings-db:27017").tideline
REFUND_DAYS = 14


def book(room: str, night: str, guest: str) -> bool:
    """Books a room for one night. False if somebody has it."""
    if db.bookings.find_one({"room": room, "night": night}):
        return False
    db.bookings.insert_one({"room": room, "night": night, "guest": guest})
    return True


def bookings(guest: str) -> list[dict]:
    """All bookings of a guest, the earliest night first."""
    return list(db.bookings.find({"guest": guest}).sort("night"))


def cancel(booking_id: str, payment: str) -> int:
    """Frees the room and sends the money back. Returns how many days that can take."""
    db.bookings.delete_one({"_id": booking_id})
    stripe.Refund.create(payment_intent=payment)
    return REFUND_DAYS
