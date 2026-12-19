# Hangman Pro

Hangman Pro is a **CodeAlpha Python Programming Internship** project containing **two separate applications** plus a static web preview:

1. **Python Console Application (`src/`, `tests/`)** — The original standard-library CLI game with JSON persistence and 26 unit tests.
2. **Full-Stack Flask Web Application (`fullstack_web/`)** — A separate web app with Flask, SQLite, authentication, RBAC, gameplay API, player dashboard/profile/streaks, leaderboard, and an admin console (users, game history, word bank, and audit log).
3. **Static Web Demo (`docs/`, `web_demo/`)** — Client-side browser demo hosted on GitHub Pages. *(GitHub Pages hosts static files only and cannot run the Flask backend.)*

---

## Features

### Console Application (`src/`)
- Easy, Medium, and Hard difficulties with themed categories and hints.
- Six incorrect guesses, ASCII hangman stages, scoring, winning streak, and replay flow.
- Separate JSON save files (`data/`) with atomic writes and corruption backup/recovery.
- Standard-library only — zero third-party dependencies.

### Full-Stack Web Application (`fullstack_web/`)
- **Authentication & Security:** Registration, separate user/admin login, Werkzeug `scrypt` hashing, CSRF protection on all mutations, SQLite-backed login rate limiting/lockout (`429`), backend-enforced RBAC with session preservation on `403`, and safe redirect checks.
- **Player Features:** Dashboard, live Hangman gameplay (on-screen & physical A–Z keyboard), hints, Easy/Medium/Hard difficulty, category selection, scoring, current/best winning streaks, replay, personal game history, leaderboard, and profile management (email & password updates).
- **Admin Features:** Overview metrics (total users, total games, wins, losses, active games, win-rate chart), searchable/filterable/paginated user management (promote/demote, suspend/activate, password reset, delete with self/last-admin protection), full paginated game history (`active`, `won`, `lost`) with active-game termination, custom word-bank management, and admin activity audit log.

---

## Project Architecture

```text
CodeAlpha_HangmanPro/
  src/                     Original Python console game (stdlib only)
    main.py
    hangman_pro/
  tests/                   26 unit tests for the console game
  docs/                    Static GitHub Pages demo (index.html)
  web_demo/                Local copy of the static web demo
  fullstack_web/           Separate Flask + SQLite full-stack web app
    app.py                 Routes, RBAC, rate limiting, game logic, schema migrations
    wsgi.py                Production WSGI entry point
    Procfile               Gunicorn startup command for Python hosting
    requirements.txt       Core Flask dependency
    requirements-prod.txt  Core + Gunicorn for Linux deployment
    .env.example           Environment variable template (no real secrets)
    static/                Dark neon CSS and JavaScript game client
    templates/             Jinja2 templates (player + admin views)
    tests/                 Comprehensive Flask test suite
  submission_docs/         Video script, LinkedIn post, and CodeAlpha checklist
```

---

## Installation & Local Setup

### 1. Run the Original Python Console Game

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python src\main.py
```

### 2. Run the Full-Stack Flask Web App

```powershell
Set-Location "fullstack_web"
D:\CodeAlpha\CodeAlpha_HangmanPro\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:HANGMAN_SECRET_KEY = python -c "import secrets; print(secrets.token_urlsafe(48))"
python -m flask --app app init-db
python -m flask --app app init-admin
python -m flask --app app run
```

Open `http://127.0.0.1:5000/`. Players register/sign in at `/login`; administrators sign in at `/admin/login`. See [fullstack_web/README.md](fullstack_web/README.md) for `.env` configuration and deployment details.

---

## Testing

```powershell
# Console application tests (from repo root)
python -m unittest discover -s tests -t . -v

# Full-stack Flask web app tests (from fullstack_web/)
python -m unittest discover -s tests -v
```

---

## Deployment Notes

- **Static demo (`docs/`):** Hosted on GitHub Pages.
- **Full-stack Flask app (`fullstack_web/`):** Requires a Python WSGI host (such as Render, Railway, Fly.io, or PythonAnywhere). Use `requirements-prod.txt`, `Procfile`, and `wsgi:application` with a persistent `HANGMAN_SECRET_KEY`, `HANGMAN_COOKIE_SECURE=1` over HTTPS, and persistent storage for `HANGMAN_DATABASE`.

---

## Screenshots

Screenshots for the console game, player arena, leaderboard, and admin console can be added to this section before final submission (e.g., `docs/screenshots/`).
