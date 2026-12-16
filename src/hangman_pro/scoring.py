"""Score calculation for completed Hangman rounds."""

from .game import GameStatus
from .word_bank import Difficulty, parse_difficulty


def calculate_score(
    difficulty: Difficulty | str,
    incorrect_guesses: int,
    hints_used: int = 0,
    won: bool = True,
) -> int:
    """Return a non-negative score; losses always score zero."""
    if incorrect_guesses < 0 or hints_used < 0:
        raise ValueError("Guess and hint counts cannot be negative.")
    if not won:
        return 0
    level = parse_difficulty(difficulty)
    return max(0, level.base_score + (6 - incorrect_guesses) * 15 - hints_used * 20)


def score_for_status(
    difficulty: Difficulty | str,
    incorrect_guesses: int,
    hints_used: int,
    status: GameStatus,
) -> int:
    """Calculate score from a completed game's status."""
    if status is GameStatus.ACTIVE:
        raise ValueError("A score is only available after the round ends.")
    return calculate_score(
        difficulty,
        incorrect_guesses,
        hints_used,
        won=status is GameStatus.WON,
    )