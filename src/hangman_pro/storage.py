"""Resilient JSON persistence for player stats and game records."""

from __future__ import annotations

import json
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .player import Player


class JsonStorage:
    """Persist Hangman data in separate, human-readable JSON files."""

    FILES = {
        "players": "players.json",
        "scores": "scores.json",
        "leaderboard": "leaderboard.json",
        "history": "game_history.json",
    }
    DEFAULTS = {"players": {}, "scores": [], "leaderboard": [], "history": []}

    def __init__(self, data_dir: str | Path = "data") -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        for key, filename in self.FILES.items():
            path = self.data_dir / filename
            if not path.exists():
                self._write_json(path, self.DEFAULTS[key])

    def _read_json(self, key: str) -> Any:
        path = self.data_dir / self.FILES[key]
        try:
            with path.open("r", encoding="utf-8") as data_file:
                value = json.load(data_file)
        except (json.JSONDecodeError, UnicodeDecodeError, OSError):
            self._preserve_corrupt_file(path)
            value = self.DEFAULTS[key]
            self._write_json(path, value)
        if not isinstance(value, type(self.DEFAULTS[key])):
            self._preserve_corrupt_file(path)
            value = self.DEFAULTS[key]
            self._write_json(path, value)
        return value

    def _preserve_corrupt_file(self, path: Path) -> None:
        if not path.exists():
            return
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup = path.with_name(f"{path.stem}.corrupt-{timestamp}{path.suffix}")
        shutil.copy2(path, backup)

    @staticmethod
    def _write_json(path: Path, value: Any) -> None:
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", dir=path.parent, delete=False
            ) as data_file:
                json.dump(value, data_file, indent=2, ensure_ascii=False)
                data_file.write("\n")
                temporary_path = Path(data_file.name)
            temporary_path.replace(path)
        finally:
            if temporary_path is not None and temporary_path.exists():
                temporary_path.unlink()

    def load_players(self) -> dict[str, Player]:
        raw_players = self._read_json("players")
        players: dict[str, Player] = {}
        for stored_name, data in raw_players.items():
            try:
                player = Player.from_dict(data)
            except (KeyError, TypeError, ValueError):
                continue
            players[stored_name.casefold()] = player
        return players

    def get_player(self, username: str) -> Player | None:
        return self.load_players().get(username.strip().casefold())

    def save_player(self, player: Player) -> None:
        raw_players = self._read_json("players")
        raw_players[player.username.casefold()] = player.to_dict()
        self._write_json(self.data_dir / self.FILES["players"], raw_players)
        self._refresh_leaderboard()

    def record_game(self, record: dict[str, Any]) -> None:
        history = self._read_json("history")
        scores = self._read_json("scores")
        history.append(record)
        scores.append(record)
        self._write_json(self.data_dir / self.FILES["history"], history)
        self._write_json(self.data_dir / self.FILES["scores"], scores)

    def load_game_history(self) -> list[dict[str, Any]]:
        return self._read_json("history")

    def load_scores(self) -> list[dict[str, Any]]:
        return self._read_json("scores")

    def get_leaderboard(self, limit: int = 10) -> list[dict[str, Any]]:
        if limit < 0:
            raise ValueError("Leaderboard limit cannot be negative.")
        players = [
            player for player in self.load_players().values() if player.games_played
        ]
        players.sort(
            key=lambda player: (
                -player.best_score,
                -player.wins,
                -player.win_percentage,
                player.username.casefold(),
            )
        )
        return [
            player.to_dict() | {"win_percentage": player.win_percentage}
            for player in players[:limit]
        ]

    def _refresh_leaderboard(self) -> None:
        self._write_json(
            self.data_dir / self.FILES["leaderboard"],
            self.get_leaderboard(10),
        )