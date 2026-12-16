"""State and rules for a single Hangman round."""

from __future__ import annotations

from enum import Enum


class GameStatus(str, Enum):
    ACTIVE = "active"
    WON = "won"
    LOST = "lost"


class InvalidGuessError(ValueError):
    """Raised when a guess is not exactly one ASCII letter."""


class RepeatedGuessError(ValueError):
    """Raised when a letter has already been guessed."""


class HintUnavailableError(ValueError):
    """Raised when the round has no remaining hint to reveal."""


class HangmanGame:
    """Track guesses and outcome for one secret word."""

    def __init__(self, secret_word: str, max_incorrect: int = 6) -> None:
        word = secret_word.strip().lower()
        if not word or not word.isascii() or not word.isalpha():
            raise ValueError("The secret word must contain ASCII letters only.")
        if max_incorrect < 1:
            raise ValueError("At least one incorrect guess must be allowed.")
        self.secret_word = word
        self.max_incorrect = max_incorrect
        self.guessed_letters: set[str] = set()
        self.incorrect_letters: set[str] = set()
        self.hints_used = 0
        self.status = GameStatus.ACTIVE

    @property
    def incorrect_guesses(self) -> int:
        return len(self.incorrect_letters)

    @property
    def remaining_attempts(self) -> int:
        return self.max_incorrect - self.incorrect_guesses

    @property
    def masked_word(self) -> str:
        return " ".join(
            letter if letter in self.guessed_letters else "_"
            for letter in self.secret_word
        )

    def guess(self, value: str) -> bool:
        """Apply one letter guess and return whether it occurs in the word."""
        self._ensure_active()
        if not isinstance(value, str) or len(value.strip()) != 1:
            raise InvalidGuessError("Enter exactly one letter.")
        letter = value.strip().lower()
        if not letter.isascii() or not letter.isalpha():
            raise InvalidGuessError("Enter an English letter from A to Z.")
        if letter in self.guessed_letters:
            raise RepeatedGuessError(f"You already guessed '{letter.upper()}'.")
        self.guessed_letters.add(letter)
        if letter in self.secret_word:
            if all(character in self.guessed_letters for character in self.secret_word):
                self.status = GameStatus.WON
            return True
        self.incorrect_letters.add(letter)
        if self.incorrect_guesses >= self.max_incorrect:
            self.status = GameStatus.LOST
        return False

    def reveal_hint(self, hint_limit: int) -> str:
        """Reveal an unguessed letter, counting it toward the hint allowance."""
        self._ensure_active()
        if self.hints_used >= hint_limit:
            raise HintUnavailableError("No hints remain for this difficulty.")
        available = sorted(set(self.secret_word) - self.guessed_letters)
        if not available:
            raise HintUnavailableError("There are no unrevealed letters.")
        letter = available[0]
        self.guessed_letters.add(letter)
        self.hints_used += 1
        if all(character in self.guessed_letters for character in self.secret_word):
            self.status = GameStatus.WON
        return letter

    def _ensure_active(self) -> None:
        if self.status is not GameStatus.ACTIVE:
            raise RuntimeError("This round has already ended.")