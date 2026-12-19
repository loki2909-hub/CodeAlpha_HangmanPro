# Hangman Pro Full-Stack Web App

This is a separate Flask application. It does not import, replace, or change the existing Python console game (`src/`), root `tests/`, `web_demo/`, or GitHub Pages files in `docs/`.

## Requirements

- Python 3.10 or newer
- Internet access when loading pages for Bootstrap 5 and the optional Google font. The backend and SQLite database run locally.

## Setup on Windows PowerShell

```powershell
# Reuse the existing workspace virtual environment (or create fullstack_web\.venv)
Set-Location "D:\CodeAlpha\CodeAlpha_HangmanPro\fullstack_web"
D:\CodeAlpha\CodeAlpha_HangmanPro\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

To create a standalone virtual environment inside `fullstack_web` instead:

```powershell
Set-Location "D:\CodeAlpha\CodeAlpha_HangmanPro\fullstack_web"
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## Environment Configuration

Copy `.env.example` to `.env` and set a strong random `HANGMAN_SECRET_KEY` (never commit `.env` or real secrets):

```powershell
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

`app.py` loads `fullstack_web\.env` automatically without overriding existing OS environment variables and fails fast if `HANGMAN_SECRET_KEY` is missing.

| Variable | Default | Purpose |
| --- | --- | --- |
| `HANGMAN_SECRET_KEY` | *(required)* | Flask session and CSRF signing key |
| `HANGMAN_DATABASE` | `fullstack_web/instance/hangman.sqlite3` | SQLite database file path |
| `HANGMAN_COOKIE_SECURE` | `0` | Set to `1` only over HTTPS |
| `FLASK_DEBUG` | `0` | Set to `1` only for local debugging |
| `HANGMAN_LOGIN_MAX_ATTEMPTS` | `5` | Failed attempts before temporary lockout |
| `HANGMAN_LOGIN_LOCKOUT_SECONDS` | `900` | Lockout duration in seconds (15 min) |
| `HANGMAN_LOGIN_WINDOW_SECONDS` | `900` | Failure counting window in seconds |

## Database Initialization & First Admin Account

```powershell
python -m flask --app app init-db
python -m flask --app app init-admin
```

`init-admin` prompts interactively for username, email, and password (hidden input + confirmation), hashes with Werkzeug `scrypt`, and refuses to run again once an administrator exists. There are **no** built-in or default credentials.

## Local Development Startup

```powershell
python -m flask --app app run
```

Visit `http://127.0.0.1:5000/`. Players use `/register` and `/login`; admins use `/admin/login`.

## Production Deployment

GitHub Pages **cannot** host a Flask backend — keep the existing static demo in `docs/` on GitHub Pages and deploy `fullstack_web/` separately on a Python hosting platform (Render, Railway, PythonAnywhere, or a Linux VM):

- Install dependencies: `pip install -r fullstack_web/requirements-prod.txt`
- WSGI entry point: `fullstack_web/wsgi.py` (`wsgi:application`)
- Startup command (`Procfile`): `gunicorn --chdir fullstack_web --bind 0.0.0.0:$PORT --workers 2 wsgi:application`
- Required env vars: `HANGMAN_SECRET_KEY` (strong random value), `HANGMAN_COOKIE_SECURE=1` (HTTPS), `FLASK_DEBUG=0`, and a persistent `HANGMAN_DATABASE` path (or managed database disk).

## Run Tests

```powershell
python -m unittest discover -s tests -v
```

Tests use isolated temporary SQLite databases and never touch `instance\hangman.sqlite3`.

## Security & Features

- **Auth & RBAC:** Separate user/admin sign-in, Werkzeug `scrypt` hashing, dummy-hash timing mitigation, CSRF on all mutations, backend-enforced `@player_required` and `@admin_required` (403 responses preserve active sessions; unauthenticated `/admin*` redirects to `/admin/login`), safe `next` redirects.
- **Rate Limiting:** Persistent SQLite `login_attempts` table with per-account and per-IP lockout (`429`) and generic error messages.
- **Player Features:** Live Hangman arena (on-screen + physical keyboard), Easy/Medium/Hard, dynamic categories, hints, score calculation, current/best winning streaks, replay, history, leaderboard, and profile email/password management.
- **Admin Features:** Overview stats (total users, total games, wins, losses, active games), searchable/filterable/paginated user management (promote/demote, suspend/activate, password reset, remove with self/last-admin protection), full paginated game history (`active`, `won`, `lost`) with active-game termination, custom word-bank management (`/admin/words`), and activity audit log (`/admin/audit`).
