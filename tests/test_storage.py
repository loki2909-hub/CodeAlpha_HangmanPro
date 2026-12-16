"""Tests for JSON persistence and recovery behavior."""

import json
import tempfile
import unittest
from pathlib import Path

from hangman_pro.player import Player
from hangman_pro.storage import JsonStorage


class JsonStorageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.data_path = Path(self.temporary_directory.name)
        self.storage = JsonStorage(self.data_path)

    def test_missing_data_files_are_created(self) -> None:
        for filename in JsonStorage.FILES.values():
            with self.subTest(filename=filename):
                self.assertTrue((self.data_path / filename).is_file())

    def test_player_and_game_records_persist(self) -> None:
        player = Player("Ada")
        player.record_game(won=True, score=160)
        self.storage.save_player(player)
        record = {"username": "Ada", "score": 160, "won": True}
        self.storage.record_game(record)

        reopened = JsonStorage(self.data_path)
        self.assertEqual(reopened.get_player("ada"), player)
        self.assertEqual(reopened.load_game_history(), [record])
        self.assertEqual(reopened.load_scores(), [record])

    def test_zero_point_loss_is_still_saved_in_score_ledger(self) -> None:
        record = {"username": "Ada", "score": 0, "won": False}

        self.storage.record_game(record)

        self.assertEqual(self.storage.load_scores(), [record])

    def test_saving_one_player_preserves_other_players(self) -> None:
        for username in ("Ada", "Lin"):
            player = Player(username)
            player.record_game(won=True, score=100)
            self.storage.save_player(player)

        self.assertEqual(len(self.storage.load_players()), 2)

    def test_corrupted_json_is_backed_up_and_replaced(self) -> None:
        players_file = self.data_path / JsonStorage.FILES["players"]
        players_file.write_text('{"Ada": ', encoding="utf-8")

        self.assertEqual(self.storage.load_players(), {})

        backups = list(self.data_path.glob("players.corrupt-*.json"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(encoding="utf-8"), '{"Ada": ')
        self.assertEqual(json.loads(players_file.read_text(encoding="utf-8")), {})

    def test_leaderboard_is_sorted_and_limited_to_top_ten(self) -> None:
        for index in range(12):
            player = Player(f"Player{index:02}")
            player.record_game(won=True, score=100 + index)
            self.storage.save_player(player)

        leaderboard = self.storage.get_leaderboard(10)

        self.assertEqual(len(leaderboard), 10)
        self.assertEqual(leaderboard[0]["username"], "Player11")
        self.assertEqual(leaderboard[-1]["username"], "Player02")
        saved_leaderboard = json.loads(
            (self.data_path / JsonStorage.FILES["leaderboard"]).read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(len(saved_leaderboard), 10)


if __name__ == "__main__":
    unittest.main()