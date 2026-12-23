"""Недельная доступность и расчёт свободных слотов по Москве."""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

MOSCOW = ZoneInfo("Europe/Moscow")
BOOKING_DAYS = 30
LESSON_MINUTES = 50
SLOT_STEP = 30
LEGACY_START = "2026-12-10T19:00"
OUTDOOR_HOURS = (7 * 60, 19 * 60)
DEMO_COACH_HOURS = (8 * 60, 20 * 60)


def initialize(db, demo_emails):
    db.execute("""CREATE TABLE IF NOT EXISTS weekly_availability (
        account_id INTEGER NOT NULL REFERENCES accounts(id),
        weekday INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 6),
        opens INTEGER,
        closes INTEGER,
        CHECK ((opens IS NULL AND closes IS NULL)
               OR (opens IS NOT NULL AND closes IS NOT NULL AND 0 <= opens AND opens < closes AND closes <= 1439)),
        PRIMARY KEY (account_id, weekday)
    )""")
    db.executemany("""INSERT OR IGNORE INTO weekly_availability
        SELECT id, ?, ?, ? FROM accounts WHERE email=? AND role='coach'""",
        [(day, *DEMO_COACH_HOURS, email) for email in demo_emails for day in range(7)])


def weekly_hours(db, account_id):
    return {row[0]: (row[1], row[2]) for row in db.execute(
        "SELECT weekday, opens, closes FROM weekly_availability WHERE account_id=? AND opens IS NOT NULL",
        (account_id,),
    )}


def save_hours(db, account_id, hours):
    db.executemany("""INSERT INTO weekly_availability (account_id,weekday,opens,closes)
        VALUES (?,?,?,?) ON CONFLICT(account_id,weekday) DO UPDATE SET
        opens=excluded.opens, closes=excluded.closes""",
        [(account_id, day, *hours.get(day, (None, None))) for day in range(7)])


def now():
    return datetime.now(MOSCOW)


def booking_day(value, current):
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return None
    if current.date() <= day <= current.date() + timedelta(days=BOOKING_DAYS):
        return day
    return None


def parse_minute(value):
    try:
        clock = time.fromisoformat(value)
    except ValueError:
        return None
    if clock.strftime("%H:%M") == value:
        return clock.hour * 60 + clock.minute
    return None


def format_minute(minute):
    return f"{minute // 60:02d}:{minute % 60:02d}"


def offered_slots(db, day, venue_key, coach_id, venue_id, current):
    coach_hours = weekly_hours(db, coach_id).get(day.weekday())
    venue_hours = (OUTDOOR_HOURS if venue_key == "outdoors"
                   else weekly_hours(db, venue_id).get(day.weekday()))
    if not coach_hours or not venue_hours:
        return []
    opens = max(coach_hours[0], venue_hours[0])
    closes = min(coach_hours[1], venue_hours[1])
    first = ((opens + SLOT_STEP - 1) // SLOT_STEP) * SLOT_STEP
    slots = []
    for minute in range(first, closes - LESSON_MINUTES + 1, SLOT_STEP):
        start = datetime.combine(day, time(minute // 60, minute % 60), MOSCOW)
        if start > current:
            slots.append((start.strftime("%Y-%m-%dT%H:%M"), minute))
    return slots


def display_time(starts_at):
    return datetime.fromisoformat(starts_at).strftime("%d.%m.%Y · %H:%M")
