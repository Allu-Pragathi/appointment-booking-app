import sqlite3
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import click
from flask import Flask, abort, g, redirect, render_template, request, url_for


LOCAL_TIMEZONE = timezone(timedelta(hours=5, minutes=30), "IST")
SLOTS = (
    "09:00", "09:30", "10:00", "10:30", "11:00", "11:30",
    "14:00", "14:30", "15:00", "15:30", "16:00", "16:30",
)
MESSAGES = {
    "booked": "Appointment booked.",
    "rescheduled": "Appointment rescheduled.",
    "cancelled": "Appointment cancelled. The slot is available again.",
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY,
    attendee TEXT NOT NULL CHECK (length(attendee) BETWEEN 2 AND 80),
    booking_date TEXT NOT NULL,
    slot TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Booked' CHECK (status IN ('Booked', 'Cancelled'))
);

CREATE UNIQUE INDEX IF NOT EXISTS one_active_booking_per_slot
    ON bookings (booking_date, slot) WHERE status = 'Booked';
"""


def local_now():
    return datetime.now(LOCAL_TIMEZONE)


def appointment_time(day, slot):
    return datetime.combine(day, time.fromisoformat(slot), LOCAL_TIMEZONE)


def parse_day(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        abort(400, "Use a valid date in YYYY-MM-DD format.")


def validate_slot(day, slot):
    if slot not in SLOTS:
        return "Choose a time from the available slots."
    if appointment_time(day, slot) <= local_now():
        return "Choose a time in the future."
    return None


def create_app(database_path=None):
    app = Flask(__name__)
    database_path = Path(database_path or Path(app.instance_path) / "appointments.sqlite3")
    database_path.parent.mkdir(parents=True, exist_ok=True)

    def database():
        if "database" not in g:
            g.database = sqlite3.connect(database_path)
            g.database.row_factory = sqlite3.Row
        return g.database

    @app.teardown_appcontext
    def close_database(_error):
        connection = g.pop("database", None)
        if connection is not None:
            connection.close()

    with app.app_context():
        database().executescript(SCHEMA)

    def get_booking(booking_id):
        booking = database().execute(
            "SELECT * FROM bookings WHERE id = ?", (booking_id,)
        ).fetchone()
        if booking is None:
            abort(404)
        return booking

    def is_upcoming(booking):
        return booking["status"] == "Booked" and appointment_time(
            date.fromisoformat(booking["booking_date"]), booking["slot"]
        ) > local_now()

    def show_schedule(day, selected="", attendee="", error=None, status=200):
        connection = database()
        with connection:
            connection.execute("BEGIN")
            rows = connection.execute(
                "SELECT * FROM bookings WHERE booking_date = ? ORDER BY slot, id",
                (day.isoformat(),),
            ).fetchall()
            totals = connection.execute(
                """SELECT COUNT(CASE WHEN status = 'Booked' THEN 1 END) AS booked,
                          COUNT(CASE WHEN status = 'Cancelled' THEN 1 END) AS cancelled
                     FROM bookings WHERE booking_date = ?""",
                (day.isoformat(),),
            ).fetchone()
        booked_slots = {row["slot"] for row in rows if row["status"] == "Booked"}
        now = local_now()
        availability = {}
        for slot in SLOTS:
            if slot in booked_slots:
                availability[slot] = "Booked"
            elif appointment_time(day, slot) <= now:
                availability[slot] = "Elapsed"
            else:
                availability[slot] = "Available"
        available_slots = [slot for slot in SLOTS if availability[slot] == "Available"]
        return render_template(
            "schedule.html", day=day, rows=rows, totals=totals,
            availability=availability, available_slots=available_slots, attendee=attendee,
            selected=selected, error=error, message=MESSAGES.get(request.args.get("message")),
        ), status

    @app.get("/")
    def schedule():
        day = parse_day(request.args.get("date", local_now().date().isoformat()))
        return show_schedule(day, selected=request.args.get("slot", ""))

    @app.post("/bookings")
    def book_appointment():
        day = parse_day(request.form.get("date"))
        slot = request.form.get("slot", "")
        attendee = request.form.get("attendee", "").strip()
        error = validate_slot(day, slot)
        if not 2 <= len(attendee) <= 80:
            error = "Enter an attendee name between 2 and 80 characters."
        if error:
            return show_schedule(day, slot, attendee, error, 400)

        connection = database()
        try:
            with connection:
                connection.execute(
                    "INSERT INTO bookings (attendee, booking_date, slot) VALUES (?, ?, ?)",
                    (attendee, day.isoformat(), slot),
                )
        except sqlite3.IntegrityError:
            return show_schedule(day, slot, attendee, "That time is already booked. Choose another slot.", 409)
        return redirect(url_for("schedule", date=day.isoformat(), message="booked"), code=303)

    def show_booking(booking, day=None, selected=None, error=None, status=200):
        return render_template(
            "manage.html", booking=booking, slots=SLOTS, today=local_now().date(),
            day=day or booking["booking_date"], selected=selected or booking["slot"],
            editable=is_upcoming(booking), error=error,
        ), status

    @app.get("/bookings/<int:booking_id>")
    def manage_booking(booking_id):
        return show_booking(get_booking(booking_id))

    @app.post("/bookings/<int:booking_id>/reschedule")
    def reschedule_booking(booking_id):
        booking = get_booking(booking_id)
        if not is_upcoming(booking):
            return show_booking(booking, error="Only upcoming appointments can be rescheduled.", status=409)
        day = parse_day(request.form.get("date"))
        slot = request.form.get("slot", "")
        error = validate_slot(day, slot)
        if error:
            return show_booking(booking, day.isoformat(), slot, error, 400)

        connection = database()
        try:
            with connection:
                result = connection.execute(
                    "UPDATE bookings SET booking_date = ?, slot = ? WHERE id = ? AND status = 'Booked'",
                    (day.isoformat(), slot, booking_id),
                )
        except sqlite3.IntegrityError:
            return show_booking(booking, day.isoformat(), slot, "That time is already booked. Choose another slot.", 409)
        if result.rowcount == 0:
            return show_booking(get_booking(booking_id), error="This appointment was already cancelled.", status=409)
        return redirect(url_for("schedule", date=day.isoformat(), message="rescheduled"), code=303)

    @app.post("/bookings/<int:booking_id>/cancel")
    def cancel_booking(booking_id):
        booking = get_booking(booking_id)
        if not is_upcoming(booking):
            return show_booking(booking, error="Only upcoming appointments can be cancelled.", status=409)
        connection = database()
        with connection:
            result = connection.execute(
                "UPDATE bookings SET status = 'Cancelled' WHERE id = ? AND status = 'Booked'",
                (booking_id,),
            )
        if result.rowcount == 0:
            return show_booking(get_booking(booking_id), error="This appointment was already cancelled.", status=409)
        return redirect(url_for("schedule", date=booking["booking_date"], message="cancelled"), code=303)

    @app.cli.command("seed-demo")
    def seed_demo():
        """Add fictional bookings for tomorrow."""
        day = (local_now().date() + timedelta(days=1)).isoformat()
        examples = (
            ("Asha Rao", "09:30", "Booked"),
            ("Neel Shah", "10:30", "Booked"),
            ("Isha Patel", "14:00", "Booked"),
            ("Dev Sen", "15:30", "Cancelled"),
        )
        connection = database()
        with connection:
            connection.executemany(
                """INSERT OR IGNORE INTO bookings (attendee, booking_date, slot, status)
                   SELECT ?, ?, ?, ? WHERE NOT EXISTS (
                       SELECT 1 FROM bookings WHERE attendee = ? AND booking_date = ? AND slot = ?
                   )""",
                [(name, day, slot, status, name, day, slot) for name, slot, status in examples],
            )
        click.echo(f"Demo schedule: http://127.0.0.1:5000/?date={day}")

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000)
