"""Tests for Hangman round rules and input validation."""

import unittest

from hangman_pro.game import (
    GameStatus,
    HangmanGame,
    HintUnavailableError,
    InvalidGuessError,
    RepeatedGuessError,
)


class HangmanGameTests(unittest.TestCase):
    def test_correct_guess_reveals_every_occurrence(self) -> None:
        game = HangmanGame("apple")

        self.assertTrue(game.guess("p"))
        self.assertEqual(game.masked_word, "_ p p _ _")
        self.assertEqual(game.remaining_attempts, 6)

    def test_incorrect_guess_consumes_one_attempt(self) -> None:
        game = HangmanGame("apple")

        self.assertFalse(game.guess("z"))
        self.assertEqual(game.incorrect_guesses, 1)
        self.assertEqual(game.remaining_attempts, 5)

    def test_win_occurs_when_all_letters_are_guessed(self) -> None:
        game = HangmanGame("bee")

        game.guess("b")
        game.guess("e")

        self.assertIs(game.status, GameStatus.WON)
        self.assertEqual(game.masked_word, "b e e")

    def test_loss_occurs_after_six_incorrect_guesses(self) -> None:
        game = HangmanGame("apple")
        for letter in "zqxvjk":
            self.assertFalse(game.guess(letter))

        self.assertIs(game.status, GameStatus.LOST)
        self.assertEqual(game.remaining_attempts, 0)
        with self.assertRaises(RuntimeError):
            game.guess("b")

    def test_repeated_guess_is_rejected_without_penalty(self) -> None:
        game = HangmanGame("apple")
        game.guess("z")

        with self.assertRaises(RepeatedGuessError):
            game.guess("Z")

        self.assertEqual(game.incorrect_guesses, 1)

    def test_invalid_guesses_are_rejected(self) -> None:
        for value in ("", "ab", "1", "é", "  "):
            with self.subTest(value=value), self.assertRaises(InvalidGuessError):
                HangmanGame("apple").guess(value)

    def test_hint_reveals_letter_and_enforces_limit(self) -> None:
        game = HangmanGame("apple")

        self.assertEqual(game.reveal_hint(1), "a")
        self.assertEqual(game.masked_word, "a _ _ _ _")
        self.assertEqual(game.hints_used, 1)
        with self.assertRaises(HintUnavailableError):
            game.reveal_hint(1)


if __name__ == "__main__":
    unittest.main()