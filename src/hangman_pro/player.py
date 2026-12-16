"""Player identity and lifetime statistics."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Player:
    username: str
    games_played: int = 0
    wins: int = 0
    losses: int = 0
    best_score: int = 0
    current_streak: int = 0
    best_streak: int = 0

    def __post_init__(self) -> None:
        self.username = self.username.strip()
        if not self.username or len(self.username) > 24:
            raise ValueError("Username must be between 1 and 24 characters.")
        statistics = (
            self.games_played,
            self.wins,
            self.losses,
            self.best_score,
            self.current_streak,
            self.best_streak,
        )
        if min(statistics) < 0:
            raise ValueError("Player statistics cannot be negative.")
        if self.games_played != self.wins + self.losses:
            raise ValueError("Games played must equal wins plus losses.")

    @property
    def win_percentage(self) -> float:
        if not self.games_played:
            return 0.0
        return round((self.wins / self.games_played) * 100, 1)

    def record_game(self, won: bool, score: int = 0) -> None:
        if score < 0:
            raise ValueError("Score cannot be negative.")
        self.games_played += 1
        if won:
            self.wins += 1
            self.current_streak += 1
            self.best_streak = max(self.best_streak, self.current_streak)
            self.best_score = max(self.best_score, score)
        else:
            self.losses += 1
            self.current_streak = 0

    def to_dict(self) -> dict[str, str | int]:
        return {
            "username": self.username,
            "games_played": self.games_played,
            "wins": self.wins,
            "losses": self.losses,
            "best_score": self.best_score,
            "current_streak": self.current_streak,
            "best_streak": self.best_streak,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> Player:
        return cls(
            username=str(data["username"]),
            games_played=int(data.get("games_played", 0)),
            wins=int(data.get("wins", 0)),
            losses=int(data.get("losses", 0)),
            best_score=int(data.get("best_score", 0)),
            current_streak=int(data.get("current_streak", 0)),
            best_streak=int(data.get("best_streak", 0)),
        )