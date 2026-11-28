"""show_progress with episodes ticked before they air."""
import os
import unittest

os.environ.setdefault("TMDB_API_KEY", "test")

from app.tmdb_client import show_progress  # noqa: E402

# Season 1 has 4 episodes; only 1 and 2 have aired.
SHOW = {
    "last_episode_to_air": {"season_number": 1, "episode_number": 2},
    "seasons": [{"season_number": 1, "episode_count": 4}, {"season_number": 2, "episode_count": 6}],
}


class ShowProgressTests(unittest.TestCase):
    def test_unaired_tick_does_not_hide_unwatched_aired_episode(self):
        progress = show_progress(SHOW, {(1, 1), (1, 3)})
        self.assertEqual(progress["watched_episodes"], 1)
        self.assertEqual(progress["next_episode"], {"season_number": 1, "episode_number": 2})

    def test_all_aired_watched_plus_early_ticks_is_caught_up(self):
        progress = show_progress(SHOW, {(1, 1), (1, 2), (1, 3), (1, 4), (2, 1)})
        self.assertEqual((progress["aired_episodes"], progress["watched_episodes"]), (2, 2))
        self.assertIsNone(progress["next_episode"])

    def test_continuous_numbering_still_completes(self):
        show = {
            "last_episode_to_air": {"season_number": 2, "episode_number": 14},
            "seasons": [{"season_number": 1, "episode_count": 12}, {"season_number": 2, "episode_count": 2}],
        }
        watched = {(1, e) for e in range(1, 13)} | {(2, 13), (2, 14)}
        progress = show_progress(show, watched)
        self.assertEqual(progress["watched_episodes"], 14)
        self.assertIsNone(progress["next_episode"])


if __name__ == "__main__":
    unittest.main()
