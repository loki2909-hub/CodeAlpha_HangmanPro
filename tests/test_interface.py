"""Tests for console selection and end-to-end application flow."""

import random
import tempfile
import unittest

from hangman_pro.interface import choose_category, choose_difficulty, run_console
from hangman_pro.storage import JsonStorage
from hangman_pro.word_bank import Difficulty, WordBank, WordEntry


class ConsoleInterfaceTests(unittest.TestCase):
    def test_difficulty_selection_retries_invalid_input(self) -> None:
        answers = iter(("expert", "MEDIUM"))
        messages: list[str] = []

        selected = choose_difficulty(lambda _prompt: next(answers), messages.append)

        self.assertIs(selected, Difficulty.MEDIUM)
        self.assertEqual(len(messages), 1)

    def test_category_selection_validates_number(self) -> None:
        answers = iter(("9", "2"))
        messages: list[str] = []

        selected = choose_category(
            ["Animals", "Food"], lambda _prompt: next(answers), messages.append
        )

        self.assertEqual(selected, "Food")
        self.assertIn("Choose one", messages[-1])

    def test_full_console_game_saves_player_scores_and_history(self) -> None:
        with tempfile.TemporaryDirectory() as data_directory:
            answers = iter(("Ada", "1", "easy", "1", "a", "n", "4"))
            messages: list[str] = []
            bank = WordBank(
                (WordEntry("a", "Test", "A test clue.", Difficulty.EASY),),
                random.Random(1),
            )

            run_console(
                data_directory,
                lambda _prompt: next(answers),
                messages.append,
                bank,
            )

            storage = JsonStorage(data_directory)
            player = storage.get_player("Ada")
            self.assertIsNotNone(player)
            self.assertEqual(player.wins, 1)
            self.assertEqual(len(storage.load_game_history()), 1)
            self.assertEqual(len(storage.load_scores()), 1)
            self.assertTrue(any("You win!" in message for message in messages))


if __name__ == "__main__":
    unittest.main()