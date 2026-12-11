import sqlite3
import unittest
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from app import create_app, local_now


class BookingTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database_path = Path(directory.name) / "bookings.sqlite3"
        app = create_app(self.database_path)
        app.testing = True
        self.client = app.test_client()
        self.day = (local_now().date() + timedelta(days=1)).isoformat()

    def book_nine_am(self, attendee):
        return self.client.post(
            "/bookings",
            data={"attendee": attendee, "date": self.day, "slot": "09:00"},
        )

    def test_valid_booking_is_saved(self):
        response = self.book_nine_am("First Attendee")
        self.assertEqual(response.status_code, 303)

        # A new app instance must be able to read the booking from disk.
        fresh_client = create_app(self.database_path).test_client()
        schedule = fresh_client.get("/", query_string={"date": self.day})
        self.assertEqual(schedule.status_code, 200)
        self.assertIn(b"View booking for First Attendee at 09:00", schedule.data)

    def test_duplicate_booking_is_rejected(self):
        self.assertEqual(self.book_nine_am("First Attendee").status_code, 303)

        duplicate = self.book_nine_am("Second Attendee")
        self.assertEqual(duplicate.status_code, 409)
        self.assertIn(b"That time is already booked", duplicate.data)

        schedule = self.client.get("/", query_string={"date": self.day})
        self.assertIn(b"View booking for First Attendee at 09:00", schedule.data)
        self.assertNotIn(b"View booking for Second Attendee at 09:00", schedule.data)

    def test_cancelling_a_booking_frees_the_slot(self):
        attendee = "First Attendee"
        self.assertEqual(self.book_nine_am(attendee).status_code, 303)
        with closing(sqlite3.connect(self.database_path)) as connection:
            booking = connection.execute(
                "SELECT id FROM bookings WHERE attendee = ?", (attendee,)
            ).fetchone()
        self.assertIsNotNone(booking)
        booking_id = booking[0]

        cancelled = self.client.post(f"/bookings/{booking_id}/cancel")
        self.assertEqual(cancelled.status_code, 303)
        details = self.client.get(f"/bookings/{booking_id}")
        self.assertIn(b"Cancelled", details.data)

        replacement = self.book_nine_am("Second Attendee")
        self.assertEqual(replacement.status_code, 303)
        schedule = self.client.get("/", query_string={"date": self.day})
        self.assertIn(b"View booking for Second Attendee at 09:00", schedule.data)
