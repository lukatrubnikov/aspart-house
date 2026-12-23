"""Учётные записи и серверные сессии."""
import hashlib
import hmac
import re
import secrets
import sqlite3
import time
from contextlib import closing
from http.cookies import CookieError, SimpleCookie

ROLES = {"athlete": "Спортсмен", "coach": "Тренер", "venue": "Площадка"}
COOKIE = "aspart_session"
PREVIEW_COOKIE = "aspart_preview_session"
LIFETIME = 7 * 24 * 60 * 60
ITERATIONS = 600_000
EMAIL = re.compile(r"[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+")


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS accounts (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
        role TEXT NOT NULL CHECK (role IN ('athlete','coach','venue')),
        salt BLOB NOT NULL, password_hash BLOB NOT NULL,
        blocked INTEGER NOT NULL DEFAULT 0 CHECK (blocked IN (0, 1))
    )""")
    if "blocked" not in {row[1] for row in db.execute("PRAGMA table_info(accounts)")}:
        db.execute("ALTER TABLE accounts ADD COLUMN blocked INTEGER NOT NULL DEFAULT 0 CHECK (blocked IN (0, 1))")
    db.execute("""CREATE TABLE IF NOT EXISTS sessions (
        token_hash TEXT PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES accounts(id),
        expires INTEGER NOT NULL
    )""")

    db.execute("""CREATE TABLE IF NOT EXISTS profile_photos (
        account_id INTEGER PRIMARY KEY REFERENCES accounts(id),
        mime TEXT NOT NULL, image BLOB NOT NULL
    )""")


def update_profile(db, account_id, name, photo):
    db.execute("UPDATE accounts SET name=? WHERE id=?", (name, account_id))
    if photo:
        mime, image = photo
        db.execute("""INSERT INTO profile_photos (account_id,mime,image) VALUES (?,?,?)
            ON CONFLICT(account_id) DO UPDATE SET mime=excluded.mime,image=excluded.image""",
                   (account_id, mime, image))


def profile_photo(db, account_id):
    return db.execute("SELECT mime,image FROM profile_photos WHERE account_id=?", (account_id,)).fetchone()


def password_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)


def register(database, name, email, password, role):
    salt = secrets.token_bytes(16)
    digest = password_hash(password, salt)
    with closing(sqlite3.connect(database)) as db, db:
        cursor = db.execute(
            "INSERT INTO accounts (name,email,role,salt,password_hash) VALUES (?,?,?,?,?) ON CONFLICT(email) DO NOTHING",
            (name, email, role, salt, digest),
        )
        return cursor.lastrowid if cursor.rowcount else None


def authenticate(database, email, password):
    with closing(sqlite3.connect(database)) as db:
        account = db.execute("SELECT id,salt,password_hash,blocked FROM accounts WHERE email=?", (email,)).fetchone()
    salt = account[1] if account else bytes(16)
    digest = password_hash(password, salt)
    return account[0] if account and hmac.compare_digest(account[2], digest) and not account[3] else None


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def session_token(env):
    cookie = SimpleCookie()
    try:
        cookie.load(env.get("HTTP_COOKIE", ""))
    except CookieError:
        return ""
    session = cookie.get(COOKIE) or cookie.get(PREVIEW_COOKIE)
    return session.value if session else ""


def session_cookies(token, env):
    max_age = LIFETIME if token else 0
    common = f"Path=/; HttpOnly; Max-Age={max_age}"
    secure = "; Secure" if env["wsgi.url_scheme"] == "https" else ""
    cookies = [f"{COOKIE}={token}; {common}; SameSite=Lax{secure}"]
    host = env.get("HTTP_HOST", "").split(":")[0]
    if host in {"127.0.0.1", "localhost"} and env.get("REMOTE_ADDR") in {"127.0.0.1", "::1"}:
        # Keep the embedded VS Code preview session in its own browser partition.
        cookies.append(f"{PREVIEW_COOKIE}={token}; {common}; SameSite=None; Secure; Partitioned")
    return cookies


def current_account(database, token):
    if not token:
        return None
    with closing(sqlite3.connect(database)) as db:
        db.row_factory = sqlite3.Row
        return db.execute(
            """SELECT accounts.id, accounts.name, accounts.email, accounts.role,
               EXISTS(SELECT 1 FROM profile_photos WHERE account_id=accounts.id) AS has_photo
               FROM sessions
               JOIN accounts ON accounts.id=sessions.account_id
               WHERE token_hash=? AND expires>? AND accounts.blocked=0""",
            (token_hash(token), int(time.time())),
        ).fetchone()


def start_session(database, account_id, previous):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("DELETE FROM sessions WHERE expires<=? OR token_hash=?", (now, token_hash(previous)))
        inserted = db.execute("""INSERT INTO sessions (token_hash, account_id, expires)
            SELECT ?, id, ? FROM accounts WHERE id=? AND blocked=0""",
                              (token_hash(token), now + LIFETIME, account_id))
    return token if inserted.rowcount else None


def set_blocked(database, actor_id, target_id, blocked):
    if actor_id == target_id:
        return False
    with closing(sqlite3.connect(database)) as db, db:
        updated = db.execute("""UPDATE accounts SET blocked=? WHERE id=? AND EXISTS (
            SELECT 1 FROM administrators JOIN accounts ON accounts.id=administrators.account_id
            WHERE administrators.account_id=? AND accounts.blocked=0
        )""", (blocked, target_id, actor_id))
        if blocked and updated.rowcount:
            db.execute("DELETE FROM sessions WHERE account_id=?", (target_id,))
    return bool(updated.rowcount)


def end_session(database, token):
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash(token),))
