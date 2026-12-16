"""Tests for categorized word selection and difficulty parsing."""

import random
import unittest

from hangman_pro.word_bank import (
    Difficulty,
    WORD_ENTRIES,
    WordBank,
    WordEntry,
    parse_difficulty,
)


class WordBankTests(unittest.TestCase):
    def test_bank_has_at_least_five_predefined_words(self) -> None:
        self.assertGreaterEqual(len(WORD_ENTRIES), 5)

    def test_random_selection_obeys_difficulty(self) -> None:
        bank = WordBank(rng=random.Random(7))

        for difficulty in Difficulty:
            with self.subTest(difficulty=difficulty):
                self.assertEqual(bank.choose_word(difficulty).difficulty, difficulty)

    def test_category_selection_is_case_insensitive(self) -> None:
        entries = (
            WordEntry("apple", "Food", "Fruit", Difficulty.EASY),
            WordEntry("tiger", "Animals", "Cat", Difficulty.EASY),
        )
        bank = WordBank(entries, random.Random(1))

        self.assertEqual(bank.choose_word("easy", "food").word, "apple")
        self.assertEqual(bank.categories("easy"), ["Animals", "Food"])

    def test_unknown_category_and_difficulty_are_rejected(self) -> None:
        bank = WordBank()

        with self.assertRaises(ValueError):
            bank.choose_word("easy", "not a category")
        with self.assertRaises(ValueError):
            parse_difficulty("expert")


if __name__ == "__main__":
    unittest.main()