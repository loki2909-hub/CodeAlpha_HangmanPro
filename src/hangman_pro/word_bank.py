"""Curated words, categories, and difficulty selection for Hangman Pro."""

from __future__ import annotations

import random
from dataclasses import dataclass
from enum import Enum


class Difficulty(str, Enum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"

    @property
    def base_score(self) -> int:
        return {self.EASY: 100, self.MEDIUM: 175, self.HARD: 250}[self]

    @property
    def hint_limit(self) -> int:
        return {self.EASY: 2, self.MEDIUM: 1, self.HARD: 1}[self]


@dataclass(frozen=True)
class WordEntry:
    word: str
    category: str
    hint: str
    difficulty: Difficulty

    def __post_init__(self) -> None:
        normalized = self.word.strip().lower()
        if not normalized or not normalized.isascii() or not normalized.isalpha():
            raise ValueError("Words must contain ASCII letters only.")
        if not self.category.strip() or not self.hint.strip():
            raise ValueError("Each word needs a category and a hint.")
        object.__setattr__(self, "word", normalized)


WORD_ENTRIES = (
    WordEntry(
        "apple", "Food", "A crisp fruit often used in pie.", Difficulty.EASY
    ),
    WordEntry("tiger", "Animals", "A striped big cat.", Difficulty.EASY),
    WordEntry("ocean", "Nature", "A vast body of salt water.", Difficulty.EASY),
    WordEntry(
        "piano", "Music", "A keyboard instrument with strings.", Difficulty.EASY
    ),
    WordEntry("bread", "Food", "A baked staple made from flour.", Difficulty.EASY),
    WordEntry("eagle", "Animals", "A large bird of prey.", Difficulty.EASY),
    WordEntry(
        "cloud",
        "Nature",
        "A visible mass of water droplets in the sky.",
        Difficulty.EASY,
    ),
    WordEntry(
        "flute", "Music", "A woodwind instrument held sideways.", Difficulty.EASY
    ),
    WordEntry(
        "planet", "Science", "A large object orbiting a star.", Difficulty.MEDIUM
    ),
    WordEntry(
        "guitar",
        "Music",
        "A stringed instrument commonly played by strumming.",
        Difficulty.MEDIUM,
    ),
    WordEntry(
        "forest", "Nature", "A large area covered with trees.", Difficulty.MEDIUM
    ),
    WordEntry(
        "castle",
        "Places",
        "A fortified residence from the Middle Ages.",
        Difficulty.MEDIUM,
    ),
    WordEntry(
        "silver", "Science", "A precious metal with the symbol Ag.", Difficulty.MEDIUM
    ),
    WordEntry(
        "bottle", "Objects", "A container with a narrow neck.", Difficulty.MEDIUM
    ),
    WordEntry(
        "island", "Places", "Land completely surrounded by water.", Difficulty.MEDIUM
    ),
    WordEntry(
        "rabbit", "Animals", "A long-eared mammal that hops.", Difficulty.MEDIUM
    ),
    WordEntry(
        "volcano", "Nature", "A mountain that can release lava.", Difficulty.HARD
    ),
    WordEntry(
        "diamond",
        "Science",
        "A very hard gemstone made of carbon.",
        Difficulty.HARD,
    ),
    WordEntry(
        "compass",
        "Objects",
        "A tool that points toward magnetic north.",
        Difficulty.HARD,
    ),
    WordEntry(
        "harvest", "Nature", "The gathering of a ripe crop.", Difficulty.HARD
    ),
    WordEntry(
        "mystery",
        "Books",
        "A story centered on solving a puzzle or crime.",
        Difficulty.HARD,
    ),
    WordEntry(
        "journey",
        "Travel",
        "An act of traveling from one place to another.",
        Difficulty.HARD,
    ),
    WordEntry("quartz", "Science", "A common crystalline mineral.", Difficulty.HARD),
    WordEntry(
        "whistle",
        "Music",
        "A high-pitched sound made by blowing air.",
        Difficulty.HARD,
    ),
)


def parse_difficulty(value: str | Difficulty) -> Difficulty:
    """Convert user input to a difficulty value, rejecting unknown levels."""
    if isinstance(value, Difficulty):
        return value
    try:
        return Difficulty(value.strip().lower())
    except (AttributeError, ValueError) as error:
        choices = ", ".join(level.value.title() for level in Difficulty)
        raise ValueError(f"Choose a difficulty: {choices}.") from error


class WordBank:
    """Select a random word, optionally constrained by difficulty and category."""

    def __init__(
        self,
        entries: tuple[WordEntry, ...] = WORD_ENTRIES,
        rng: random.Random | None = None,
    ) -> None:
        if not entries:
            raise ValueError("The word bank cannot be empty.")
        self._entries = tuple(entries)
        self._rng = rng or random.Random()

    def categories(self, difficulty: Difficulty | str | None = None) -> list[str]:
        level = parse_difficulty(difficulty) if difficulty is not None else None
        return sorted(
            {
                entry.category
                for entry in self._entries
                if level is None or entry.difficulty == level
            }
        )

    def choose_word(
        self,
        difficulty: Difficulty | str,
        category: str | None = None,
    ) -> WordEntry:
        level = parse_difficulty(difficulty)
        candidates = [entry for entry in self._entries if entry.difficulty == level]
        if category and category.casefold() != "random":
            candidates = [
                entry
                for entry in candidates
                if entry.category.casefold() == category.casefold()
            ]
        if not candidates:
            raise ValueError("No words match that difficulty and category.")
        return self._rng.choice(candidates)