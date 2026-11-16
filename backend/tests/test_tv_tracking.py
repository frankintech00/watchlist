"""TV saved-list and episode transition regressions; no external requests."""
import os
import unittest
from unittest.mock import AsyncMock, patch

os.environ.setdefault("TMDB_API_KEY", "test-only")

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.migrations import run_column_migrations
from app.models import User
from app.routers import tracking, tv_tracking


SHOW = {
    "name": "Test show", "first_air_date": "2020-01-01",
    "seasons": [{"season_number": 1, "episode_count": 2}],
    "last_episode_to_air": {"season_number": 1, "episode_number": 2},
}


class TVTrackingTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                                    poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.db.add_all([User(id=1, name="One"), User(id=2, name="Two")])
        self.db.commit()
        app = FastAPI()
        app.include_router(tv_tracking.router, prefix="/tracking")
        app.include_router(tracking.router, prefix="/tracking")
        app.dependency_overrides[get_db] = lambda: self.db
        self.client = TestClient(app)
        self.mock_show = patch.object(tv_tracking, "get_show", AsyncMock(return_value=SHOW))
        self.mock_show.start()
        self.addCleanup(self.mock_show.stop)
        self.path = "/tracking/shows/1396"

    def tearDown(self):
        self.client.close()
        self.db.close()
        self.engine.dispose()

    def save(self, **data):
        response = self.client.put(self.path + "?user_id=1", json=data)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def tick(self, episode, watched=True):
        response = self.client.post(self.path + "/episodes?user_id=1", json={"episodes": [
            {"season_number": 1, "episode_number": episode, "watched": watched},
        ]})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_saved_list_filters_badges_and_profile_isolation(self):
        self.save(status="want_to_watch", rating=4, comment="Later")
        self.client.put("/tracking/shows/999?user_id=1", json={"status": "watching"})
        self.client.put(self.path + "?user_id=2", json={"status": "watched"})
        result = self.client.get("/tracking/shows?user_id=1&status=want_to_watch")
        self.assertEqual(result.status_code, 200)
        self.assertEqual([(s["id"], s["status"], s["name"]) for s in result.json()],
                         [(1396, "want_to_watch", "Test show")])
        self.assertEqual(self.client.get("/tracking/ids?user_id=1").json()["tv"]["1396"], "want_to_watch")
        self.assertEqual(self.client.get(self.path + "?user_id=2").json()["status"], "watched")
        self.assertEqual(self.save(comment="Still later")["status"], "want_to_watch")
        for request in (
            self.client.put(self.path + "?user_id=1", json={"status": "invalid"}),
            self.client.get("/tracking/shows?user_id=1&status=invalid"),
        ):
            self.assertEqual(request.status_code, 422)

    def test_start_complete_and_resume_saved_show(self):
        self.save(status="want_to_watch", rating=4, comment="Keep")
        self.assertEqual(self.tick(1)["status"], "watching")
        self.assertEqual(self.tick(2)["status"], "watched")
        self.assertEqual(self.tick(2, False)["status"], "watching")
        for status in ("want_to_watch", "watching", "want_to_watch"):
            result = self.save(status=status)
            self.assertEqual((result["status"], result["watched_episodes"], result["rating"], result["comment"]),
                             (status, 1, 4, "Keep"))
        episodes = self.client.get(self.path + "/episodes?user_id=1").json()
        self.assertEqual([e["episode_number"] for e in episodes if e["watched"]], [1])

    def test_saved_status_survives_list_reads_and_startup_migrations(self):
        self.tick(1)
        self.tick(2)
        self.save(status="want_to_watch")
        run_column_migrations(self.engine)
        run_column_migrations(self.engine)
        self.db.expire_all()
        result = self.client.get("/tracking/shows?user_id=1").json()[0]
        self.assertEqual((result["status"], result["watched_episodes"]), ("want_to_watch", 2))

    def test_season_and_whole_show_actions_complete_saved_show(self):
        for action in ("season/1/mark-watched", "mark-all-watched"):
            self.save(status="want_to_watch")
            response = self.client.post(f"{self.path}/{action}?user_id=1")
            self.assertEqual(response.status_code, 200)
            self.assertEqual((response.json()["status"], response.json()["watched_episodes"]),
                             ("watched", 2))
            self.client.delete(self.path + "?user_id=1")

    def test_start_saved_show_when_metadata_unavailable(self):
        self.save(status="want_to_watch")
        with patch.object(tv_tracking, "get_show", AsyncMock(side_effect=HTTPException(503))):
            result = self.tick(1)
        self.assertEqual((result["status"], result["watched_episodes"]), ("watching", 1))


if __name__ == "__main__":
    unittest.main()
