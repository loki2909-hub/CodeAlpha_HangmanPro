from __future__ import annotations

import os
import re
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from werkzeug.security import check_password_hash, generate_password_hash


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("HANGMAN_SECRET_KEY", "test-import-secret-not-used-for-live-sessions")
os.environ.setdefault("HANGMAN_DATABASE", str(Path(tempfile.gettempdir()) / "hangman-pro-import.sqlite3"))

from app import GENERIC_AUTH_ERROR, GENERIC_LOCKOUT_ERROR, create_app, load_env_file, utc_now  # noqa: E402


class HangmanWebTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.database = Path(self.temporary.name) / "test.sqlite3"
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret-key-with-enough-entropy-123456",
                "DATABASE": str(self.database),
                "SESSION_COOKIE_SECURE": False,
                "LOGIN_MAX_ATTEMPTS": 3,
                "LOGIN_LOCKOUT_SECONDS": 300,
                "LOGIN_WINDOW_SECONDS": 300,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def csrf(self, client, path: str) -> str:
        response = client.get(path)
        self.assertEqual(response.status_code, 200)
        match = re.search(rb'<meta name="csrf-token" content="([^"]+)"', response.data)
        self.assertIsNotNone(match)
        return match.group(1).decode()  # type: ignore[union-attr]

    def register(self, client=None, username: str = "PlayerOne", email: str = "player@example.test", password: str = "LongPassphrase!2026") -> None:
        client = client or self.client
        token = self.csrf(client, "/register")
        response = client.post(
            "/register",
            data={
                "csrf_token": token,
                "username": username,
                "email": email,
                "password": password,
                "confirm_password": password,
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)

    def login(self, client=None, username: str = "PlayerOne", password: str = "LongPassphrase!2026") -> None:
        client = client or self.client
        token = self.csrf(client, "/login")
        response = client.post("/login", data={"csrf_token": token, "username": username, "password": password}, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Welcome back", response.data)

    def login_admin(self, client=None, username: str = "SiteAdmin", password: str = "SecureAdminPass!2026"):
        client = client or self.client
        token = self.csrf(client, "/admin/login")
        return client.post("/admin/login", data={"csrf_token": token, "username": username, "password": password}, follow_redirects=True)

    def post_json(self, client, path: str, payload: dict[str, object]):
        with client.session_transaction() as browser_session:
            token = browser_session["csrf_token"]
        return client.post(path, json=payload, headers={"X-CSRF-Token": token})

    def post_form(self, client, path: str, data: dict[str, object], follow_redirects: bool = False):
        with client.session_transaction() as browser_session:
            token = browser_session["csrf_token"]
        return client.post(path, data={"csrf_token": token, **data}, follow_redirects=follow_redirects)

    def create_admin(self, username: str = "SiteAdmin", password: str = "SecureAdminPass!2026") -> int:
        now = utc_now()
        connection = sqlite3.connect(self.database)
        cursor = connection.execute(
            "INSERT INTO users (username, email, password_hash, role, is_active, created_at, updated_at) VALUES (?, ?, ?, 'admin', 1, ?, ?)",
            (username, f"{username.lower()}@example.test", generate_password_hash(password), now, now),
        )
        connection.commit()
        admin_id = int(cursor.lastrowid)
        connection.close()
        return admin_id

    def get_user_id(self, username: str) -> int:
        connection = sqlite3.connect(self.database)
        row = connection.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
        connection.close()
        self.assertIsNotNone(row)
        return int(row[0])

    def test_registration_hashes_password_and_login_logout(self) -> None:
        self.register()
        connection = sqlite3.connect(self.database)
        password_hash = connection.execute("SELECT password_hash FROM users WHERE username = 'PlayerOne'").fetchone()[0]
        connection.close()
        self.assertNotEqual(password_hash, "LongPassphrase!2026")
        self.assertTrue(password_hash.startswith("scrypt:"))

        self.login()
        with self.client.session_transaction() as browser_session:
            self.assertIn("user_id", browser_session)
        token = self.csrf(self.client, "/dashboard")
        response = self.client.post("/logout", data={"csrf_token": token}, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        with self.client.session_transaction() as browser_session:
            self.assertNotIn("user_id", browser_session)
        self.assertEqual(self.client.get("/profile").status_code, 302)

    def test_registration_validation_rejects_weak_password_and_bad_email(self) -> None:
        token = self.csrf(self.client, "/register")
        response = self.client.post(
            "/register",
            data={"csrf_token": token, "username": "PlayerOne", "email": "not-an-email", "password": "short", "confirm_password": "short"},
        )
        self.assertEqual(response.status_code, 200)
        connection = sqlite3.connect(self.database)
        count = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        connection.close()
        self.assertEqual(count, 0)

    def test_unauthenticated_admin_routes_redirect_to_admin_login(self) -> None:
        for path in ("/admin", "/admin/users", "/admin/games"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 302, path)
            self.assertTrue(response.headers["Location"].startswith("/admin/login?next="), response.headers["Location"])

        for path in ("/admin/users/1/delete", "/admin/users/1/role", "/admin/users/1/status", "/admin/users/1/reset-password"):
            token = self.csrf(self.client, "/login")
            response = self.client.post(path, data={"csrf_token": token})
            self.assertEqual(response.status_code, 302, path)
            self.assertIn("/admin/login", response.headers["Location"])

    def test_normal_user_blocked_from_admin_routes_without_losing_session(self) -> None:
        self.create_admin()
        self.register()
        user_id = self.get_user_id("PlayerOne")
        self.login()

        for path in ("/admin", "/admin/users", "/admin/games"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 403, path)
            with self.client.session_transaction() as browser_session:
                self.assertEqual(browser_session.get("user_id"), user_id)

        for path in (
            f"/admin/users/{user_id}/role",
            f"/admin/users/{user_id}/status",
            f"/admin/users/{user_id}/reset-password",
            f"/admin/users/{user_id}/delete",
        ):
            response = self.post_form(self.client, path, {"role": "admin", "action": "suspend"})
            self.assertEqual(response.status_code, 403, path)
            with self.client.session_transaction() as browser_session:
                self.assertEqual(browser_session.get("user_id"), user_id)

        # Session is still fully valid for normal player routes
        self.assertEqual(self.client.get("/dashboard").status_code, 200)

    def test_admin_blocked_from_player_routes_and_session_preserved(self) -> None:
        admin_id = self.create_admin()
        admin_client = self.app.test_client()

        # Admin cannot log in via /login
        user_login_token = self.csrf(admin_client, "/login")
        response = admin_client.post("/login", data={"csrf_token": user_login_token, "username": "SiteAdmin", "password": "SecureAdminPass!2026"})
        self.assertEqual(response.status_code, 200)
        with admin_client.session_transaction() as browser_session:
            self.assertNotIn("user_id", browser_session)

        # Admin signs in at /admin/login
        response = self.login_admin(admin_client)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Control", response.data)
        self.assertEqual(response.headers.get("X-Frame-Options"), "DENY")

        # Root redirects admin to /admin, not /dashboard
        home = admin_client.get("/")
        self.assertEqual(home.status_code, 302)
        self.assertEqual(home.headers["Location"], "/admin")

        # Player-only HTML and API routes return 403 without clearing admin session
        for path in ("/dashboard", "/profile", "/leaderboard", "/api/game/options", "/api/games/1"):
            blocked = admin_client.get(path)
            self.assertEqual(blocked.status_code, 403, path)
            with admin_client.session_transaction() as browser_session:
                self.assertEqual(browser_session.get("user_id"), admin_id)

        blocked_api = self.post_json(admin_client, "/api/games", {"difficulty": "easy", "category": "Food"})
        self.assertEqual(blocked_api.status_code, 403)
        self.assertEqual(admin_client.get("/admin").status_code, 200)
        self.assertEqual(admin_client.get("/admin/users").status_code, 200)
        self.assertEqual(admin_client.get("/admin/games").status_code, 200)

    def test_safe_next_redirect_blocks_open_redirect(self) -> None:
        self.register()
        token = self.csrf(self.client, "/login?next=https://evil.example/phish")
        response = self.client.post(
            "/login?next=https://evil.example/phish",
            data={"csrf_token": token, "username": "PlayerOne", "password": "LongPassphrase!2026"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/dashboard")

        self.create_admin()
        admin_client = self.app.test_client()
        token = self.csrf(admin_client, "/admin/login?next=/dashboard")
        response = admin_client.post(
            "/admin/login?next=/dashboard",
            data={"csrf_token": token, "username": "SiteAdmin", "password": "SecureAdminPass!2026"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/admin")

    def test_admin_initialization_is_interactive_and_refuses_duplicate(self) -> None:
        runner = self.app.test_cli_runner()
        weak = runner.invoke(
            args=["init-admin"],
            input="FirstAdmin\nfirstadmin@example.test\nshort\nshort\n",
        )
        self.assertNotEqual(weak.exit_code, 0)

        created = runner.invoke(
            args=["init-admin"],
            input="FirstAdmin\nfirstadmin@example.test\nSecureAdminPass!2026\nSecureAdminPass!2026\n",
        )
        self.assertEqual(created.exit_code, 0, created.output)
        connection = sqlite3.connect(self.database)
        row = connection.execute("SELECT role, is_active, password_hash FROM users WHERE username = 'FirstAdmin'").fetchone()
        connection.close()
        self.assertEqual(row[0], "admin")
        self.assertEqual(row[1], 1)
        self.assertNotEqual(row[2], "SecureAdminPass!2026")
        self.assertTrue(check_password_hash(row[2], "SecureAdminPass!2026"))

        duplicate = runner.invoke(args=["init-admin"])
        self.assertNotEqual(duplicate.exit_code, 0)
        self.assertIn("already exists", duplicate.output)

    def test_admin_dashboard_metrics_and_user_management(self) -> None:
        admin_id = self.create_admin()
        for idx in range(17):
            self.register(self.app.test_client(), f"Player{idx:02d}", f"player{idx:02d}@example.test")

        # Seed won, lost, and active games
        p0_id = self.get_user_id("Player00")
        p1_id = self.get_user_id("Player01")
        now = utc_now()
        connection = sqlite3.connect(self.database)
        connection.executemany(
            "INSERT INTO games (user_id, word, category, difficulty, guesses, hints_used, incorrect_guesses, status, score, started_at, finished_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (p0_id, "apple", "Food", "easy", "aple", 1, 0, "won", 170, now, now),
                (p1_id, "planet", "Science", "medium", "xyzqwk", 0, 6, "lost", 0, now, now),
                (p0_id, "volcano", "Nature", "hard", "v", 0, 1, "active", 0, now, None),
            ],
        )
        connection.commit()
        connection.close()

        admin_client = self.app.test_client()
        self.login_admin(admin_client)

        # Dashboard shows total users (18), total games (3), wins (1), losses (1), active games (1)
        dash = admin_client.get("/admin").get_data(as_text=True)
        for label in ("Total users", "Total games", "Wins", "Losses", "Active games"):
            self.assertIn(label, dash)
        self.assertIn("17 players · 1 admins", dash)

        # Pagination & search on /admin/users
        page1 = admin_client.get("/admin/users?per_page=15&page=1").get_data(as_text=True)
        page2 = admin_client.get("/admin/users?per_page=15&page=2").get_data(as_text=True)
        self.assertIn("SHOWING 1–15 OF 18", page1)
        self.assertIn("SHOWING 16–18 OF 18", page2)
        search = admin_client.get("/admin/users?q=player05@example.test").get_data(as_text=True)
        self.assertIn("Player05", search)
        self.assertNotIn("Player06", search)

        # Self-protection: cannot suspend, demote, or delete own admin account
        self.post_form(admin_client, f"/admin/users/{admin_id}/status", {"action": "suspend"})
        self.post_form(admin_client, f"/admin/users/{admin_id}/role", {"role": "user"})
        self.post_form(admin_client, f"/admin/users/{admin_id}/delete", {})
        connection = sqlite3.connect(self.database)
        self_row = connection.execute("SELECT role, is_active FROM users WHERE id = ?", (admin_id,)).fetchone()
        connection.close()
        self.assertEqual(self_row, ("admin", 1))

        # Promote Player00 -> admin
        res = self.post_form(admin_client, f"/admin/users/{p0_id}/role", {"role": "admin"}, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        p0_client = self.app.test_client()
        self.assertEqual(self.login_admin(p0_client, "Player00", "LongPassphrase!2026").status_code, 200)
        self.assertEqual(p0_client.get("/admin").status_code, 200)

        # Demote Player00 back to user
        self.post_form(admin_client, f"/admin/users/{p0_id}/role", {"role": "user"})
        connection = sqlite3.connect(self.database)
        self.assertEqual(connection.execute("SELECT role FROM users WHERE id = ?", (p0_id,)).fetchone()[0], "user")
        connection.close()

        # Suspend Player01 while logged in -> existing session invalidated immediately & login blocked
        p1_client = self.app.test_client()
        self.login(p1_client, "Player01", "LongPassphrase!2026")
        self.post_form(admin_client, f"/admin/users/{p1_id}/status", {"action": "suspend"})
        self.assertEqual(p1_client.get("/dashboard").status_code, 302)
        tok = self.csrf(p1_client, "/login")
        blocked = p1_client.post("/login", data={"csrf_token": tok, "username": "Player01", "password": "LongPassphrase!2026"})
        self.assertIn(GENERIC_AUTH_ERROR.encode(), blocked.data)

        # Filter suspended users
        suspended_page = admin_client.get("/admin/users?status=suspended").get_data(as_text=True)
        self.assertIn("Player01", suspended_page)
        self.assertNotIn("Player02", suspended_page)

        # Activate Player01 -> can sign in again
        self.post_form(admin_client, f"/admin/users/{p1_id}/status", {"action": "activate"})
        self.login(p1_client, "Player01", "LongPassphrase!2026")

        # Reset password rejects weak/mismatched passwords, accepts valid password
        bad = self.post_form(admin_client, f"/admin/users/{p1_id}/reset-password", {"new_password": "short", "confirm_password": "short"}, follow_redirects=True)
        self.assertIn(b"12 and 128 characters", bad.data)
        mismatch = self.post_form(admin_client, f"/admin/users/{p1_id}/reset-password", {"new_password": "BrandNewPassword!2026", "confirm_password": "DifferentPassword!2026"}, follow_redirects=True)
        self.assertIn(b"do not match", mismatch.data)
        ok = self.post_form(admin_client, f"/admin/users/{p1_id}/reset-password", {"new_password": "BrandNewPassword!2026", "confirm_password": "BrandNewPassword!2026"}, follow_redirects=True)
        self.assertIn(b"Password reset for Player01", ok.data)
        p1_new = self.app.test_client()
        tok = self.csrf(p1_new, "/login")
        old_pw = p1_new.post("/login", data={"csrf_token": tok, "username": "Player01", "password": "LongPassphrase!2026"})
        self.assertIn(GENERIC_AUTH_ERROR.encode(), old_pw.data)
        self.login(p1_new, "Player01", "BrandNewPassword!2026")

        # Delete Player00 cascades their games
        self.post_form(admin_client, f"/admin/users/{p0_id}/delete", {})
        connection = sqlite3.connect(self.database)
        self.assertIsNone(connection.execute("SELECT 1 FROM users WHERE id = ?", (p0_id,)).fetchone())
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM games WHERE user_id = ?", (p0_id,)).fetchone()[0], 0)
        connection.close()

    def test_admin_game_history_shows_all_statuses_filters_and_paginates_past_200(self) -> None:
        self.create_admin()
        self.register(self.app.test_client(), "AlphaPlayer", "alpha@example.test")
        alpha_id = self.get_user_id("AlphaPlayer")

        base_time = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
        rows = []
        for idx in range(215):
            started = (base_time + timedelta(minutes=idx)).isoformat(timespec="seconds")
            if idx == 0:
                rows.append((alpha_id, "saffron", "Food", "hard", "s", 2, 1, "active", 0, started, None))
            elif idx % 3 == 0:
                rows.append((alpha_id, "apple", "Food", "easy", "aple", 1, 0, "won", 170, started, started))
            elif idx % 3 == 1:
                rows.append((alpha_id, "planet", "Science", "medium", "xyzqwk", 0, 6, "lost", 0, started, started))
            else:
                rows.append((alpha_id, "volcano", "Nature", "hard", "v", 0, 1, "active", 0, started, None))

        connection = sqlite3.connect(self.database)
        connection.executemany(
            "INSERT INTO games (user_id, word, category, difficulty, guesses, hints_used, incorrect_guesses, status, score, started_at, finished_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
        connection.commit()
        connection.close()

        admin_client = self.app.test_client()
        self.login_admin(admin_client)

        # Verify total count is 215 (NOT truncated to 200) and oldest record beyond 200 is reachable
        page1 = admin_client.get("/admin/games?per_page=20&page=1").get_data(as_text=True)
        self.assertIn("SHOWING 1–20 OF 215", page1)
        page11 = admin_client.get("/admin/games?per_page=20&page=11").get_data(as_text=True)
        self.assertIn("SHOWING 201–215 OF 215", page11)
        self.assertIn("SAFFRON", page11)
        self.assertIn("ACTIVE", page11)
        self.assertIn("2026-01-01 12:00", page11)

        # Filter by status=active, difficulty=hard, category=Food, and search word
        filtered = admin_client.get("/admin/games?q=saffron&status=active&difficulty=hard&category=Food").get_data(as_text=True)
        self.assertIn("SHOWING 1–1 OF 1", filtered)
        self.assertIn("AlphaPlayer", filtered)
        self.assertIn("SAFFRON", filtered)
        self.assertIn(">2<", filtered)  # hints_used

        won_only = admin_client.get("/admin/games?status=won&per_page=10").get_data(as_text=True)
        self.assertIn("WON", won_only)
        self.assertNotIn("result-loss", won_only)
        self.assertNotIn("result-active", won_only)

    def test_login_rate_limiting_and_lockout_for_users_and_admins(self) -> None:
        self.register(username="RatePlayer", email="rate@example.test")
        self.create_admin(username="RateAdmin")

        # User login lockout after 3 failed attempts
        user_client = self.app.test_client()
        token = self.csrf(user_client, "/login")
        for attempt in range(2):
            res = user_client.post("/login", data={"csrf_token": token, "username": "RatePlayer", "password": "WrongPassword!123"})
            self.assertEqual(res.status_code, 200, attempt)
            self.assertIn(GENERIC_AUTH_ERROR.encode(), res.data)
        locked = user_client.post("/login", data={"csrf_token": token, "username": "RatePlayer", "password": "WrongPassword!123"})
        self.assertEqual(locked.status_code, 429)
        self.assertIn(GENERIC_LOCKOUT_ERROR.encode(), locked.data)

        # Correct password is STILL blocked during active lockout
        still_locked = user_client.post("/login", data={"csrf_token": token, "username": "RatePlayer", "password": "LongPassphrase!2026"})
        self.assertEqual(still_locked.status_code, 429)
        with user_client.session_transaction() as browser_session:
            self.assertNotIn("user_id", browser_session)

        # Non-existent account exhibits identical generic error + lockout behavior
        ghost_client = self.app.test_client()
        ghost_tok = self.csrf(ghost_client, "/login")
        for _ in range(2):
            r = ghost_client.post("/login", data={"csrf_token": ghost_tok, "username": "NoSuchAccount", "password": "WrongPassword!123"})
            self.assertEqual(r.status_code, 200)
            self.assertIn(GENERIC_AUTH_ERROR.encode(), r.data)
        ghost_lock = ghost_client.post("/login", data={"csrf_token": ghost_tok, "username": "NoSuchAccount", "password": "WrongPassword!123"})
        self.assertEqual(ghost_lock.status_code, 429)
        self.assertIn(GENERIC_LOCKOUT_ERROR.encode(), ghost_lock.data)

        # Admin login lockout after 3 failed attempts
        admin_client = self.app.test_client()
        adm_tok = self.csrf(admin_client, "/admin/login")
        for _ in range(2):
            r = admin_client.post("/admin/login", data={"csrf_token": adm_tok, "username": "RateAdmin", "password": "WrongAdminPass!123"})
            self.assertEqual(r.status_code, 200)
            self.assertIn(GENERIC_AUTH_ERROR.encode(), r.data)
        adm_locked = admin_client.post("/admin/login", data={"csrf_token": adm_tok, "username": "RateAdmin", "password": "WrongAdminPass!123"})
        self.assertEqual(adm_locked.status_code, 429)
        self.assertIn(GENERIC_LOCKOUT_ERROR.encode(), adm_locked.data)

        # Even valid admin password is blocked during lockout
        adm_still = admin_client.post("/admin/login", data={"csrf_token": adm_tok, "username": "RateAdmin", "password": "SecureAdminPass!2026"})
        self.assertEqual(adm_still.status_code, 429)

        # Once lockout expires, login succeeds again
        expired = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(timespec="seconds")
        connection = sqlite3.connect(self.database)
        connection.execute("UPDATE login_attempts SET locked_until = ? WHERE identifier = 'rateadmin'", (expired,))
        connection.commit()
        connection.close()
        adm_ok = admin_client.post("/admin/login", data={"csrf_token": adm_tok, "username": "RateAdmin", "password": "SecureAdminPass!2026"}, follow_redirects=True)
        self.assertEqual(adm_ok.status_code, 200)
        self.assertIn(b"Control", adm_ok.data)

        # Admin password reset clears lockout for RatePlayer
        rate_player_id = self.get_user_id("RatePlayer")
        self.post_form(admin_client, f"/admin/users/{rate_player_id}/reset-password", {"new_password": "ResetLoginPass!2026", "confirm_password": "ResetLoginPass!2026"})
        self.login(user_client, "RatePlayer", "ResetLoginPass!2026")

    def test_legacy_database_migration_preserves_existing_rows(self) -> None:
        legacy_db = Path(self.temporary.name) / "legacy.sqlite3"
        conn = sqlite3.connect(legacy_db)
        conn.executescript(
            """
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
                created_at TEXT NOT NULL
            );
            CREATE TABLE games (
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
            """
        )
        conn.execute(
            "INSERT INTO users (username, email, password_hash, role, created_at) VALUES (?, ?, ?, 'user', ?)",
            ("LegacyUser", "legacy@example.test", generate_password_hash("LegacyPass!2026"), "2026-01-01T00:00:00+00:00"),
        )
        conn.commit()
        conn.close()

        create_app({"TESTING": True, "SECRET_KEY": "migrate-test-secret-0123456789abcdef", "DATABASE": str(legacy_db)})
        conn = sqlite3.connect(legacy_db)
        cols = {row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
        self.assertIn("is_active", cols)
        self.assertIn("updated_at", cols)
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        self.assertIn("login_attempts", tables)
        row = conn.execute("SELECT username, is_active, updated_at FROM users WHERE username='LegacyUser'").fetchone()
        conn.close()
        self.assertEqual(row, ("LegacyUser", 1, "2026-01-01T00:00:00+00:00"))

    def test_load_env_file_does_not_override_existing_env(self) -> None:
        env_path = Path(self.temporary.name) / ".env"
        env_path.write_text("# comment\nTEST_ENV_A=from_file\nTEST_ENV_B='quoted_value'\n", encoding="utf-8")
        with patch.dict(os.environ, {"TEST_ENV_A": "from_os"}, clear=False):
            os.environ.pop("TEST_ENV_B", None)
            load_env_file(env_path)
            self.assertEqual(os.environ["TEST_ENV_A"], "from_os")
            self.assertEqual(os.environ["TEST_ENV_B"], "quoted_value")

    def test_csrf_required_for_mutations(self) -> None:
        response = self.client.post("/register", data={"username": "PlayerOne"})
        self.assertEqual(response.status_code, 400)

    def test_game_api_rejects_malformed_and_invalid_inputs(self) -> None:
        self.register()
        self.login()
        with self.client.session_transaction() as browser_session:
            token = browser_session["csrf_token"]
        malformed = self.client.post("/api/games", json=["easy"], headers={"X-CSRF-Token": token})
        invalid_level = self.client.post("/api/games", json={"difficulty": "expert", "category": "Random"}, headers={"X-CSRF-Token": token})
        self.assertEqual(malformed.status_code, 400)
        self.assertEqual(invalid_level.status_code, 400)
        with patch("app.secrets.choice", side_effect=lambda items: items[0]):
            game = self.client.post("/api/games", json={"difficulty": "easy", "category": "Food"}, headers={"X-CSRF-Token": token}).get_json()["game"]
        invalid_letter = self.client.post(f"/api/games/{game['id']}/guess", json={"letter": "7"}, headers={"X-CSRF-Token": token})
        self.assertEqual(invalid_letter.status_code, 400)

    def test_game_win_score_hint_and_database_persistence(self) -> None:
        self.register()
        self.login()
        with patch("app.secrets.choice", side_effect=lambda items: items[0]):
            response = self.post_json(self.client, "/api/games", {"difficulty": "easy", "category": "Food"})
        self.assertEqual(response.status_code, 201)
        game = response.get_json()["game"]
        self.assertNotIn("apple", response.get_data(as_text=True))
        self.assertEqual(game["masked_word"], "_ _ _ _ _")
        self.assertNotIn("hint", game)

        hint_response = self.post_json(self.client, f"/api/games/{game['id']}/hint", {})
        self.assertEqual(hint_response.status_code, 200)
        game = hint_response.get_json()["game"]
        self.assertEqual(hint_response.get_json()["revealed"], "a")
        self.assertIn("hint", game)

        for letter in "ple":
            guess_response = self.post_json(self.client, f"/api/games/{game['id']}/guess", {"letter": letter})
        self.assertEqual(guess_response.status_code, 200)
        completed = guess_response.get_json()["game"]
        self.assertEqual(completed["status"], "won")
        self.assertEqual(completed["score"], 170)
        self.assertEqual(self.client.get("/profile").status_code, 200)

        connection = sqlite3.connect(self.database)
        row = connection.execute("SELECT status, score, hints_used FROM games WHERE id = ?", (game["id"],)).fetchone()
        connection.close()
        self.assertEqual(row, ("won", 170, 1))

    def test_six_incorrect_guesses_end_game_and_foreign_user_cannot_read(self) -> None:
        self.register()
        self.login()
        with patch("app.secrets.choice", side_effect=lambda items: items[0]):
            game = self.post_json(self.client, "/api/games", {"difficulty": "hard", "category": "Science"}).get_json()["game"]
        connection = sqlite3.connect(self.database)
        word = connection.execute("SELECT word FROM games WHERE id = ?", (game["id"],)).fetchone()[0]
        connection.close()
        incorrect_letters = [letter for letter in "abcdefghijklmnopqrstuvwxyz" if letter not in word][:6]
        for letter in incorrect_letters:
            response = self.post_json(self.client, f"/api/games/{game['id']}/guess", {"letter": letter})
        self.assertEqual(response.get_json()["game"]["status"], "lost")
        self.assertEqual(response.get_json()["game"]["remaining_attempts"], 0)

        other_client = self.app.test_client()
        self.register(other_client, "SecondPlayer", "second@example.test")
        self.login(other_client, "SecondPlayer")
        self.assertEqual(other_client.get(f"/api/games/{game['id']}").status_code, 404)

    def test_duplicate_registration_rejected(self) -> None:
        self.register(username="DupPlayer", email="dup@example.test")
        token = self.csrf(self.client, "/register")
        res = self.client.post(
            "/register",
            data={
                "csrf_token": token,
                "username": "dupplayer",
                "email": "dup@example.test",
                "password": "LongPassphrase!2026",
                "confirm_password": "LongPassphrase!2026",
            },
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"already registered", res.data)

    def test_player_streaks_and_profile_management_persist(self) -> None:
        self.register(username="StreakUser", email="streak@example.test")
        self.register(self.app.test_client(), username="OtherUser", email="other@example.test")
        uid = self.get_user_id("StreakUser")
        now = utc_now()
        conn = sqlite3.connect(self.database)
        conn.executemany(
            "INSERT INTO games (user_id, word, category, difficulty, guesses, hints_used, incorrect_guesses, status, score, started_at, finished_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (uid, "apple", "Food", "easy", "aple", 0, 0, "won", 190, now, "2026-01-01T10:00:00+00:00"),
                (uid, "mango", "Food", "easy", "mango", 0, 0, "won", 190, now, "2026-01-01T10:05:00+00:00"),
                (uid, "tiger", "Animals", "easy", "abcdef", 0, 6, "lost", 0, now, "2026-01-01T10:10:00+00:00"),
                (uid, "bread", "Food", "easy", "bread", 0, 0, "won", 190, now, "2026-01-01T10:15:00+00:00"),
            ],
        )
        conn.commit()
        conn.close()

        self.login(username="StreakUser")
        dash = self.client.get("/dashboard").get_data(as_text=True)
        prof = self.client.get("/profile").get_data(as_text=True)
        self.assertIn("Current streak <strong>1</strong>", dash)
        self.assertIn("Best <strong>2</strong>", dash)
        self.assertIn("Best streak: 2", prof)

        # Update email validation + success
        bad_pw = self.post_form(self.client, "/profile/email", {"email": "new@example.test", "current_password": "WrongPassword!2026"}, follow_redirects=True)
        self.assertIn(b"not accepted", bad_pw.data)
        dup_email = self.post_form(self.client, "/profile/email", {"email": "other@example.test", "current_password": "LongPassphrase!2026"}, follow_redirects=True)
        self.assertIn(b"already registered", dup_email.data)
        ok_email = self.post_form(self.client, "/profile/email", {"email": "streak.updated@example.test", "current_password": "LongPassphrase!2026"}, follow_redirects=True)
        self.assertIn(b"Email address updated", ok_email.data)

        # Change password validation + success
        bad_cur = self.post_form(self.client, "/profile/password", {"current_password": "WrongPassword!2026", "new_password": "UpdatedPassword!2026", "confirm_password": "UpdatedPassword!2026"}, follow_redirects=True)
        self.assertIn(b"not accepted", bad_cur.data)
        weak_new = self.post_form(self.client, "/profile/password", {"current_password": "LongPassphrase!2026", "new_password": "short", "confirm_password": "short"}, follow_redirects=True)
        self.assertIn(b"12 and 128 characters", weak_new.data)
        ok_pw = self.post_form(self.client, "/profile/password", {"current_password": "LongPassphrase!2026", "new_password": "UpdatedPassword!2026", "confirm_password": "UpdatedPassword!2026"}, follow_redirects=True)
        self.assertIn(b"password has been updated", ok_pw.data)

        # Logout and log back in with new password; stats and email persist
        self.post_form(self.client, "/logout", {})
        self.login(username="StreakUser", password="UpdatedPassword!2026")
        prof_after = self.client.get("/profile").get_data(as_text=True)
        self.assertIn("streak.updated@example.test", prof_after)
        self.assertIn("Best streak: 2", prof_after)

    def test_admin_word_bank_terminate_game_and_audit_log(self) -> None:
        self.create_admin()
        self.register(username="GamerOne", email="gamer@example.test")
        gamer_id = self.get_user_id("GamerOne")
        now = utc_now()
        conn = sqlite3.connect(self.database)
        cur = conn.execute(
            "INSERT INTO games (user_id, word, category, difficulty, guesses, hints_used, incorrect_guesses, status, score, started_at) "
            "VALUES (?, 'cloud', 'Nature', 'easy', 'c', 0, 0, 'active', 0, ?)",
            (gamer_id, now),
        )
        game_id = int(cur.lastrowid)
        conn.commit()
        conn.close()

        # Normal user cannot access new admin endpoints
        player_client = self.app.test_client()
        self.login(player_client, "GamerOne")
        self.assertEqual(player_client.get("/admin/words").status_code, 403)
        self.assertEqual(player_client.get("/admin/audit").status_code, 403)
        self.assertEqual(self.post_form(player_client, f"/admin/games/{game_id}/terminate", {}).status_code, 403)

        admin_client = self.app.test_client()
        self.login_admin(admin_client)

        # Word-bank management validation & add
        bad_word = self.post_form(admin_client, "/admin/words", {"category": "Space", "word": "1234", "hint": "Digits rejected"}, follow_redirects=True)
        self.assertIn(b"4-12 English letters", bad_word.data)
        dup_builtin = self.post_form(admin_client, "/admin/words", {"category": "Food", "word": "apple", "hint": "Duplicate built-in word"}, follow_redirects=True)
        self.assertIn(b"built-in word bank", dup_builtin.data)
        added = self.post_form(admin_client, "/admin/words", {"category": "Space", "word": "nebula", "hint": "A glowing cloud of cosmic gas and dust."}, follow_redirects=True)
        self.assertIn(b"NEBULA", added.data)

        # Custom word is available to players immediately via API
        opts = player_client.get("/api/game/options").get_json()
        self.assertIn("Space", opts["categories"])
        new_game = self.post_json(player_client, "/api/games", {"difficulty": "medium", "category": "Space"})
        self.assertEqual(new_game.status_code, 201)
        hint_res = self.post_json(player_client, f"/api/games/{new_game.get_json()['game']['id']}/hint", {})
        self.assertEqual(hint_res.status_code, 200)
        self.assertIn("cosmic gas", hint_res.get_json()["game"]["hint"])

        # Remove custom word
        conn = sqlite3.connect(self.database)
        word_id = conn.execute("SELECT id FROM custom_words WHERE word = 'nebula'").fetchone()[0]
        conn.close()
        removed = self.post_form(admin_client, f"/admin/words/{word_id}/delete", {}, follow_redirects=True)
        self.assertIn(b"Removed custom word", removed.data)

        # Terminate active game -> marked as lost with finished_at set
        term = self.post_form(admin_client, f"/admin/games/{game_id}/terminate", {}, follow_redirects=True)
        self.assertIn(b"terminated", term.data)
        conn = sqlite3.connect(self.database)
        g_row = conn.execute("SELECT status, score, finished_at FROM games WHERE id = ?", (game_id,)).fetchone()
        conn.close()
        self.assertEqual(g_row[0], "lost")
        self.assertEqual(g_row[1], 0)
        self.assertIsNotNone(g_row[2])

        # Password reset + audit log check (no plaintext passwords ever logged)
        self.post_form(admin_client, f"/admin/users/{gamer_id}/reset-password", {"new_password": "TopSecretReset!2026", "confirm_password": "TopSecretReset!2026"})
        audit_page = admin_client.get("/admin/audit").get_data(as_text=True)
        self.assertIn("WORD_ADD", audit_page)
        self.assertIn("WORD_DELETE", audit_page)
        self.assertIn("GAME_TERMINATE", audit_page)
        self.assertIn("PASSWORD_RESET", audit_page)
        self.assertNotIn("TopSecretReset!2026", audit_page)

    def test_daily_challenge_active_recovery_history_stats_and_leaderboard(self) -> None:
        self.register(username="HeroOne", email="hero1@example.test")
        self.register(self.app.test_client(), username="HeroTwo", email="hero2@example.test")
        self.login(username="HeroOne")

        # Active game recovery API returns null before any game
        self.assertIsNone(self.client.get("/api/games/active").get_json()["game"])

        # Start a normal active game -> active recovery returns it without exposing word
        start_res = self.post_json(self.client, "/api/games", {"difficulty": "easy", "category": "Food"})
        normal_id = start_res.get_json()["game"]["id"]
        recovered = self.client.get("/api/games/active").get_json()["game"]
        self.assertEqual(recovered["id"], normal_id)

        # History hides secret word on active game and filters properly
        hist_active = self.client.get("/history?status=active").get_data(as_text=True)
        self.assertIn("HIDDEN", hist_active)
        self.assertIn(f"#{normal_id}", hist_active)
        self.assertIn("Continue", hist_active)
        hist_won_empty = self.client.get("/history?status=won").get_data(as_text=True)
        self.assertIn("No games found", hist_won_empty)

        # Foreign player cannot see HeroOne's game in /history
        two_client = self.app.test_client()
        self.login(two_client, "HeroTwo")
        self.assertNotIn(f"#{normal_id}", two_client.get("/history").get_data(as_text=True))

        # Daily challenge is idempotent and awards +50 bonus on win
        self.assertEqual(self.client.get("/daily").status_code, 200)
        d1 = self.post_json(self.client, "/api/daily/start", {})
        self.assertEqual(d1.status_code, 201)
        daily_id = d1.get_json()["game"]["id"]
        d2 = self.post_json(self.client, "/api/daily/start", {})
        self.assertEqual(d2.status_code, 200)
        self.assertTrue(d2.get_json()["already_exists"])
        self.assertEqual(d2.get_json()["game"]["id"], daily_id)

        # Solve daily word using DB lookup (test-only)
        conn = sqlite3.connect(self.database)
        daily_word, daily_diff = conn.execute("SELECT word, difficulty FROM games WHERE id = ?", (daily_id,)).fetchone()
        conn.close()
        for ch in sorted(set(daily_word)):
            r = self.post_json(self.client, f"/api/games/{daily_id}/guess", {"letter": ch})
        daily_done = r.get_json()["game"]
        self.assertEqual(daily_done["status"], "won")
        from app import DIFFICULTY, DAILY_BONUS_POINTS
        expected_score = DIFFICULTY[daily_diff]["base"] + 6 * 15 + DAILY_BONUS_POINTS
        self.assertEqual(daily_done["score"], expected_score)

        # Stats & achievements reflect the win & Daily Challenger badge
        stats_page = self.client.get("/stats").get_data(as_text=True)
        self.assertIn("First Victory", stats_page)
        self.assertIn("Daily Challenger", stats_page)
        self.assertIn("Sharpshooter", stats_page)
        self.assertIn("Pure Instinct", stats_page)

        # Leaderboard shows total score, best round, win rate, best streak
        lb = self.client.get("/leaderboard").get_data(as_text=True)
        self.assertIn("HeroOne", lb)
        self.assertIn(str(expected_score), lb)

    def test_public_pages_contact_inbox_and_admin_details_system(self) -> None:
        self.assertEqual(self.client.get("/how-to-play").status_code, 200)
        self.assertEqual(self.client.get("/about").status_code, 200)

        # Submit invalid and valid contact messages
        tok = self.csrf(self.client, "/about")
        bad = self.client.post("/about/contact", data={"csrf_token": tok, "name": "A", "email": "bad", "subject": "Hi", "message": "short"}, follow_redirects=True)
        self.assertIn(b"2-80 characters", bad.data)
        ok = self.client.post(
            "/about/contact",
            data={"csrf_token": tok, "name": "Tester", "email": "tester@example.test", "subject": "Great game", "message": "Really enjoyed the dark arena theme and daily mode!"},
            follow_redirects=True,
        )
        self.assertIn(b"message has been saved", ok.data)

        # Seed user + game + audit entry
        self.create_admin()
        self.register(username="DetailPlayer", email="detail@example.test")
        pid = self.get_user_id("DetailPlayer")
        conn = sqlite3.connect(self.database)
        gcur = conn.execute(
            "INSERT INTO games (user_id, word, category, difficulty, guesses, hints_used, incorrect_guesses, status, score, started_at, finished_at) "
            "VALUES (?, 'planet', 'Science', 'medium', 'pl', 1, 0, 'won', 245, ?, ?)",
            (pid, utc_now(), utc_now()),
        )
        gid = int(gcur.lastrowid)
        msg_id = int(conn.execute("SELECT id FROM contact_messages LIMIT 1").fetchone()[0])
        conn.commit()
        conn.close()

        # Normal user blocked from admin detail/system routes
        u_client = self.app.test_client()
        self.login(u_client, "DetailPlayer")
        self.assertEqual(u_client.get(f"/admin/users/{pid}").status_code, 403)
        self.assertEqual(u_client.get(f"/admin/games/{gid}").status_code, 403)
        self.assertEqual(u_client.get("/admin/system").status_code, 403)
        self.assertEqual(self.post_form(u_client, f"/admin/messages/{msg_id}/review", {}).status_code, 403)

        # Admin views user detail, sorting, game detail, words filter, audit filter, system health & reviews message
        a_client = self.app.test_client()
        self.login_admin(a_client)
        self.assertEqual(a_client.get(f"/admin/users/{pid}").status_code, 200)
        self.assertEqual(a_client.get("/admin/users?sort=username").status_code, 200)
        self.assertEqual(a_client.get("/admin/users?sort=games").status_code, 200)
        self.assertEqual(a_client.get("/admin/users?sort=oldest").status_code, 200)
        gd = a_client.get(f"/admin/games/{gid}").get_data(as_text=True)
        self.assertIn("PLANET", gd)
        self.assertIn("DetailPlayer", gd)
        wf = a_client.get("/admin/words?q=apple&category=Food").get_data(as_text=True)
        self.assertIn("APPLE", wf)
        self.assertNotIn("NEBULA", wf)
        sys_page = a_client.get("/admin/system").get_data(as_text=True)
        self.assertIn("INTEGRITY OK", sys_page)
        self.assertIn("Great game", sys_page)
        rev = self.post_form(a_client, f"/admin/messages/{msg_id}/review", {}, follow_redirects=True)
        self.assertIn(b"marked as reviewed", rev.data)
        audit_filtered = a_client.get("/admin/audit?action=message_review&q=Great").get_data(as_text=True)
        self.assertIn("MESSAGE_REVIEW", audit_filtered)

        # Verify every template compiles cleanly
        tpl_dir = ROOT / "templates"
        for tpl in sorted(tpl_dir.rglob("*.html")):
            rel = tpl.relative_to(tpl_dir).as_posix()
            self.app.jinja_env.get_template(rel)


if __name__ == "__main__":
    unittest.main()
