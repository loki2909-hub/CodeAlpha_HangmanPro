"""Production WSGI entry point for the Hangman Pro Flask application."""

from __future__ import annotations

from app import create_app

application = create_app()
app = application
