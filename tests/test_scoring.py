"""Tests for difficulty-aware score calculation."""

import unittest

from hangman_pro.game import GameStatus
from hangman_pro.scoring import calculate_score, score_for_status


class ScoringTests(unittest.TestCase):
    def test_score_rewards_difficulty_and_remaining_attempts(self) -> None:
        self.assertEqual(
            calculate_score("easy", incorrect_guesses=2, hints_used=1), 140
        )
        self.assertEqual(calculate_score("hard", incorrect_guesses=0), 340)

    def test_hints_reduce_score_and_loss_scores_zero(self) -> None:
        without_hint = calculate_score("medium", incorrect_guesses=0)
        with_hint = calculate_score("medium", incorrect_guesses=0, hints_used=1)

        self.assertEqual(without_hint - with_hint, 20)
        self.assertEqual(calculate_score("hard", 6, won=False), 0)

    def test_invalid_counts_and_active_games_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            calculate_score("easy", incorrect_guesses=-1)
        with self.assertRaises(ValueError):
            score_for_status("easy", 0, 0, GameStatus.ACTIVE)


if __name__ == "__main__":
    unittest.main()