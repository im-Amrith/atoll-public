"""The booking API of Tideline. One record for each booking: guest, room and night."""

import psycopg
import stripe
from psycopg.rows import dict_row

# In Postgres. The table has UNIQUE (room, night), so nobody can book the same room for the same night again.
db = psycopg.connect("host=bookings-db dbname=tideline", autocommit=True, row_factory=dict_row)
REFUND_DAYS = 14


def book(room: str, night: str, guest: str) -> bool:
    """Books a room for one night. False if somebody has it."""
    made = db.execute("INSERT INTO bookings (room, night, guest) VALUES (%s, %s, %s) ON CONFLICT (room, night) DO NOTHING", (room, night, guest))
    return made.rowcount == 1


def bookings(guest: str) -> list[dict]:
    """All bookings of a guest, the earliest night first."""
    return db.execute("SELECT * FROM bookings WHERE guest = %s ORDER BY night", (guest,)).fetchall()


def cancel(booking_id: str, payment: str) -> int:
    """Frees the room and sends the money back. Returns how many days that can take."""
    db.execute("DELETE FROM bookings WHERE id = %s", (booking_id,))
    stripe.Refund.create(payment_intent=payment)
    return REFUND_DAYS
