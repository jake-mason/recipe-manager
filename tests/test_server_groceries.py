"""Tests for server/routers/groceries.py — mocks the osascript boundary entirely,
never touches a real Reminders list."""

import json
from unittest.mock import patch

from fastapi.testclient import TestClient

from server.main import app
from groceries.reminders import Reminder

client = TestClient(app)


class TestGroceriesList:
    def test_returns_live_reminders(self, web_data_dir):
        fake = [
            Reminder(id="1", name="Milk (1 gal)", body="Groceries", completed=False),
            Reminder(id="2", name="Eggs (12)", body="", completed=True),
        ]
        with patch("server.routers.groceries.list_reminders", return_value=fake):
            resp = client.get("/api/groceries/list")
        assert resp.status_code == 200
        assert resp.json() == [
            {"id": "1", "name": "Milk (1 gal)", "body": "Groceries", "completed": False},
            {"id": "2", "name": "Eggs (12)", "body": "", "completed": True},
        ]

    def test_osascript_failure_returns_502(self, web_data_dir):
        with patch("server.routers.groceries.list_reminders", side_effect=RuntimeError("boom")):
            resp = client.get("/api/groceries/list")
        assert resp.status_code == 502


class TestGroceriesPush:
    def test_push_single_recipe(self, web_data_dir):
        with patch("server.routers.groceries.add_to_reminders", return_value=2) as mock_add:
            resp = client.post("/api/groceries/push", json={"slugs": ["tuscan-chicken"]})
        assert resp.status_code == 200
        body = resp.json()
        assert body["added"] == 2
        assert body["skipped"] == 0
        assert "Chicken breast (1 lb)" in body["items"]
        mock_add.assert_called_once()

    def test_push_applies_scale(self, web_data_dir):
        with patch("server.routers.groceries.add_to_reminders", return_value=2) as mock_add:
            resp = client.post("/api/groceries/push", json={"slugs": ["tuscan-chicken"], "scale": 2})
        assert resp.status_code == 200
        items = mock_add.call_args[0][0]
        names = [i.name for i in items]
        assert "Garlic (6 cloves)" in names

    def test_push_missing_recipe_returns_404(self, web_data_dir):
        resp = client.post("/api/groceries/push", json={"slugs": ["nonexistent"]})
        assert resp.status_code == 404

    def test_push_multiple_recipes_aggregates(self, web_data_dir):
        second = web_data_dir / "soup"
        second.mkdir()
        (second / "ingredients.json").write_text(
            json.dumps([{"name": "Garlic", "quantity": "1 clove", "prep_note": "", "section": "", "optional": False}]),
            encoding="utf-8",
        )
        with patch("server.routers.groceries.add_to_reminders", return_value=3) as mock_add:
            resp = client.post("/api/groceries/push", json={"slugs": ["tuscan-chicken", "soup"]})
        assert resp.status_code == 200
        mock_add.assert_called_once()

    def test_push_requires_at_least_one_slug(self, web_data_dir):
        resp = client.post("/api/groceries/push", json={"slugs": []})
        assert resp.status_code == 400

    def test_push_osascript_failure_returns_502(self, web_data_dir):
        with patch("server.routers.groceries.add_to_reminders", side_effect=RuntimeError("no automation permission")):
            resp = client.post("/api/groceries/push", json={"slugs": ["tuscan-chicken"]})
        assert resp.status_code == 502


class TestReminderMutations:
    def test_complete_reminder(self, web_data_dir):
        with patch("server.routers.groceries.complete_reminder") as mock_complete:
            resp = client.post("/api/groceries/complete", json={"id": "abc-123", "completed": True})
        assert resp.status_code == 200
        mock_complete.assert_called_once_with("abc-123", completed=True, list_name="Groceries")

    def test_uncomplete_reminder(self, web_data_dir):
        with patch("server.routers.groceries.complete_reminder") as mock_complete:
            resp = client.post("/api/groceries/complete", json={"id": "abc-123", "completed": False})
        assert resp.status_code == 200
        mock_complete.assert_called_once_with("abc-123", completed=False, list_name="Groceries")

    def test_complete_unknown_id_returns_404(self, web_data_dir):
        with patch("server.routers.groceries.complete_reminder", side_effect=RuntimeError("not found")):
            resp = client.post("/api/groceries/complete", json={"id": "missing", "completed": True})
        assert resp.status_code == 404

    def test_complete_handles_ids_with_slashes_and_scheme(self, web_data_dir):
        # Real macOS reminder ids can look like "x-apple-reminder://<uuid>" —
        # this must travel intact through JSON, never through a URL path.
        tricky_id = "x-apple-reminder://FCFE8275-F3A5-4E27-B64C-E0A7F3AE4671"
        with patch("server.routers.groceries.complete_reminder") as mock_complete:
            resp = client.post("/api/groceries/complete", json={"id": tricky_id, "completed": True})
        assert resp.status_code == 200
        mock_complete.assert_called_once_with(tricky_id, completed=True, list_name="Groceries")

    def test_delete_reminder(self, web_data_dir):
        with patch("server.routers.groceries.delete_reminder") as mock_delete:
            resp = client.post("/api/groceries/remove", json={"id": "abc-123"})
        assert resp.status_code == 200
        mock_delete.assert_called_once_with("abc-123", list_name="Groceries")

    def test_delete_unknown_id_returns_404(self, web_data_dir):
        with patch("server.routers.groceries.delete_reminder", side_effect=RuntimeError("not found")):
            resp = client.post("/api/groceries/remove", json={"id": "missing"})
        assert resp.status_code == 404

    def test_delete_handles_ids_with_slashes_and_scheme(self, web_data_dir):
        tricky_id = "x-apple-reminder://FCFE8275-F3A5-4E27-B64C-E0A7F3AE4671"
        with patch("server.routers.groceries.delete_reminder") as mock_delete:
            resp = client.post("/api/groceries/remove", json={"id": tricky_id})
        assert resp.status_code == 200
        mock_delete.assert_called_once_with(tricky_id, list_name="Groceries")


class TestAdHoc:
    def test_add_ad_hoc_item(self, web_data_dir):
        with patch("server.routers.groceries.add_ad_hoc_item", return_value="new-id") as mock_add:
            resp = client.post("/api/groceries/adhoc", json={"name": "Paper towels"})
        assert resp.status_code == 200
        assert resp.json() == {"id": "new-id"}
        mock_add.assert_called_once_with("Paper towels", note="", list_name="Groceries")
