"""Заявки и переписка участников."""
from datetime import timedelta

import слоты_записи as booking_slots
import тренерабаза as coach_catalog

MEMBER = "(b.athlete_id = ? OR b.coach_id = ? OR b.venue_id = ?)"
DETAILS = """SELECT b.*, athlete.name AS athlete, coach.name AS coach, venue.name AS venue_account
    FROM booking_records b
    JOIN accounts athlete ON athlete.id = b.athlete_id
    JOIN accounts coach ON coach.id = b.coach_id
    LEFT JOIN accounts venue ON venue.id = b.venue_id"""


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS booking_records (
        id INTEGER PRIMARY KEY,
        athlete_id INTEGER NOT NULL REFERENCES accounts(id),
        coach_id INTEGER NOT NULL REFERENCES accounts(id),
        venue_id INTEGER REFERENCES accounts(id),
        venue_key TEXT NOT NULL CHECK (venue_key IN ('studio','outdoors')),
        stage TEXT NOT NULL CHECK (stage IN ('coach','venue','confirmed')),
        coach_rate INTEGER NOT NULL DEFAULT 1500,
        starts_at TEXT NOT NULL
    )""")
    columns = {row[1] for row in db.execute("PRAGMA table_info(booking_records)")}
    if "coach_rate" not in columns:
        db.execute("ALTER TABLE booking_records ADD COLUMN coach_rate INTEGER NOT NULL DEFAULT 1500")
    if "starts_at" not in columns:
        db.execute(f"ALTER TABLE booking_records ADD COLUMN starts_at TEXT NOT NULL DEFAULT '{booking_slots.LEGACY_START}'")
    db.execute("DROP INDEX IF EXISTS unique_booking_record")
    db.execute("CREATE INDEX IF NOT EXISTS booking_start ON booking_records (starts_at)")
    db.execute("""CREATE TABLE IF NOT EXISTS booking_messages (
        id INTEGER PRIMARY KEY,
        booking_id INTEGER NOT NULL REFERENCES booking_records(id),
        author_id INTEGER REFERENCES accounts(id),
        body TEXT NOT NULL
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS booking_message_order ON booking_messages (booking_id, id)")
    db.execute("""CREATE TABLE IF NOT EXISTS booking_reads (
        booking_id INTEGER NOT NULL REFERENCES booking_records(id),
        reader_id INTEGER NOT NULL REFERENCES accounts(id),
        last_id INTEGER NOT NULL,
        PRIMARY KEY (booking_id, reader_id)
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS administrators (
        account_id INTEGER PRIMARY KEY REFERENCES accounts(id)
    )""")


def participants(db, account_id):
    return db.execute(DETAILS + f" WHERE {MEMBER} ORDER BY b.id DESC", (account_id,) * 3).fetchall()


def booking_for(db, booking_id, account_id):
    return db.execute(DETAILS + f" WHERE b.id = ? AND {MEMBER}", (booking_id, account_id, account_id, account_id)).fetchone()


def options(db, role):
    return db.execute("SELECT id, name, email FROM accounts WHERE role = ? AND blocked=0 ORDER BY name, id", (role,)).fetchall()


def free_slots(db, athlete, coach, venue_key, venue_id, day, current):
    rows = db.execute("""SELECT starts_at FROM booking_records
        WHERE starts_at >= ? AND starts_at < ?
        AND (athlete_id=? OR coach_id=? OR venue_key=?)""",
                      (day.isoformat(), (day + timedelta(days=1)).isoformat(), athlete, coach, venue_key))
    busy = [booking_slots.parse_minute(row[0][-5:]) for row in rows]
    return [
        start for start, minute in booking_slots.offered_slots(db, day, venue_key, coach, venue_id, current)
        if all(abs(minute - other) >= booking_slots.LESSON_MINUTES for other in busy if other is not None)
    ]


def create(db, athlete, coach, venue_key, venue_id, starts_at, notice):
    # All writers take the lock before checking availability.
    db.execute("BEGIN IMMEDIATE")
    current = booking_slots.now()
    day = booking_slots.booking_day(starts_at[:10], current)
    if not day:
        return None
    coach_account = db.execute("SELECT email FROM accounts WHERE id=? AND role='coach' AND blocked=0", (coach,)).fetchone()
    if not coach_account:
        return None
    if venue_key == "studio" and not db.execute(
        "SELECT 1 FROM accounts WHERE id=? AND role='venue' AND blocked=0", (venue_id,)
    ).fetchone():
        return None
    existing = db.execute("""SELECT id FROM booking_records
        WHERE athlete_id=? AND coach_id=? AND venue_key=? AND venue_id IS ? AND starts_at=?""",
                          (athlete, coach, venue_key, venue_id, starts_at)).fetchone()
    if existing:
        return existing[0]
    if starts_at not in free_slots(db, athlete, coach, venue_key, venue_id, day, current):
        return None
    cursor = db.execute("""INSERT INTO booking_records
        (athlete_id, coach_id, venue_id, venue_key, stage, coach_rate, starts_at)
        VALUES (?, ?, ?, ?, 'coach', ?, ?)""",
                        (athlete, coach, venue_id, venue_key, coach_catalog.rate_for(coach_account[0]), starts_at))
    db.execute("INSERT INTO booking_messages (booking_id, body) VALUES (?, ?)", (cursor.lastrowid, notice))
    return cursor.lastrowid


def approve(db, booking, account_id, role):
    stage = booking["stage"]
    if role == "coach" and booking["coach_id"] == account_id and stage == "coach":
        next_stage = "venue" if booking["venue_id"] else "confirmed"
    elif role == "venue" and booking["venue_id"] == account_id and stage == "venue":
        next_stage = "confirmed"
    else:
        return
    db.execute("UPDATE booking_records SET stage=? WHERE id=? AND stage=?", (next_stage, booking["id"], stage))


def unread(db, account_id):
    return db.execute("""SELECT m.booking_id, COUNT(*) AS count
        FROM booking_messages m JOIN booking_records b ON b.id = m.booking_id
        LEFT JOIN booking_reads r ON r.booking_id = m.booking_id AND r.reader_id = ?
        WHERE (b.athlete_id = ? OR b.coach_id = ?) AND m.author_id IS NOT ?
        AND m.id > COALESCE(r.last_id, 0) GROUP BY m.booking_id""",
                      (account_id,) * 4).fetchall()


def read_chat(db, booking_id, account_id):
    rows = db.execute("""SELECT m.id, m.author_id, a.name, m.body FROM booking_messages m
        LEFT JOIN accounts a ON a.id=m.author_id WHERE m.booking_id=? ORDER BY m.id""", (booking_id,)).fetchall()
    if rows:
        db.execute("""INSERT INTO booking_reads VALUES (?,?,?)
            ON CONFLICT(booking_id, reader_id) DO UPDATE SET last_id=MAX(last_id, excluded.last_id)""",
                   (booking_id, account_id, rows[-1]["id"]))
    return rows
