"""Tests for player lifetime statistics."""

import unittest

from hangman_pro.player import Player


class PlayerTests(unittest.TestCase):
    def test_record_game_updates_results_score_and_streaks(self) -> None:
        player = Player("Ada")
        player.record_game(won=True, score=175)
        player.record_game(won=True, score=200)
        player.record_game(won=False)

        self.assertEqual(player.games_played, 3)
        self.assertEqual((player.wins, player.losses), (2, 1))
        self.assertEqual(player.win_percentage, 66.7)
        self.assertEqual(player.best_score, 200)
        self.assertEqual(player.current_streak, 0)
        self.assertEqual(player.best_streak, 2)

    def test_player_round_trips_through_dictionary(self) -> None:
        player = Player("  Lin  ")
        player.record_game(won=True, score=100)

        self.assertEqual(Player.from_dict(player.to_dict()), player)
        self.assertEqual(player.username, "Lin")

    def test_invalid_player_data_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            Player(" ")
        with self.assertRaises(ValueError):
            Player("Ada", games_played=1, wins=1, losses=1)
        with self.assertRaises(ValueError):
            Player("Ada").record_game(won=True, score=-1)


if __name__ == "__main__":
    unittest.main()