# Appointment Booking and Reporting

A beginner-friendly Flask and SQLite app for booking 30-minute appointments, managing bookings, and reporting daily totals. It runs locally and stores bookings in `instance/appointments.sqlite3`.

## Run locally

Open PowerShell in this project folder and run:

```powershell
python -m pip install -r requirements.txt
python app.py
```

Open [the appointment schedule](http://127.0.0.1:5000). Choose today or a later date to book an available time. The schedule uses India Standard Time. Press Ctrl+C in the terminal to stop the server.

To add fictional bookings for tomorrow, run `python -m flask --app app seed-demo` from a second terminal in the same folder. Open the URL printed by the command.

## Deploy on Vercel

Import this repository using Vercel's Flask framework preset. Connect a Turso database to the project through the Vercel Marketplace and enable it for the Production environment. The app reads the `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN` environment variables, creates the booking table and unique index on first use, and stores hosted bookings in Turso. Local runs use SQLite when those variables are absent.

## How it works

- **Flask** receives the form input, checks the date, time and name, then renders the schedule and booking details.
- **SQLite** stores appointments and enforces one active booking per date and time. A cancellation keeps the booking record for reporting and frees the slot.
- **Daily reporting** counts booked and cancelled entries for the selected date. The available count uses the fixed schedule, excluding occupied and elapsed slots.

## Automated booking tests

From this project folder, run the tests with Python's built-in `unittest` runner.

```powershell
python -m unittest discover -s tests -v
```

Flask's test client submits the booking forms directly to the app. Each test starts with a new temporary SQLite database, which is removed at the end of the test.

| Test | What it checks |
| --- | --- |
| Save a booking | Book 09:00, start a fresh app instance, and check that the booking still appears. |
| Reject a double booking | Submit two requests for 09:00. The second gets a conflict message and the first stays booked. |
| Free a cancelled slot | Cancel the first booking, check its status, and verify that another person can book 09:00. |

## Manual checks to try

Use a future date and fictional names so that every slot starts in the future.

| Check | Steps | Expected result |
| --- | --- | --- |
| Create a booking | Choose an open time, enter a name, and submit. Refresh the date view. | The booking is still saved. Booked increases by one and available slots decreases by one. |
| Try a duplicate | Open the same future date in two tabs before booking. Select the same time in both tabs and submit one after the other. | The first booking succeeds. The second tab shows that the time is already booked. |
| Reschedule | Open a booking, change its time to another available slot, and save. | The booking moves to the new time. The original time is available again. |
| Cancel | Open an upcoming booking and select **Cancel appointment**. | The row shows **Cancelled** and the time becomes available again. |
| Check required input | Try to book a time with the attendee field empty. | The form prompts for a name and the daily totals stay the same. |

The duplicate check is a good interview walkthrough. Explain how the app validates the form and how the database constraint protects the slot if two requests arrive together.
