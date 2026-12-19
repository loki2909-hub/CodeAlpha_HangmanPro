"""Standalone Flask Hangman Pro web application."""

from __future__ import annotations

import hashlib
import hmac
import importlib.metadata
import math
import os
import platform
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
from typing import Any, Callable, TypeVar
from urllib.parse import urlsplit

import click
from flask import (
    Flask,
    abort,
    current_app,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DATABASE = BASE_DIR / "instance" / "hangman.sqlite3"
DEFAULT_ENV_FILE = BASE_DIR / ".env"
DUMMY_PASSWORD_HASH = generate_password_hash(secrets.token_urlsafe(32))
F = TypeVar("F", bound=Callable[..., Any])

WORD_BANK: dict[str, tuple[tuple[str, str], ...]] = {
    "Animals": (("tiger", "A striped big cat."), ("eagle", "A large bird of prey."), ("rabbit", "A long-eared mammal that hops."), ("otter", "A playful swimmer that cracks shells.")),
    "Food": (("apple", "A crisp fruit often used in pie."), ("bread", "A baked staple made from flour."), ("mango", "A sweet tropical fruit."), ("saffron", "A prized crimson spice.")),
    "Nature": (("ocean", "A vast body of salt water."), ("cloud", "A visible mass of water droplets in the sky."), ("forest", "A large area covered with trees."), ("volcano", "A mountain that can release lava.")),
    "Science": (("planet", "A large object orbiting a star."), ("silver", "A precious metal with the symbol Ag."), ("quantum", "A discrete amount in physics."), ("diamond", "A very hard gemstone made of carbon.")),
    "Places": (("castle", "A fortified residence from the Middle Ages."), ("island", "Land completely surrounded by water."), ("lisbon", "Portugal's coastal capital."), ("reykjavik", "The capital of Iceland.")),
    "Music": (("piano", "A keyboard instrument with strings."), ("flute", "A woodwind instrument held sideways."), ("guitar", "A stringed instrument commonly played by strumming."), ("symphony", "A large-scale composition for an orchestra.")),
    "Objects": (("bottle", "A container with a narrow neck."), ("compass", "A tool that points toward magnetic north."), ("lantern", "A portable light with a protective frame."), ("backpack", "A bag carried on your shoulders.")),
    "Travel": (("train", "A long vehicle that runs on railway tracks."), ("journey", "An act of traveling from one place to another."), ("suitcase", "A case for carrying clothes on a trip."), ("passport", "An official document for crossing borders.")),
}
DIFFICULTY = {
    "easy": {"base": 100, "hints": 2, "min": 4, "max": 5},
    "medium": {"base": 175, "hints": 1, "min": 6, "max": 6},
    "hard": {"base": 250, "hints": 1, "min": 7, "max": 12},
}
WORD_HINTS = {
    (category, word): hint
    for category, entries in WORD_BANK.items()
    for word, hint in entries
}
GENERIC_AUTH_ERROR = "The username or password was not accepted."
GENERIC_LOCKOUT_ERROR = "Too many failed sign-in attempts. Please wait and try again later."


def load_env_file(env_path: Path = DEFAULT_ENV_FILE) -> None:
    """Load simple KEY=VALUE entries from a local .env file without overriding os.environ."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


def parse_positive_int(raw: str | int | None, default: int, minimum: int = 1, maximum: int = 86400) -> int:
    try:
        value = int(raw) if raw is not None and str(raw).strip() != "" else default
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, value))


def utc_now_dt() -> datetime:
    return datetime.now(timezone.utc)


def utc_now() -> str:
    return utc_now_dt().isoformat(timespec="seconds")


def parse_utc(timestamp: str | None) -> datetime | None:
    if not timestamp:
        return None
    try:
        parsed = datetime.fromisoformat(timestamp)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def connect_db() -> sqlite3.Connection:
    connection = sqlite3.connect(current_app.config["DATABASE"], timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 10000")
    return connection


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = connect_db()
    return g.db


def init_db() -> None:
    database = Path(current_app.config["DATABASE"])
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database, timeout=10)
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL COLLATE NOCASE UNIQUE,
            email TEXT NOT NULL COLLATE NOCASE UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
            is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
            created_at TEXT NOT NULL,
            updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS games (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            word TEXT NOT NULL,
            category TEXT NOT NULL,
            difficulty TEXT NOT NULL CHECK (difficulty IN ('easy', 'medium', 'hard')),
            guesses TEXT NOT NULL DEFAULT '',
            hints_used INTEGER NOT NULL DEFAULT 0,
            incorrect_guesses INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'won', 'lost')),
            score INTEGER NOT NULL DEFAULT 0,
            started_at TEXT NOT NULL,
            finished_at TEXT
        );
        CREATE TABLE IF NOT EXISTS login_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scope TEXT NOT NULL CHECK (scope IN ('user', 'admin')),
            identifier TEXT NOT NULL,
            ip_address TEXT NOT NULL,
            failed_count INTEGER NOT NULL DEFAULT 0,
            first_failed_at TEXT,
            locked_until TEXT,
            updated_at TEXT NOT NULL,
            UNIQUE(scope, identifier, ip_address)
        );
        CREATE TABLE IF NOT EXISTS custom_words (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            word TEXT NOT NULL COLLATE NOCASE UNIQUE,
            hint TEXT NOT NULL,
            created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS admin_audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            admin_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            admin_username TEXT NOT NULL,
            action TEXT NOT NULL,
            target_type TEXT NOT NULL,
            target_id TEXT,
            details TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS contact_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL,
            subject TEXT NOT NULL,
            message TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'reviewed')),
            created_at TEXT NOT NULL,
            reviewed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
            reviewed_at TEXT
        );
        CREATE INDEX IF NOT EXISTS games_user_started ON games(user_id, started_at DESC);
        CREATE INDEX IF NOT EXISTS games_status_score ON games(status, score DESC);
        CREATE INDEX IF NOT EXISTS games_started ON games(started_at DESC);
        CREATE INDEX IF NOT EXISTS games_status_started ON games(status, started_at DESC);
        CREATE INDEX IF NOT EXISTS login_attempts_lookup ON login_attempts(scope, identifier, ip_address);
        CREATE INDEX IF NOT EXISTS audit_created ON admin_audit_log(created_at DESC, id DESC);
        CREATE INDEX IF NOT EXISTS contact_created ON contact_messages(created_at DESC, id DESC);
        """
    )
    user_columns = {row[1] for row in connection.execute("PRAGMA table_info(users)").fetchall()}
    if "is_active" not in user_columns:
        connection.execute("ALTER TABLE users ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))")
    if "updated_at" not in user_columns:
        connection.execute("ALTER TABLE users ADD COLUMN updated_at TEXT")
        connection.execute("UPDATE users SET updated_at = created_at WHERE updated_at IS NULL")
    game_columns = {row[1] for row in connection.execute("PRAGMA table_info(games)").fetchall()}
    if "is_daily" not in game_columns:
        connection.execute("ALTER TABLE games ADD COLUMN is_daily INTEGER NOT NULL DEFAULT 0 CHECK (is_daily IN (0, 1))")
    if "challenge_date" not in game_columns:
        connection.execute("ALTER TABLE games ADD COLUMN challenge_date TEXT")
    connection.execute("CREATE INDEX IF NOT EXISTS games_user_daily ON games(user_id, challenge_date)")
    connection.commit()
    connection.close()


def get_user(user_id: int | None = None, *, active_only: bool = True) -> sqlite3.Row | None:
    identifier = user_id if user_id is not None else session.get("user_id")
    if not isinstance(identifier, int):
        return None
    row = get_db().execute("SELECT * FROM users WHERE id = ?", (identifier,)).fetchone()
    if row is None:
        return None
    if active_only and not row["is_active"]:
        return None
    return row


def is_api_request() -> bool:
    return request.path.startswith("/api/")


def safe_next_url(target: str | None, *, allowed_prefix: str | None = None, disallowed_prefix: str | None = None) -> str | None:
    if not target:
        return None
    parsed = urlsplit(target)
    if parsed.scheme or parsed.netloc or not target.startswith("/") or target.startswith("//"):
        return None
    if "\\" in target:
        return None
    if allowed_prefix and not (parsed.path == allowed_prefix or parsed.path.startswith(f"{allowed_prefix}/")):
        return None
    if disallowed_prefix and (parsed.path == disallowed_prefix or parsed.path.startswith(f"{disallowed_prefix}/")):
        return None
    return target


def csrf_token() -> str:
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def csrf_required() -> None:
    expected = session.get("csrf_token", "")
    supplied = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token", "")
    if not expected or not supplied or not hmac.compare_digest(str(expected), str(supplied)):
        abort(400, description="Security token expired. Refresh the page and try again.")


def player_required(view: F) -> F:
    """Require an active normal-user session; admins receive 403 without clearing their session."""
    @wraps(view)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        user = get_user()
        if user is None:
            session.clear()
            if is_api_request():
                return jsonify(error="Please sign in to continue."), 401
            flash("Please sign in to continue.", "info")
            return redirect(url_for("login", next=request.path))
        if user["role"] != "user":
            if is_api_request():
                return jsonify(error="Player account required."), 403
            abort(403, description="Administrator accounts cannot access player-only routes.")
        g.user = user
        return view(*args, **kwargs)

    return wrapped  # type: ignore[return-value]


def admin_required(view: F) -> F:
    """Require an active admin session; unauthenticated redirects to /admin/login; normal users get 403 with session preserved."""
    @wraps(view)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        user = get_user()
        if user is None:
            session.clear()
            flash("Please sign in with an administrator account.", "info")
            return redirect(url_for("admin_login", next=request.path))
        if user["role"] != "admin":
            abort(403, description="Administrator access is required for this page.")
        g.user = user
        return view(*args, **kwargs)

    return wrapped  # type: ignore[return-value]


def validate_password(password: str) -> str | None:
    if not 12 <= len(password) <= 128:
        return "Password must be between 12 and 128 characters."
    return None


def validate_credentials(username: str, email: str, password: str) -> str | None:
    username = username.strip()
    email = email.strip().lower()
    if not 3 <= len(username) <= 24 or not all(char.isalnum() or char in "-_ " for char in username):
        return "Username must be 3-24 characters and use letters, numbers, spaces, hyphens, or underscores."
    if len(email) > 254 or email.count("@") != 1 or "." not in email.rsplit("@", 1)[-1]:
        return "Enter a valid email address."
    return validate_password(password)


def _client_ip() -> str:
    return (request.remote_addr or "unknown").strip()[:64]


def _rate_limit_keys(scope: str, username: str) -> list[tuple[str, int]]:
    max_attempts = int(current_app.config["LOGIN_MAX_ATTEMPTS"])
    normalized = username.strip().lower()[:64] or "__blank__"
    return [
        (normalized, max_attempts),
        ("__ip__", max_attempts * 3),
    ]


def is_login_locked(scope: str, username: str) -> tuple[bool, int]:
    """Return (locked, remaining_seconds) without revealing account existence."""
    now = utc_now_dt()
    ip_address = _client_ip()
    db = get_db()
    max_remaining = 0
    for identifier, _limit in _rate_limit_keys(scope, username):
        row = db.execute(
            "SELECT locked_until FROM login_attempts WHERE scope = ? AND identifier = ? AND ip_address = ?",
            (scope, identifier, ip_address),
        ).fetchone()
        if row is None or not row["locked_until"]:
            continue
        locked_until = parse_utc(row["locked_until"])
        if locked_until and locked_until > now:
            remaining = int(math.ceil((locked_until - now).total_seconds()))
            max_remaining = max(max_remaining, remaining)
    return (max_remaining > 0, max_remaining)


def record_failed_login(scope: str, username: str) -> tuple[bool, int]:
    now = utc_now_dt()
    now_iso = now.isoformat(timespec="seconds")
    window_seconds = int(current_app.config["LOGIN_WINDOW_SECONDS"])
    lockout_seconds = int(current_app.config["LOGIN_LOCKOUT_SECONDS"])
    ip_address = _client_ip()
    db = get_db()
    newly_locked = False
    max_remaining = 0

    for identifier, limit in _rate_limit_keys(scope, username):
        row = db.execute(
            "SELECT failed_count, first_failed_at, locked_until FROM login_attempts "
            "WHERE scope = ? AND identifier = ? AND ip_address = ?",
            (scope, identifier, ip_address),
        ).fetchone()
        if row is None:
            failed_count = 1
            first_failed_at = now
        else:
            prev_first = parse_utc(row["first_failed_at"])
            prev_lock = parse_utc(row["locked_until"])
            window_expired = prev_first is None or (now - prev_first).total_seconds() >= window_seconds
            lock_expired = prev_lock is None or prev_lock <= now
            if window_expired and lock_expired:
                failed_count = 1
                first_failed_at = now
            else:
                failed_count = int(row["failed_count"]) + 1
                first_failed_at = prev_first or now

        locked_until_iso: str | None = None
        if failed_count >= limit:
            lock_dt = now + timedelta(seconds=lockout_seconds)
            locked_until_iso = lock_dt.isoformat(timespec="seconds")
            newly_locked = True
            max_remaining = max(max_remaining, lockout_seconds)

        db.execute(
            """
            INSERT INTO login_attempts (scope, identifier, ip_address, failed_count, first_failed_at, locked_until, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(scope, identifier, ip_address) DO UPDATE SET
                failed_count = excluded.failed_count,
                first_failed_at = excluded.first_failed_at,
                locked_until = excluded.locked_until,
                updated_at = excluded.updated_at
            """,
            (scope, identifier, ip_address, failed_count, first_failed_at.isoformat(timespec="seconds"), locked_until_iso, now_iso),
        )
    db.commit()
    return (newly_locked, max_remaining)


def clear_login_failures(scope: str, username: str) -> None:
    normalized = username.strip().lower()[:64] or "__blank__"
    ip_address = _client_ip()
    get_db().execute(
        "DELETE FROM login_attempts WHERE scope = ? AND identifier = ? AND ip_address = ?",
        (scope, normalized, ip_address),
    )
    get_db().commit()


def clear_all_user_lockouts(username: str) -> None:
    normalized = username.strip().lower()[:64]
    if not normalized:
        return
    get_db().execute("DELETE FROM login_attempts WHERE identifier = ?", (normalized,))
    get_db().commit()


def build_pagination(page: int, per_page: int, total: int) -> dict[str, Any]:
    total_pages = max(1, math.ceil(total / per_page)) if total else 1
    current = max(1, min(page, total_pages))
    start_idx = (current - 1) * per_page + 1 if total else 0
    end_idx = min(current * per_page, total)
    window_start = max(1, current - 2)
    window_end = min(total_pages, current + 2)
    return {
        "page": current,
        "per_page": per_page,
        "total": total,
        "total_pages": total_pages,
        "has_prev": current > 1,
        "has_next": current < total_pages,
        "prev_page": current - 1,
        "next_page": current + 1,
        "start_idx": start_idx,
        "end_idx": end_idx,
        "pages": list(range(window_start, window_end + 1)),
    }


def active_admin_count(db: sqlite3.Connection) -> int:
    row = db.execute("SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1").fetchone()
    return int(row[0]) if row else 0


def get_word_bank() -> dict[str, list[tuple[str, str]]]:
    bank: dict[str, list[tuple[str, str]]] = {cat: list(entries) for cat, entries in WORD_BANK.items()}
    rows = get_db().execute("SELECT category, word, hint FROM custom_words ORDER BY category, word").fetchall()
    for row in rows:
        bank.setdefault(row["category"], []).append((row["word"].lower(), row["hint"]))
    return bank


def get_word_hints() -> dict[tuple[str, str], str]:
    hints = dict(WORD_HINTS)
    rows = get_db().execute("SELECT category, word, hint FROM custom_words").fetchall()
    for row in rows:
        hints[(row["category"], row["word"].lower())] = row["hint"]
    return hints


def word_difficulty(word: str) -> str:
    length = len(word)
    if length <= 5:
        return "easy"
    if length == 6:
        return "medium"
    return "hard"


def compute_streaks(db: sqlite3.Connection, user_id: int) -> dict[str, int]:
    rows = db.execute(
        "SELECT status FROM games WHERE user_id = ? AND status != 'active' ORDER BY finished_at ASC, id ASC",
        (user_id,),
    ).fetchall()
    current = 0
    best = 0
    for row in rows:
        if row["status"] == "won":
            current += 1
            best = max(best, current)
        else:
            current = 0
    return {"current": current, "best": best}


def log_admin_action(admin_user: sqlite3.Row, action: str, target_type: str, target_id: int | str | None, details: str = "") -> None:
    get_db().execute(
        "INSERT INTO admin_audit_log (admin_id, admin_username, action, target_type, target_id, details, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (admin_user["id"], admin_user["username"], action, target_type, str(target_id) if target_id is not None else None, details[:240], utc_now()),
    )
    get_db().commit()


DAILY_BONUS_POINTS = 50


def today_utc_str() -> str:
    return utc_now_dt().strftime("%Y-%m-%d")


def get_daily_challenge_entry(date_str: str | None = None) -> dict[str, str]:
    target_date = date_str or today_utc_str()
    bank = get_word_bank()
    pool = sorted(
        (cat, word, hint)
        for cat, entries in bank.items()
        for word, hint in entries
    )
    digest = hashlib.sha256(f"hangman-pro-daily:{target_date}".encode("utf-8")).digest()
    index = int.from_bytes(digest[:8], "big") % len(pool)
    cat, word, hint = pool[index]
    return {"date": target_date, "category": cat, "word": word, "hint": hint, "difficulty": word_difficulty(word)}


def compute_player_stats(db: sqlite3.Connection, user_id: int) -> dict[str, Any]:
    totals = db.execute(
        "SELECT "
        "COUNT(*) AS total_games, "
        "SUM(CASE WHEN status != 'active' THEN 1 ELSE 0 END) AS completed, "
        "SUM(CASE WHEN status = 'won' THEN 1 ELSE 0 END) AS wins, "
        "SUM(CASE WHEN status = 'lost' THEN 1 ELSE 0 END) AS losses, "
        "SUM(CASE WHEN status = 'active' THEN 1 ELSE 0 END) AS active_games, "
        "COALESCE(SUM(CASE WHEN status != 'active' THEN score ELSE 0 END), 0) AS total_score, "
        "COALESCE(MAX(CASE WHEN status = 'won' THEN score ELSE 0 END), 0) AS best_score, "
        "SUM(CASE WHEN status = 'won' AND incorrect_guesses = 0 THEN 1 ELSE 0 END) AS perfect_wins, "
        "SUM(CASE WHEN status = 'won' AND hints_used = 0 THEN 1 ELSE 0 END) AS no_hint_wins, "
        "SUM(CASE WHEN status = 'won' AND difficulty = 'hard' THEN 1 ELSE 0 END) AS hard_wins, "
        "SUM(CASE WHEN status = 'won' AND is_daily = 1 THEN 1 ELSE 0 END) AS daily_wins "
        "FROM games WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    completed = int(totals["completed"] or 0)
    wins = int(totals["wins"] or 0)
    losses = int(totals["losses"] or 0)
    active = int(totals["active_games"] or 0)
    total_score = int(totals["total_score"] or 0)
    best_score = int(totals["best_score"] or 0)
    win_rate = (wins * 100 // completed) if completed else 0
    avg_score = (total_score // completed) if completed else 0
    streaks = compute_streaks(db, user_id)

    difficulty_rows = db.execute(
        "SELECT difficulty, COUNT(*) AS games, "
        "SUM(CASE WHEN status = 'won' THEN 1 ELSE 0 END) AS wins, "
        "SUM(CASE WHEN status = 'lost' THEN 1 ELSE 0 END) AS losses, "
        "COALESCE(SUM(score), 0) AS points, COALESCE(MAX(score), 0) AS best "
        "FROM games WHERE user_id = ? AND status != 'active' "
        "GROUP BY difficulty ORDER BY CASE difficulty WHEN 'easy' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END",
        (user_id,),
    ).fetchall()
    category_rows = db.execute(
        "SELECT category, COUNT(*) AS games, "
        "SUM(CASE WHEN status = 'won' THEN 1 ELSE 0 END) AS wins, "
        "SUM(CASE WHEN status = 'lost' THEN 1 ELSE 0 END) AS losses, "
        "COALESCE(SUM(score), 0) AS points "
        "FROM games WHERE user_id = ? AND status != 'active' "
        "GROUP BY category ORDER BY games DESC, wins DESC, category ASC",
        (user_id,),
    ).fetchall()

    achievements = [
        {"title": "First Victory", "desc": "Win your first Hangman round.", "unlocked": wins >= 1, "icon": "★"},
        {"title": "Sharpshooter", "desc": "Solve a word with zero incorrect guesses.", "unlocked": int(totals["perfect_wins"] or 0) >= 1, "icon": "◎"},
        {"title": "Pure Instinct", "desc": "Win a round without using any hints.", "unlocked": int(totals["no_hint_wins"] or 0) >= 1, "icon": "✦"},
        {"title": "Streak Starter", "desc": "Reach a winning streak of 3 rounds.", "unlocked": streaks["best"] >= 3, "icon": "⚡"},
        {"title": "Unstoppable", "desc": "Reach a winning streak of 5 rounds.", "unlocked": streaks["best"] >= 5, "icon": "♛"},
        {"title": "Hard Mode Hero", "desc": "Conquer a Hard difficulty word.", "unlocked": int(totals["hard_wins"] or 0) >= 1, "icon": "▲"},
        {"title": "Point Collector", "desc": "Earn 500 or more lifetime points.", "unlocked": total_score >= 500, "icon": "◆"},
        {"title": "Veteran Player", "desc": "Complete 10 or more rounds.", "unlocked": completed >= 10, "icon": "♜"},
        {"title": "Daily Challenger", "desc": "Complete a Daily Challenge.", "unlocked": int(totals["daily_wins"] or 0) >= 1, "icon": "☀"},
    ]

    return {
        "total_games": int(totals["total_games"] or 0),
        "games": completed,
        "completed": completed,
        "wins": wins,
        "losses": losses,
        "active": active,
        "win_rate": win_rate,
        "points": total_score,
        "total_score": total_score,
        "best": best_score,
        "best_score": best_score,
        "avg_score": avg_score,
        "current_streak": streaks["current"],
        "best_streak": streaks["best"],
        "difficulty_stats": difficulty_rows,
        "category_stats": category_rows,
        "achievements": achievements,
        "unlocked_count": sum(1 for item in achievements if item["unlocked"]),
    }


def get_leaderboard_entries(db: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = db.execute(
        "SELECT u.id, u.username, "
        "COALESCE(SUM(CASE WHEN g.status != 'active' THEN g.score ELSE 0 END), 0) AS total_score, "
        "COALESCE(MAX(CASE WHEN g.status = 'won' THEN g.score ELSE 0 END), 0) AS best_score, "
        "SUM(CASE WHEN g.status != 'active' THEN 1 ELSE 0 END) AS games, "
        "SUM(CASE WHEN g.status = 'won' THEN 1 ELSE 0 END) AS wins, "
        "SUM(CASE WHEN g.status = 'lost' THEN 1 ELSE 0 END) AS losses "
        "FROM users u JOIN games g ON g.user_id = u.id "
        "WHERE g.status != 'active' "
        "GROUP BY u.id "
        "ORDER BY total_score DESC, best_score DESC, wins DESC, u.username COLLATE NOCASE ASC"
    ).fetchall()
    entries: list[dict[str, Any]] = []
    for idx, row in enumerate(rows, start=1):
        games = int(row["games"] or 0)
        wins = int(row["wins"] or 0)
        losses = int(row["losses"] or 0)
        streaks = compute_streaks(db, int(row["id"]))
        entries.append(
            {
                "rank": idx,
                "id": int(row["id"]),
                "username": row["username"],
                "total_score": int(row["total_score"] or 0),
                "best_score": int(row["best_score"] or 0),
                "games": games,
                "wins": wins,
                "losses": losses,
                "win_rate": (wins * 100 // games) if games else 0,
                "current_streak": streaks["current"],
                "best_streak": streaks["best"],
            }
        )
    return entries


def get_player_rank(db: sqlite3.Connection, user_id: int) -> tuple[int | None, int]:
    entries = get_leaderboard_entries(db)
    for entry in entries:
        if entry["id"] == user_id:
            return entry["rank"], len(entries)
    return None, len(entries)


def calc_game_score(difficulty: str, incorrect: int, hints_used: int, is_daily: bool, won: bool) -> int:
    if not won:
        return 0
    bonus = DAILY_BONUS_POINTS if is_daily else 0
    return max(0, DIFFICULTY[difficulty]["base"] + (6 - incorrect) * 15 - hints_used * 20 + bonus)


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    load_env_file()
    app = Flask(__name__, instance_path=str(BASE_DIR / "instance"), instance_relative_config=True)
    secret_key = os.environ.get("HANGMAN_SECRET_KEY")
    app.config.from_mapping(
        SECRET_KEY=secret_key,
        DATABASE=os.environ.get("HANGMAN_DATABASE", str(DEFAULT_DATABASE)),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("HANGMAN_COOKIE_SECURE", "0") == "1",
        PERMANENT_SESSION_LIFETIME=60 * 60 * 8,
        MAX_CONTENT_LENGTH=16 * 1024,
        LOGIN_MAX_ATTEMPTS=parse_positive_int(os.environ.get("HANGMAN_LOGIN_MAX_ATTEMPTS"), 5, 1, 100),
        LOGIN_LOCKOUT_SECONDS=parse_positive_int(os.environ.get("HANGMAN_LOGIN_LOCKOUT_SECONDS"), 900, 1, 86400),
        LOGIN_WINDOW_SECONDS=parse_positive_int(os.environ.get("HANGMAN_LOGIN_WINDOW_SECONDS"), 900, 1, 86400),
    )
    if test_config:
        app.config.update(test_config)
    if not app.config.get("SECRET_KEY"):
        raise RuntimeError("Set HANGMAN_SECRET_KEY to a long, random value before starting the application.")

    app.jinja_env.globals["csrf_token"] = csrf_token
    app.jinja_env.globals["current_user"] = lambda: get_user()
    app.jinja_env.globals["difficulty"] = DIFFICULTY
    app.jinja_env.globals["word_categories"] = sorted(WORD_BANK)

    @app.before_request
    def protect_mutations() -> None:
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            csrf_required()

    @app.teardown_appcontext
    def close_db(_error: BaseException | None = None) -> None:
        connection = g.pop("db", None)
        if connection is not None:
            connection.close()

    @app.after_request
    def security_headers(response: Any) -> Any:
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(409)
    def handle_http_error(error: Any) -> Any:
        code = getattr(error, "code", 500)
        description = getattr(error, "description", "The request could not be completed.")
        if is_api_request():
            return jsonify(error=description), code
        titles = {
            400: "Bad request",
            403: "Access restricted",
            404: "Page not found",
            409: "Conflict",
        }
        return render_template("error.html", code=code, title=titles.get(code, "Error"), message=description), code

    @app.errorhandler(500)
    def handle_server_error(_error: Any) -> Any:
        description = "An unexpected error occurred. Please try again."
        if is_api_request():
            return jsonify(error=description), 500
        return render_template("error.html", code=500, title="Server error", message=description), 500

    @app.cli.command("init-db")
    def init_db_command() -> None:
        """Create or migrate the database schema if needed."""
        init_db()
        click.echo(f"Database ready: {app.config['DATABASE']}")

    @app.cli.command("init-admin")
    def init_admin_command() -> None:
        """Create the first administrator interactively; no credentials are preconfigured."""
        init_db()
        connection = sqlite3.connect(app.config["DATABASE"], timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute("SELECT 1 FROM users WHERE role = 'admin' LIMIT 1").fetchone():
                connection.rollback()
                raise click.ClickException("An administrator already exists. Sign in at /admin/login.")
            username = click.prompt("Admin username").strip()
            email = click.prompt("Admin email").strip().lower()
            password = click.prompt("Admin password", hide_input=True, confirmation_prompt=True)
            error = validate_credentials(username, email, password)
            if error:
                connection.rollback()
                raise click.ClickException(error)
            now = utc_now()
            try:
                connection.execute(
                    "INSERT INTO users (username, email, password_hash, role, is_active, created_at, updated_at) "
                    "VALUES (?, ?, ?, 'admin', 1, ?, ?)",
                    (username, email, generate_password_hash(password), now, now),
                )
                connection.commit()
            except sqlite3.IntegrityError as exc:
                connection.rollback()
                raise click.ClickException("That username or email is already registered.") from exc
        finally:
            connection.close()
        click.echo("Administrator account created. Keep these credentials private.")

    @app.get("/")
    def index() -> Any:
        user = get_user()
        if user:
            return redirect(url_for("admin_dashboard" if user["role"] == "admin" else "dashboard"))
        return render_template("landing.html")

    def authenticate(expected_role: str) -> tuple[sqlite3.Row | None, int]:
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        locked, _remaining = is_login_locked(expected_role, username)
        if locked:
            flash(GENERIC_LOCKOUT_ERROR, "danger")
            return None, 429

        user = get_db().execute("SELECT * FROM users WHERE username = ? COLLATE NOCASE", (username,)).fetchone()
        password_hash = user["password_hash"] if user is not None else DUMMY_PASSWORD_HASH
        password_ok = check_password_hash(password_hash, password)
        accepted = user is not None and password_ok and user["role"] == expected_role and bool(user["is_active"])
        if not accepted:
            newly_locked, _ = record_failed_login(expected_role, username)
            if newly_locked:
                flash(GENERIC_LOCKOUT_ERROR, "danger")
                return None, 429
            flash(GENERIC_AUTH_ERROR, "danger")
            return None, 200

        clear_login_failures(expected_role, username)
        session.clear()
        session["user_id"] = user["id"]
        session["csrf_token"] = secrets.token_urlsafe(32)
        session.permanent = True
        return user, 200

    @app.route("/register", methods=["GET", "POST"])
    def register() -> Any:
        if request.method == "POST":
            username = request.form.get("username", "")
            email = request.form.get("email", "")
            password = request.form.get("password", "")
            confirmation = request.form.get("confirm_password", "")
            error = validate_credentials(username, email, password)
            if error:
                flash(error, "danger")
            elif password != confirmation:
                flash("Passwords do not match.", "danger")
            else:
                now = utc_now()
                try:
                    get_db().execute(
                        "INSERT INTO users (username, email, password_hash, role, is_active, created_at, updated_at) "
                        "VALUES (?, ?, ?, 'user', 1, ?, ?)",
                        (username.strip(), email.strip().lower(), generate_password_hash(password), now, now),
                    )
                    get_db().commit()
                except sqlite3.IntegrityError:
                    flash("That username or email is already registered.", "danger")
                else:
                    flash("Account created. Sign in to start playing.", "success")
                    return redirect(url_for("login"))
        return render_template("auth.html", mode="register", admin=False)

    @app.route("/login", methods=["GET", "POST"])
    def login() -> Any:
        if request.method == "POST":
            user, status_code = authenticate("user")
            if user is not None:
                target = safe_next_url(request.args.get("next") or request.form.get("next"), disallowed_prefix="/admin")
                if target in {"/login", "/register"}:
                    target = None
                return redirect(target or url_for("dashboard"))
            return render_template("auth.html", mode="login", admin=False), status_code
        return render_template("auth.html", mode="login", admin=False)

    @app.route("/admin/login", methods=["GET", "POST"])
    def admin_login() -> Any:
        if request.method == "POST":
            user, status_code = authenticate("admin")
            if user is not None:
                target = safe_next_url(request.args.get("next") or request.form.get("next"), allowed_prefix="/admin")
                if target == "/admin/login":
                    target = None
                return redirect(target or url_for("admin_dashboard"))
            return render_template("auth.html", mode="login", admin=True), status_code
        return render_template("auth.html", mode="login", admin=True)

    @app.post("/logout")
    def logout() -> Any:
        session.clear()
        flash("You have been signed out.", "success")
        return redirect(url_for("index"))

    @app.get("/dashboard")
    @player_required
    def dashboard() -> Any:
        user = g.user
        db = get_db()
        stats = compute_player_stats(db, user["id"])
        totals = {
            "games": stats["completed"],
            "wins": stats["wins"],
            "losses": stats["losses"],
            "points": stats["total_score"],
            "best": stats["best_score"],
        }
        streaks = {"current": stats["current_streak"], "best": stats["best_streak"]}
        player_rank, ranked_total = get_player_rank(db, user["id"])
        history = db.execute(
            "SELECT * FROM games WHERE user_id = ? AND status != 'active' ORDER BY finished_at DESC, id DESC LIMIT 8",
            (user["id"],),
        ).fetchall()
        leaderboard_rows = get_leaderboard_entries(db)[:8]
        categories = sorted(get_word_bank())
        resume_id = request.args.get("resume", type=int)
        resume_game = None
        if resume_id:
            resume_game = db.execute(
                "SELECT id, category, difficulty, is_daily FROM games WHERE id = ? AND user_id = ? AND status = 'active'",
                (resume_id, user["id"]),
            ).fetchone()
        latest_active = db.execute(
            "SELECT id, category, difficulty, incorrect_guesses, is_daily, started_at FROM games "
            "WHERE user_id = ? AND status = 'active' ORDER BY started_at DESC, id DESC LIMIT 1",
            (user["id"],),
        ).fetchone()
        today = today_utc_str()
        daily_game = db.execute(
            "SELECT id, status, score FROM games WHERE user_id = ? AND is_daily = 1 AND challenge_date = ? LIMIT 1",
            (user["id"], today),
        ).fetchone()
        return render_template(
            "dashboard.html",
            totals=totals,
            stats=stats,
            streaks=streaks,
            player_rank=player_rank,
            ranked_total=ranked_total,
            history=history,
            leaderboard=leaderboard_rows,
            categories=categories,
            latest_active=latest_active,
            resume_game_id=resume_game["id"] if resume_game else None,
            daily_game=daily_game,
            today_date=today,
        )

    def active_game(game_id: int) -> sqlite3.Row:
        row = get_db().execute("SELECT * FROM games WHERE id = ? AND user_id = ?", (game_id, g.user["id"])).fetchone()
        if row is None:
            abort(404)
        if row["status"] != "active":
            abort(409, description="This round has already ended.")
        return row

    def public_game(game: sqlite3.Row) -> dict[str, Any]:
        guesses = set(game["guesses"])
        finished = game["status"] != "active"
        return {
            "id": game["id"],
            "category": game["category"],
            "difficulty": game["difficulty"],
            "is_daily": bool(game["is_daily"]) if "is_daily" in game.keys() else False,
            "challenge_date": game["challenge_date"] if "challenge_date" in game.keys() else None,
            "masked_word": " ".join(letter if letter in guesses or finished else "_" for letter in game["word"]),
            "guessed_letters": sorted(guesses),
            "incorrect_letters": sorted(letter for letter in guesses if letter not in game["word"]),
            "incorrect_guesses": game["incorrect_guesses"],
            "remaining_attempts": 6 - game["incorrect_guesses"],
            "hints_left": DIFFICULTY[game["difficulty"]]["hints"] - game["hints_used"],
            "status": game["status"],
            "score": game["score"],
        }

    @app.get("/api/games/active")
    @player_required
    def get_active_game_api() -> Any:
        row = get_db().execute(
            "SELECT * FROM games WHERE user_id = ? AND status = 'active' ORDER BY started_at DESC, id DESC LIMIT 1",
            (g.user["id"],),
        ).fetchone()
        return jsonify(game=public_game(row) if row else None)

    @app.post("/api/daily/start")
    @player_required
    def start_daily_challenge() -> Any:
        today = today_utc_str()
        db = get_db()
        existing = db.execute(
            "SELECT * FROM games WHERE user_id = ? AND is_daily = 1 AND challenge_date = ? LIMIT 1",
            (g.user["id"], today),
        ).fetchone()
        if existing is not None:
            return jsonify(game=public_game(existing), already_exists=True), 200
        daily = get_daily_challenge_entry(today)
        cursor = db.execute(
            "INSERT INTO games (user_id, word, category, difficulty, is_daily, challenge_date, started_at) "
            "VALUES (?, ?, ?, ?, 1, ?, ?)",
            (g.user["id"], daily["word"], daily["category"], daily["difficulty"], today, utc_now()),
        )
        db.commit()
        game = db.execute("SELECT * FROM games WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return jsonify(game=public_game(game), already_exists=False), 201

    @app.get("/api/game/options")
    @player_required
    def game_options() -> Any:
        return jsonify({"categories": sorted(get_word_bank()), "difficulties": list(DIFFICULTY)})

    @app.post("/api/games")
    @player_required
    def start_game() -> Any:
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify(error="Send game settings as a JSON object."), 400
        difficulty = payload.get("difficulty")
        category = payload.get("category", "Random")
        word_bank = get_word_bank()
        if not isinstance(difficulty, str) or difficulty not in DIFFICULTY:
            return jsonify(error="Choose Easy, Medium, or Hard difficulty."), 400
        if not isinstance(category, str) or len(category) > 30 or (category != "Random" and category not in word_bank):
            return jsonify(error="Choose a valid word category."), 400
        candidates = [
            (category_name, word, hint)
            for category_name, entries in word_bank.items()
            if category == "Random" or category_name == category
            for word, hint in entries
            if DIFFICULTY[difficulty]["min"] <= len(word) <= DIFFICULTY[difficulty]["max"]
        ]
        if not candidates:
            return jsonify(error="No words are available for this selection."), 400
        chosen_category, word, _hint = secrets.choice(candidates)
        cursor = get_db().execute(
            "INSERT INTO games (user_id, word, category, difficulty, started_at) VALUES (?, ?, ?, ?, ?)",
            (g.user["id"], word, chosen_category, difficulty, utc_now()),
        )
        get_db().commit()
        game = get_db().execute("SELECT * FROM games WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return jsonify(game=public_game(game)), 201

    @app.post("/api/games/<int:game_id>/guess")
    @player_required
    def guess_letter(game_id: int) -> Any:
        game = active_game(game_id)
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify(error="Send the guess as a JSON object."), 400
        letter = payload.get("letter")
        if not isinstance(letter, str) or len(letter.strip()) != 1 or not letter.strip().isascii() or not letter.strip().isalpha():
            return jsonify(error="Enter one English letter."), 400
        letter = letter.strip().lower()
        guesses = set(game["guesses"])
        if letter in guesses:
            return jsonify(error="That letter has already been guessed."), 400
        guesses.add(letter)
        incorrect = game["incorrect_guesses"] + (letter not in game["word"])
        won = all(character in guesses for character in game["word"])
        lost = incorrect >= 6
        status = "won" if won else "lost" if lost else "active"
        is_daily = bool(game["is_daily"]) if "is_daily" in game.keys() else False
        score = calc_game_score(game["difficulty"], incorrect, game["hints_used"], is_daily, won)
        finished_at = utc_now() if status != "active" else None
        get_db().execute(
            "UPDATE games SET guesses = ?, incorrect_guesses = ?, status = ?, score = ?, finished_at = ? WHERE id = ?",
            ("".join(sorted(guesses)), incorrect, status, score, finished_at, game_id),
        )
        get_db().commit()
        updated = get_db().execute("SELECT * FROM games WHERE id = ?", (game_id,)).fetchone()
        return jsonify(game=public_game(updated), correct=letter in game["word"])

    @app.post("/api/games/<int:game_id>/hint")
    @player_required
    def game_hint(game_id: int) -> Any:
        game = active_game(game_id)
        if game["hints_used"] >= DIFFICULTY[game["difficulty"]]["hints"]:
            return jsonify(error="No hints remain for this difficulty."), 400
        guesses = set(game["guesses"])
        available = sorted(set(game["word"]) - guesses)
        if not available:
            return jsonify(error="There are no unrevealed letters."), 400
        letter = available[0]
        guesses.add(letter)
        won = all(character in guesses for character in game["word"])
        status = "won" if won else "active"
        is_daily = bool(game["is_daily"]) if "is_daily" in game.keys() else False
        score = calc_game_score(game["difficulty"], game["incorrect_guesses"], game["hints_used"] + 1, is_daily, won)
        get_db().execute(
            "UPDATE games SET guesses = ?, hints_used = hints_used + 1, status = ?, score = ?, finished_at = ? WHERE id = ?",
            ("".join(sorted(guesses)), status, score, utc_now() if won else None, game_id),
        )
        get_db().commit()
        updated = get_db().execute("SELECT * FROM games WHERE id = ?", (game_id,)).fetchone()
        response_game = public_game(updated)
        response_game["hint"] = get_word_hints().get((updated["category"], updated["word"]), "No extra clue available.")
        return jsonify(game=response_game, revealed=letter)

    @app.get("/api/games/<int:game_id>")
    @player_required
    def get_game(game_id: int) -> Any:
        game = get_db().execute("SELECT * FROM games WHERE id = ? AND user_id = ?", (game_id, g.user["id"])).fetchone()
        if game is None:
            abort(404)
        return jsonify(game=public_game(game))

    @app.get("/profile")
    @player_required
    def profile() -> Any:
        db = get_db()
        stats = compute_player_stats(db, g.user["id"])
        totals = {
            "games": stats["completed"],
            "wins": stats["wins"],
            "losses": stats["losses"],
            "points": stats["total_score"],
            "best": stats["best_score"],
        }
        streaks = {"current": stats["current_streak"], "best": stats["best_streak"]}
        history = db.execute("SELECT * FROM games WHERE user_id = ? AND status != 'active' ORDER BY finished_at DESC, id DESC LIMIT 25", (g.user["id"],)).fetchall()
        return render_template("profile.html", totals=totals, stats=stats, streaks=streaks, history=history)

    @app.get("/history")
    @player_required
    def player_history() -> Any:
        status_filter = request.args.get("status", "all").strip().lower()
        per_page = parse_positive_int(request.args.get("per_page"), 15, 1, 100)
        requested_page = parse_positive_int(request.args.get("page"), 1, 1, 100000)
        where = ["user_id = ?"]
        params: list[Any] = [g.user["id"]]
        if status_filter in {"active", "won", "lost"}:
            where.append("status = ?")
            params.append(status_filter)
        else:
            status_filter = "all"
        where_sql = f"WHERE {' AND '.join(where)}"
        db = get_db()
        total = int(db.execute(f"SELECT COUNT(*) FROM games {where_sql}", params).fetchone()[0])
        pagination = build_pagination(requested_page, per_page, total)
        offset = (pagination["page"] - 1) * per_page
        games = db.execute(
            f"SELECT * FROM games {where_sql} ORDER BY started_at DESC, id DESC LIMIT ? OFFSET ?",
            [*params, per_page, offset],
        ).fetchall()
        return render_template(
            "history.html",
            games=games,
            pagination=pagination,
            status_filter=status_filter,
            per_page=per_page,
        )

    @app.get("/stats")
    @player_required
    def player_stats() -> Any:
        db = get_db()
        stats = compute_player_stats(db, g.user["id"])
        player_rank, ranked_total = get_player_rank(db, g.user["id"])
        return render_template("stats.html", stats=stats, player_rank=player_rank, ranked_total=ranked_total)

    @app.get("/daily")
    @player_required
    def daily_challenge() -> Any:
        db = get_db()
        today = today_utc_str()
        entry = get_daily_challenge_entry(today)
        game = db.execute(
            "SELECT * FROM games WHERE user_id = ? AND is_daily = 1 AND challenge_date = ? LIMIT 1",
            (g.user["id"], today),
        ).fetchone()
        past_daily = db.execute(
            "SELECT * FROM games WHERE user_id = ? AND is_daily = 1 ORDER BY challenge_date DESC, id DESC LIMIT 14",
            (g.user["id"],),
        ).fetchall()
        return render_template(
            "daily.html",
            today=today,
            difficulty_tier=entry["difficulty"],
            category=entry["category"],
            bonus_points=DAILY_BONUS_POINTS,
            daily_game=public_game(game) if game else None,
            past_daily=past_daily,
        )

    @app.get("/how-to-play")
    def how_to_play() -> Any:
        return render_template("how_to_play.html", daily_bonus=DAILY_BONUS_POINTS)

    @app.get("/about")
    def about() -> Any:
        return render_template("about.html")

    @app.post("/about/contact")
    def submit_contact() -> Any:
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        subject = request.form.get("subject", "").strip()
        message = request.form.get("message", "").strip()
        if not 2 <= len(name) <= 80:
            flash("Enter your name (2-80 characters).", "danger")
        elif len(email) > 254 or email.count("@") != 1 or "." not in email.rsplit("@", 1)[-1]:
            flash("Enter a valid email address.", "danger")
        elif not 3 <= len(subject) <= 120:
            flash("Enter a subject (3-120 characters).", "danger")
        elif not 10 <= len(message) <= 1500:
            flash("Message must be between 10 and 1500 characters.", "danger")
        else:
            get_db().execute(
                "INSERT INTO contact_messages (name, email, subject, message, status, created_at) VALUES (?, ?, ?, ?, 'new', ?)",
                (name, email, subject, message, utc_now()),
            )
            get_db().commit()
            flash("Your message has been saved. Thank you for reaching out!", "success")
        return redirect(url_for("about"))

    @app.post("/profile/email")
    @player_required
    def update_profile_email() -> Any:
        new_email = request.form.get("email", "").strip().lower()
        current_password = request.form.get("current_password", "")
        if len(new_email) > 254 or new_email.count("@") != 1 or "." not in new_email.rsplit("@", 1)[-1]:
            flash("Enter a valid email address.", "danger")
        elif not check_password_hash(g.user["password_hash"], current_password):
            flash("Current password was not accepted.", "danger")
        else:
            try:
                get_db().execute(
                    "UPDATE users SET email = ?, updated_at = ? WHERE id = ?",
                    (new_email, utc_now(), g.user["id"]),
                )
                get_db().commit()
            except sqlite3.IntegrityError:
                flash("That email address is already registered.", "danger")
            else:
                flash("Email address updated.", "success")
        return redirect(url_for("profile"))

    @app.post("/profile/password")
    @player_required
    def update_profile_password() -> Any:
        current_password = request.form.get("current_password", "")
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")
        error = validate_password(new_password)
        if not check_password_hash(g.user["password_hash"], current_password):
            flash("Current password was not accepted.", "danger")
        elif error:
            flash(error, "danger")
        elif new_password != confirm_password:
            flash("New passwords do not match.", "danger")
        else:
            get_db().execute(
                "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
                (generate_password_hash(new_password), utc_now(), g.user["id"]),
            )
            get_db().commit()
            flash("Your password has been updated.", "success")
        return redirect(url_for("profile"))

    @app.get("/leaderboard")
    @player_required
    def leaderboard() -> Any:
        per_page = parse_positive_int(request.args.get("per_page"), 15, 1, 100)
        requested_page = parse_positive_int(request.args.get("page"), 1, 1, 100000)
        all_entries = get_leaderboard_entries(get_db())
        pagination = build_pagination(requested_page, per_page, len(all_entries))
        start = (pagination["page"] - 1) * per_page
        page_entries = all_entries[start : start + per_page]
        podium = all_entries[:3]
        return render_template(
            "leaderboard.html",
            leaderboard=page_entries,
            podium=podium,
            pagination=pagination,
            per_page=per_page,
        )

    @app.get("/admin")
    @admin_required
    def admin_dashboard() -> Any:
        db = get_db()
        analytics = db.execute(
            "SELECT "
            "(SELECT COUNT(*) FROM users) AS total_users, "
            "(SELECT COUNT(*) FROM users WHERE role = 'user') AS players, "
            "(SELECT COUNT(*) FROM users WHERE role = 'admin') AS admins, "
            "(SELECT COUNT(*) FROM users WHERE is_active = 1) AS active_users, "
            "(SELECT COUNT(*) FROM users WHERE is_active = 0) AS suspended, "
            "(SELECT COUNT(*) FROM games) AS total_games, "
            "(SELECT COUNT(*) FROM games WHERE status != 'active') AS completed_games, "
            "(SELECT COUNT(*) FROM games WHERE status = 'won') AS wins, "
            "(SELECT COUNT(*) FROM games WHERE status = 'lost') AS losses, "
            "(SELECT COUNT(*) FROM games WHERE status = 'active') AS active_games, "
            "(SELECT COALESCE(SUM(score), 0) FROM games) AS points, "
            "(SELECT COUNT(*) FROM contact_messages WHERE status = 'new') AS new_messages"
        ).fetchone()
        completed_games = int(analytics["completed_games"] or 0)
        overall_win_rate = (int(analytics["wins"] or 0) * 100 // completed_games) if completed_games else 0
        difficulty_stats = db.execute(
            "SELECT difficulty, COUNT(*) AS games, SUM(CASE WHEN status = 'won' THEN 1 ELSE 0 END) AS wins "
            "FROM games WHERE status != 'active' GROUP BY difficulty "
            "ORDER BY CASE difficulty WHEN 'easy' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END"
        ).fetchall()
        category_stats = db.execute(
            "SELECT category, COUNT(*) AS games, SUM(CASE WHEN status = 'won' THEN 1 ELSE 0 END) AS wins "
            "FROM games WHERE status != 'active' GROUP BY category ORDER BY games DESC, category ASC LIMIT 8"
        ).fetchall()
        recent_games = db.execute(
            "SELECT games.*, users.username FROM games JOIN users ON users.id = games.user_id "
            "ORDER BY games.started_at DESC, games.id DESC LIMIT 12"
        ).fetchall()
        users = db.execute(
            "SELECT users.id, users.username, users.email, users.role, users.is_active, users.created_at, "
            "COUNT(games.id) AS game_count "
            "FROM users LEFT JOIN games ON games.user_id = users.id "
            "GROUP BY users.id ORDER BY users.created_at DESC, users.id DESC LIMIT 10"
        ).fetchall()
        recent_audit = db.execute(
            "SELECT * FROM admin_audit_log ORDER BY created_at DESC, id DESC LIMIT 8"
        ).fetchall()
        return render_template(
            "admin/dashboard.html",
            analytics=analytics,
            overall_win_rate=overall_win_rate,
            difficulty_stats=difficulty_stats,
            category_stats=category_stats,
            recent_games=recent_games,
            users=users,
            recent_audit=recent_audit,
        )

    @app.get("/admin/users")
    @admin_required
    def admin_users() -> Any:
        q = request.args.get("q", "").strip()
        role_filter = request.args.get("role", "all").strip().lower()
        status_filter = request.args.get("status", "all").strip().lower()
        sort_by = request.args.get("sort", "newest").strip().lower()
        per_page = parse_positive_int(request.args.get("per_page"), 15, 1, 100)
        requested_page = parse_positive_int(request.args.get("page"), 1, 1, 100000)

        where: list[str] = []
        params: list[Any] = []
        if q:
            like = f"%{q}%"
            where.append("(users.username LIKE ? OR users.email LIKE ?)")
            params.extend([like, like])
        if role_filter in {"user", "admin"}:
            where.append("users.role = ?")
            params.append(role_filter)
        else:
            role_filter = "all"
        if status_filter == "active":
            where.append("users.is_active = 1")
        elif status_filter == "suspended":
            where.append("users.is_active = 0")
        else:
            status_filter = "all"

        order_map = {
            "newest": "users.created_at DESC, users.id DESC",
            "oldest": "users.created_at ASC, users.id ASC",
            "username": "users.username COLLATE NOCASE ASC",
            "games": "game_count DESC, users.username COLLATE NOCASE ASC",
        }
        if sort_by not in order_map:
            sort_by = "newest"

        where_sql = f"WHERE {' AND '.join(where)}" if where else ""
        db = get_db()
        total = int(db.execute(f"SELECT COUNT(*) FROM users {where_sql}", params).fetchone()[0])
        pagination = build_pagination(requested_page, per_page, total)
        offset = (pagination["page"] - 1) * per_page

        users = db.execute(
            f"SELECT users.id, users.username, users.email, users.role, users.is_active, users.created_at, users.updated_at, "
            f"COUNT(games.id) AS game_count "
            f"FROM users LEFT JOIN games ON games.user_id = users.id "
            f"{where_sql} "
            f"GROUP BY users.id ORDER BY {order_map[sort_by]} "
            f"LIMIT ? OFFSET ?",
            [*params, per_page, offset],
        ).fetchall()
        filters = {"q": q, "role": role_filter, "status": status_filter, "sort": sort_by, "per_page": per_page}
        return render_template("admin/users.html", users=users, pagination=pagination, filters=filters)

    @app.get("/admin/users/<int:user_id>")
    @admin_required
    def admin_user_detail(user_id: int) -> Any:
        db = get_db()
        account = db.execute(
            "SELECT id, username, email, role, is_active, created_at, updated_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if account is None:
            abort(404)
        stats = compute_player_stats(db, user_id)
        per_page = parse_positive_int(request.args.get("per_page"), 15, 1, 100)
        requested_page = parse_positive_int(request.args.get("page"), 1, 1, 100000)
        total = int(db.execute("SELECT COUNT(*) FROM games WHERE user_id = ?", (user_id,)).fetchone()[0])
        pagination = build_pagination(requested_page, per_page, total)
        offset = (pagination["page"] - 1) * per_page
        games = db.execute(
            "SELECT * FROM games WHERE user_id = ? ORDER BY started_at DESC, id DESC LIMIT ? OFFSET ?",
            (user_id, per_page, offset),
        ).fetchall()
        return render_template("admin/user_detail.html", account=account, stats=stats, games=games, pagination=pagination)

    @app.post("/admin/users/<int:user_id>/role")
    @admin_required
    def admin_update_user_role(user_id: int) -> Any:
        new_role = request.form.get("role", "").strip().lower()
        if new_role not in {"user", "admin"}:
            flash("Select a valid account role.", "danger")
            return redirect(url_for("admin_users"))
        db = get_db()
        target = db.execute("SELECT id, username, role, is_active FROM users WHERE id = ?", (user_id,)).fetchone()
        if target is None:
            abort(404)
        if user_id == g.user["id"] and new_role != "admin":
            flash("You cannot demote your own administrator account.", "danger")
            return redirect(url_for("admin_users"))
        if target["role"] == "admin" and target["is_active"] and new_role == "user" and active_admin_count(db) <= 1:
            flash("At least one active administrator account is required.", "danger")
            return redirect(url_for("admin_users"))
        db.execute("UPDATE users SET role = ?, updated_at = ? WHERE id = ?", (new_role, utc_now(), user_id))
        db.commit()
        log_admin_action(g.user, "role_change", "user", user_id, f"{target['username']}: {target['role']} -> {new_role}")
        label = "Administrator" if new_role == "admin" else "Player"
        flash(f"Updated {target['username']}'s role to {label}.", "success")
        return redirect(url_for("admin_users"))

    @app.post("/admin/users/<int:user_id>/status")
    @admin_required
    def admin_update_user_status(user_id: int) -> Any:
        action = request.form.get("action", "").strip().lower()
        if action not in {"suspend", "activate"}:
            flash("Select a valid account status action.", "danger")
            return redirect(url_for("admin_users"))
        db = get_db()
        target = db.execute("SELECT id, username, role, is_active FROM users WHERE id = ?", (user_id,)).fetchone()
        if target is None:
            abort(404)
        if user_id == g.user["id"] and action == "suspend":
            flash("You cannot suspend your own administrator account.", "danger")
            return redirect(url_for("admin_users"))
        if action == "suspend" and target["role"] == "admin" and target["is_active"] and active_admin_count(db) <= 1:
            flash("At least one active administrator account is required.", "danger")
            return redirect(url_for("admin_users"))
        new_active = 1 if action == "activate" else 0
        db.execute("UPDATE users SET is_active = ?, updated_at = ? WHERE id = ?", (new_active, utc_now(), user_id))
        db.commit()
        if action == "activate":
            clear_all_user_lockouts(target["username"])
            log_admin_action(g.user, "user_activate", "user", user_id, f"Activated {target['username']}")
            flash(f"Account {target['username']} is now active.", "success")
        else:
            log_admin_action(g.user, "user_suspend", "user", user_id, f"Suspended {target['username']}")
            flash(f"Account {target['username']} has been suspended.", "success")
        return redirect(url_for("admin_users"))

    @app.post("/admin/users/<int:user_id>/reset-password")
    @admin_required
    def admin_reset_user_password(user_id: int) -> Any:
        db = get_db()
        target = db.execute("SELECT id, username FROM users WHERE id = ?", (user_id,)).fetchone()
        if target is None:
            abort(404)
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")
        error = validate_password(new_password)
        if error:
            flash(error, "danger")
        elif new_password != confirm_password:
            flash("Passwords do not match.", "danger")
        else:
            db.execute(
                "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
                (generate_password_hash(new_password), utc_now(), user_id),
            )
            db.commit()
            clear_all_user_lockouts(target["username"])
            log_admin_action(g.user, "password_reset", "user", user_id, f"Password reset for {target['username']}")
            flash(f"Password reset for {target['username']}.", "success")
        return redirect(url_for("admin_users"))

    @app.post("/admin/users/<int:user_id>/delete")
    @admin_required
    def admin_delete_user(user_id: int) -> Any:
        db = get_db()
        if user_id == g.user["id"]:
            flash("You cannot remove your own administrator account.", "danger")
            return redirect(url_for("admin_users"))
        target = db.execute("SELECT id, username, role, is_active FROM users WHERE id = ?", (user_id,)).fetchone()
        if target is None:
            abort(404)
        if target["role"] == "admin" and target["is_active"] and active_admin_count(db) <= 1:
            flash("At least one active administrator account is required.", "danger")
            return redirect(url_for("admin_users"))
        db.execute("DELETE FROM users WHERE id = ?", (user_id,))
        db.commit()
        clear_all_user_lockouts(target["username"])
        log_admin_action(g.user, "user_delete", "user", user_id, f"Deleted {target['username']} ({target['role']})")
        flash("User and associated game history removed.", "success")
        return redirect(url_for("admin_users"))

    @app.get("/admin/games")
    @admin_required
    def admin_games() -> Any:
        q = request.args.get("q", "").strip()
        status_filter = request.args.get("status", "all").strip().lower()
        difficulty_filter = request.args.get("difficulty", "all").strip().lower()
        category_filter = request.args.get("category", "all").strip()
        per_page = parse_positive_int(request.args.get("per_page"), 20, 1, 100)
        requested_page = parse_positive_int(request.args.get("page"), 1, 1, 100000)

        where: list[str] = []
        params: list[Any] = []
        if q:
            like = f"%{q}%"
            where.append("(users.username LIKE ? OR games.word LIKE ? OR games.category LIKE ?)")
            params.extend([like, like, like])
        if status_filter in {"active", "won", "lost"}:
            where.append("games.status = ?")
            params.append(status_filter)
        else:
            status_filter = "all"
        if difficulty_filter in DIFFICULTY:
            where.append("games.difficulty = ?")
            params.append(difficulty_filter)
        else:
            difficulty_filter = "all"
        all_categories = sorted(get_word_bank())
        if category_filter in all_categories:
            where.append("games.category = ?")
            params.append(category_filter)
        else:
            category_filter = "all"

        where_sql = f"WHERE {' AND '.join(where)}" if where else ""
        db = get_db()
        total = int(
            db.execute(
                f"SELECT COUNT(*) FROM games JOIN users ON users.id = games.user_id {where_sql}",
                params,
            ).fetchone()[0]
        )
        pagination = build_pagination(requested_page, per_page, total)
        offset = (pagination["page"] - 1) * per_page

        games = db.execute(
            f"SELECT games.*, users.username FROM games JOIN users ON users.id = games.user_id "
            f"{where_sql} "
            f"ORDER BY games.started_at DESC, games.id DESC "
            f"LIMIT ? OFFSET ?",
            [*params, per_page, offset],
        ).fetchall()
        leaderboard = db.execute(
            "SELECT users.username, MAX(games.score) AS best_score, COUNT(games.id) AS games "
            "FROM users JOIN games ON games.user_id = users.id WHERE games.status = 'won' "
            "GROUP BY users.id ORDER BY best_score DESC LIMIT 10"
        ).fetchall()
        filters = {
            "q": q,
            "status": status_filter,
            "difficulty": difficulty_filter,
            "category": category_filter,
            "per_page": per_page,
        }
        return render_template(
            "admin/games.html",
            games=games,
            leaderboard=leaderboard,
            pagination=pagination,
            filters=filters,
            categories=all_categories,
        )

    @app.get("/admin/games/<int:game_id>")
    @admin_required
    def admin_game_detail(game_id: int) -> Any:
        db = get_db()
        game = db.execute(
            "SELECT games.*, users.username, users.email FROM games JOIN users ON users.id = games.user_id WHERE games.id = ?",
            (game_id,),
        ).fetchone()
        if game is None:
            abort(404)
        guesses = set(game["guesses"])
        revealed = " ".join(ch.upper() if ch in guesses else "_" for ch in game["word"])
        incorrect_letters = sorted(ch for ch in guesses if ch not in game["word"])
        return render_template(
            "admin/game_detail.html",
            game=game,
            revealed=revealed,
            guessed_letters=sorted(guesses),
            incorrect_letters=incorrect_letters,
            max_hints=DIFFICULTY[game["difficulty"]]["hints"],
        )

    @app.post("/admin/games/<int:game_id>/terminate")
    @admin_required
    def admin_terminate_game(game_id: int) -> Any:
        db = get_db()
        game = db.execute("SELECT id, word, status, user_id FROM games WHERE id = ?", (game_id,)).fetchone()
        if game is None:
            abort(404)
        if game["status"] != "active":
            flash("Only active games can be terminated.", "danger")
        else:
            db.execute(
                "UPDATE games SET status = 'lost', score = 0, finished_at = ? WHERE id = ?",
                (utc_now(), game_id),
            )
            db.commit()
            log_admin_action(g.user, "game_terminate", "game", game_id, f"Terminated active game #{game_id} (word={game['word']})")
            flash(f"Active game #{game_id} was terminated and marked as lost.", "success")
        return redirect(url_for("admin_games"))

    @app.get("/admin/words")
    @admin_required
    def admin_words() -> Any:
        q = request.args.get("q", "").strip().lower()
        cat_filter = request.args.get("category", "all").strip()
        db = get_db()
        custom_rows = db.execute(
            "SELECT id, category, word, hint, created_at FROM custom_words ORDER BY category, word"
        ).fetchall()
        all_built_in = [
            {"category": cat, "word": word, "hint": hint, "difficulty": word_difficulty(word)}
            for cat, entries in sorted(WORD_BANK.items())
            for word, hint in entries
        ]
        all_custom = [
            {
                "id": row["id"],
                "category": row["category"],
                "word": row["word"],
                "hint": row["hint"],
                "difficulty": word_difficulty(row["word"]),
                "created_at": row["created_at"],
            }
            for row in custom_rows
        ]
        categories = sorted(set(WORD_BANK) | {row["category"] for row in custom_rows})
        if cat_filter not in categories:
            cat_filter = "all"

        def matches(item: dict[str, Any]) -> bool:
            if cat_filter != "all" and item["category"] != cat_filter:
                return False
            if q and q not in item["word"].lower() and q not in item["category"].lower() and q not in item["hint"].lower():
                return False
            return True

        built_in = [item for item in all_built_in if matches(item)]
        custom = [item for item in all_custom if matches(item)]
        all_combined = all_built_in + all_custom
        word_stats = {
            "total": len(all_combined),
            "built_in": len(all_built_in),
            "custom": len(all_custom),
            "categories": len(categories),
            "easy": sum(1 for item in all_combined if item["difficulty"] == "easy"),
            "medium": sum(1 for item in all_combined if item["difficulty"] == "medium"),
            "hard": sum(1 for item in all_combined if item["difficulty"] == "hard"),
        }
        return render_template(
            "admin/words.html",
            built_in=built_in,
            custom=custom,
            categories=categories,
            word_stats=word_stats,
            filters={"q": request.args.get("q", "").strip(), "category": cat_filter},
        )

    @app.post("/admin/words")
    @admin_required
    def admin_add_word() -> Any:
        category = request.form.get("category", "").strip()
        word = request.form.get("word", "").strip().lower()
        hint = request.form.get("hint", "").strip()
        if not 2 <= len(category) <= 24 or not all(ch.isalnum() or ch in " -_" for ch in category):
            flash("Category must be 2-24 characters (letters, numbers, spaces, hyphens, underscores).", "danger")
        elif not 4 <= len(word) <= 12 or not word.isascii() or not word.isalpha():
            flash("Word must be 4-12 English letters only.", "danger")
        elif not 5 <= len(hint) <= 180:
            flash("Hint must be between 5 and 180 characters.", "danger")
        elif any(existing_word.lower() == word for entries in WORD_BANK.values() for existing_word, _ in entries):
            flash("That word already exists in the built-in word bank.", "danger")
        else:
            category = category.title()
            try:
                cur = get_db().execute(
                    "INSERT INTO custom_words (category, word, hint, created_by, created_at) VALUES (?, ?, ?, ?, ?)",
                    (category, word, hint, g.user["id"], utc_now()),
                )
                get_db().commit()
            except sqlite3.IntegrityError:
                flash("That custom word already exists.", "danger")
            else:
                log_admin_action(g.user, "word_add", "word", cur.lastrowid, f"Added {word} ({category})")
                flash(f"Added word '{word.upper()}' to {category} ({word_difficulty(word).title()}).", "success")
        return redirect(url_for("admin_words"))

    @app.post("/admin/words/<int:word_id>/delete")
    @admin_required
    def admin_delete_word(word_id: int) -> Any:
        db = get_db()
        row = db.execute("SELECT id, word, category FROM custom_words WHERE id = ?", (word_id,)).fetchone()
        if row is None:
            abort(404)
        db.execute("DELETE FROM custom_words WHERE id = ?", (word_id,))
        db.commit()
        log_admin_action(g.user, "word_delete", "word", word_id, f"Removed {row['word']} ({row['category']})")
        flash(f"Removed custom word '{row['word'].upper()}'.", "success")
        return redirect(url_for("admin_words"))

    @app.get("/admin/audit")
    @admin_required
    def admin_audit() -> Any:
        q = request.args.get("q", "").strip()
        action_filter = request.args.get("action", "all").strip().lower()
        per_page = parse_positive_int(request.args.get("per_page"), 25, 1, 100)
        requested_page = parse_positive_int(request.args.get("page"), 1, 1, 100000)
        db = get_db()
        available_actions = [
            row[0] for row in db.execute("SELECT DISTINCT action FROM admin_audit_log ORDER BY action").fetchall()
        ]
        where: list[str] = []
        params: list[Any] = []
        if q:
            like = f"%{q}%"
            where.append("(admin_username LIKE ? OR action LIKE ? OR target_type LIKE ? OR COALESCE(details, '') LIKE ?)")
            params.extend([like, like, like, like])
        if action_filter != "all" and action_filter in available_actions:
            where.append("action = ?")
            params.append(action_filter)
        else:
            action_filter = "all"
        where_sql = f"WHERE {' AND '.join(where)}" if where else ""
        total = int(db.execute(f"SELECT COUNT(*) FROM admin_audit_log {where_sql}", params).fetchone()[0])
        pagination = build_pagination(requested_page, per_page, total)
        offset = (pagination["page"] - 1) * per_page
        logs = db.execute(
            f"SELECT * FROM admin_audit_log {where_sql} ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
            [*params, per_page, offset],
        ).fetchall()
        return render_template(
            "admin/audit.html",
            logs=logs,
            pagination=pagination,
            available_actions=available_actions,
            filters={"q": q, "action": action_filter, "per_page": per_page},
        )

    @app.get("/admin/system")
    @admin_required
    def admin_system() -> Any:
        db = get_db()
        db_path = Path(current_app.config["DATABASE"])
        db_size_kb = round(db_path.stat().st_size / 1024, 1) if db_path.is_file() else 0.0
        table_counts = {
            name: int(db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0])
            for name in ("users", "games", "custom_words", "admin_audit_log", "login_attempts", "contact_messages")
        }
        integrity = [r[0] for r in db.execute("PRAGMA integrity_check").fetchall()]
        fk_errors = len(db.execute("PRAGMA foreign_key_check").fetchall())
        cutoff_7d = (utc_now_dt() - timedelta(days=7)).isoformat(timespec="seconds")
        activity_7d = db.execute(
            "SELECT substr(started_at, 1, 10) AS day, COUNT(*) AS games, "
            "SUM(CASE WHEN status = 'won' THEN 1 ELSE 0 END) AS wins "
            "FROM games WHERE started_at >= ? GROUP BY day ORDER BY day DESC",
            (cutoff_7d,),
        ).fetchall()
        messages = db.execute(
            "SELECT * FROM contact_messages ORDER BY CASE status WHEN 'new' THEN 0 ELSE 1 END, created_at DESC, id DESC LIMIT 50"
        ).fetchall()
        runtime = {
            "python": platform.python_version(),
            "flask": importlib.metadata.version("flask"),
            "cookie_secure": bool(current_app.config["SESSION_COOKIE_SECURE"]),
            "login_max_attempts": current_app.config["LOGIN_MAX_ATTEMPTS"],
            "login_lockout_seconds": current_app.config["LOGIN_LOCKOUT_SECONDS"],
        }
        return render_template(
            "admin/system.html",
            db_size_kb=db_size_kb,
            table_counts=table_counts,
            integrity_ok=integrity == ["ok"],
            fk_errors=fk_errors,
            activity_7d=activity_7d,
            messages=messages,
            runtime=runtime,
        )

    @app.post("/admin/messages/<int:msg_id>/review")
    @admin_required
    def admin_review_message(msg_id: int) -> Any:
        db = get_db()
        row = db.execute("SELECT id, subject, status FROM contact_messages WHERE id = ?", (msg_id,)).fetchone()
        if row is None:
            abort(404)
        db.execute(
            "UPDATE contact_messages SET status = 'reviewed', reviewed_by = ?, reviewed_at = ? WHERE id = ?",
            (g.user["id"], utc_now(), msg_id),
        )
        db.commit()
        log_admin_action(g.user, "message_review", "message", msg_id, f"Reviewed message: {row['subject'][:80]}")
        flash("Message marked as reviewed.", "success")
        return redirect(url_for("admin_system"))

    with app.app_context():
        init_db()

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
