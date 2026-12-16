"""Console user interface and application flow for Hangman Pro."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .game import (
    GameStatus,
    HangmanGame,
    HintUnavailableError,
    InvalidGuessError,
    RepeatedGuessError,
)
from .player import Player
from .scoring import score_for_status
from .storage import JsonStorage
from .word_bank import Difficulty, WordBank, parse_difficulty


HANGMAN_STAGES = (
    "  +---+\n  |   |\n      |\n      |\n      |\n      |\n=========",
    "  +---+\n  |   |\n  O   |\n      |\n      |\n      |\n=========",
    "  +---+\n  |   |\n  O   |\n  |   |\n      |\n      |\n=========",
    "  +---+\n  |   |\n  O   |\n /|   |\n      |\n      |\n=========",
    "  +---+\n  |   |\n  O   |\n /|\\  |\n      |\n      |\n=========",
    "  +---+\n  |   |\n  O   |\n /|\\  |\n /    |\n      |\n=========",
    "  +---+\n  |   |\n  O   |\n /|\\  |\n / \\  |\n      |\n=========",
)


def choose_difficulty(
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> Difficulty:
    """Prompt until the player selects an available difficulty."""
    while True:
        value = input_fn("Difficulty (Easy / Medium / Hard): ")
        try:
            return parse_difficulty(value)
        except ValueError as error:
            output_fn(str(error))


def choose_category(
    categories: list[str],
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> str | None:
    """Prompt for a category, with zero meaning a random category."""
    output_fn("Categories: 0. Random")
    for index, category in enumerate(categories, start=1):
        output_fn(f"{index}. {category}")
    while True:
        value = input_fn("Category number: ").strip()
        if value == "0":
            return None
        if value.isdigit() and 1 <= int(value) <= len(categories):
            return categories[int(value) - 1]
        output_fn("Choose one of the listed category numbers.")


def _read_username(
    input_fn: Callable[[str], str],
    output_fn: Callable[[str], None],
) -> str:
    while True:
        username = input_fn("Username (1-24 characters): ").strip()
        try:
            return Player(username).username
        except ValueError as error:
            output_fn(str(error))


def _show_stats(player: Player, output_fn: Callable[[str], None]) -> None:
    output_fn(f"\nStats for {player.username}")
    output_fn(
        f"Games played: {player.games_played}  |  Wins: {player.wins}  "
        f"|  Losses: {player.losses}"
    )
    output_fn(
        f"Win rate: {player.win_percentage:.1f}%  "
        f"|  Best score: {player.best_score}"
    )
    output_fn(
        f"Current streak: {player.current_streak}  "
        f"|  Best streak: {player.best_streak}\n"
    )


def _show_leaderboard(storage: JsonStorage, output_fn: Callable[[str], None]) -> None:
    leaderboard = storage.get_leaderboard(10)
    output_fn("\nTOP 10 LEADERBOARD")
    if not leaderboard:
        output_fn("No completed games yet. Be the first on the board!\n")
        return
    output_fn(" #  Player                    Best   Wins   Win rate")
    for rank, entry in enumerate(leaderboard, start=1):
        output_fn(
            f"{rank:>2}. {entry['username']:<24} {entry['best_score']:>5}"
            f" {entry['wins']:>6} {entry['win_percentage']:>8.1f}%"
        )
    output_fn("")


def _play_round(
    player: Player,
    storage: JsonStorage,
    word_bank: WordBank,
    input_fn: Callable[[str], str],
    output_fn: Callable[[str], None],
) -> None:
    difficulty = choose_difficulty(input_fn, output_fn)
    categories = word_bank.categories(difficulty)
    category = choose_category(categories, input_fn, output_fn)
    entry = word_bank.choose_word(difficulty, category)
    game = HangmanGame(entry.word)

    output_fn(f"\n{difficulty.value.upper()} | {entry.category}")
    output_fn("Type ? to spend a hint and reveal a letter.")
    while game.status is GameStatus.ACTIVE:
        output_fn(HANGMAN_STAGES[game.incorrect_guesses])
        output_fn(f"Word: {game.masked_word}")
        wrong = ", ".join(
            sorted(letter.upper() for letter in game.incorrect_letters)
        ) or "none"
        output_fn(f"Incorrect: {wrong}  |  Attempts left: {game.remaining_attempts}")
        value = input_fn("Guess a letter: ").strip()
        if value == "?":
            try:
                letter = game.reveal_hint(difficulty.hint_limit)
                output_fn(f"Hint: {entry.hint} (revealed {letter.upper()})")
            except HintUnavailableError as error:
                output_fn(str(error))
            continue
        try:
            correct = game.guess(value)
        except (InvalidGuessError, RepeatedGuessError) as error:
            output_fn(str(error))
            continue
        output_fn("Good guess." if correct else "Not in the word.")

    output_fn(HANGMAN_STAGES[game.incorrect_guesses])
    won = game.status is GameStatus.WON
    score = score_for_status(
        difficulty, game.incorrect_guesses, game.hints_used, game.status
    )
    output_fn(
        f"{'You win!' if won else 'Round over.'} "
        f"The word was {entry.word.upper()}."
    )
    output_fn(f"Score: {score}\n")

    player.record_game(won, score)
    storage.save_player(player)
    storage.record_game(
        {
            "username": player.username,
            "word": entry.word,
            "category": entry.category,
            "difficulty": difficulty.value,
            "won": won,
            "score": score,
            "incorrect_guesses": game.incorrect_guesses,
            "hints_used": game.hints_used,
            "played_at": datetime.now(timezone.utc).isoformat(),
        }
    )


def run_console(
    data_dir: str | Path = "data",
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
    word_bank: WordBank | None = None,
) -> None:
    """Run the interactive application. Input and output are injectable for tests."""
    storage = JsonStorage(data_dir)
    bank = word_bank or WordBank()
    output_fn("=" * 44)
    output_fn("             HANGMAN PRO")
    output_fn("=" * 44)
    username = _read_username(input_fn, output_fn)
    player = storage.get_player(username) or Player(username)

    while True:
        output_fn("\nMAIN MENU")
        output_fn("1. Play a round  2. Player stats  3. Top 10  4. Quit")
        choice = input_fn("Select: ").strip()
        if choice == "1":
            while True:
                _play_round(player, storage, bank, input_fn, output_fn)
                answer = input_fn("Play another round? (y/n): ").strip().lower()
                if answer not in {"y", "yes"}:
                    break
        elif choice == "2":
            _show_stats(player, output_fn)
        elif choice == "3":
            _show_leaderboard(storage, output_fn)
        elif choice == "4":
            output_fn(f"Thanks for playing, {player.username}!")
            return
        else:
            output_fn("Select 1, 2, 3, or 4.")