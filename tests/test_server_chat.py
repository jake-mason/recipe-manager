"""Tests for server/routers/chat.py — the recipe scratchpad.

The Anthropic client is faked entirely (via server.routers.chat._get_client)
so no test makes a real API call or spends real tokens.
"""

from fastapi.testclient import TestClient

from server.main import app
from server import chat_store

client = TestClient(app)


class FakeDelta:
    def __init__(self, type_, text=None):
        self.type = type_
        self.text = text


class FakeEvent:
    def __init__(self, type_, delta=None):
        self.type = type_
        self.delta = delta


class FakeTextBlock:
    type = "text"

    def __init__(self, text):
        self.text = text

    def model_dump(self):
        return {"type": "text", "text": self.text}


class FakeToolUseBlock:
    type = "tool_use"

    def __init__(self, block_id, name, input_):
        self.id = block_id
        self.name = name
        self.input = input_

    def model_dump(self):
        return {"type": "tool_use", "id": self.id, "name": self.name, "input": self.input}


class FakeMessage:
    def __init__(self, content):
        self.content = content


class FakeStream:
    def __init__(self, events, final_message):
        self._events = events
        self._final_message = final_message

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return False

    async def __aiter__(self):
        for event in self._events:
            yield event

    async def get_final_message(self):
        return self._final_message


class FakeMessagesAPI:
    def __init__(self, stream_obj):
        self._stream_obj = stream_obj
        self.last_call_kwargs = None

    def stream(self, **kwargs):
        self.last_call_kwargs = kwargs
        return self._stream_obj


class FakeAsyncAnthropic:
    def __init__(self, stream_obj):
        self.messages = FakeMessagesAPI(stream_obj)


DRAFT_INPUT = {
    "recipe_name_slug": "garlic-soup",
    "title": "Garlic Soup",
    "servings": "4",
    "prep_time": "",
    "cook_time": "",
    "cuisine": "",
    "tags": [],
    "ingredients": [
        {"name": "Garlic", "quantity": "2 cloves", "prep_note": "", "section": "", "optional": False},
    ],
    "steps": "1. Simmer garlic in broth.",
}


def _fake_client_with_tool_call():
    events = [
        FakeEvent("content_block_delta", FakeDelta("text_delta", "Sure, ")),
        FakeEvent("content_block_delta", FakeDelta("text_delta", "added garlic.")),
    ]
    final_message = FakeMessage([
        FakeTextBlock("Sure, added garlic."),
        FakeToolUseBlock("tool-1", "update_draft_recipe", DRAFT_INPUT),
    ])
    return FakeAsyncAnthropic(FakeStream(events, final_message))


class TestChatSessions:
    def test_create_empty_session(self, web_data_dir):
        resp = client.post("/api/chat/sessions", json={})
        assert resp.status_code == 200
        body = resp.json()
        assert body["draft"]["ingredients"] == []
        assert body["messages"] == []

    def test_create_seeded_session(self, web_data_dir):
        resp = client.post("/api/chat/sessions", json={"seed_slug": "tuscan-chicken"})
        assert resp.status_code == 200
        draft = resp.json()["draft"]
        assert draft["title"] == "Tuscan Chicken"
        assert len(draft["ingredients"]) == 2

    def test_create_seeded_session_unknown_slug_404s(self, web_data_dir):
        resp = client.post("/api/chat/sessions", json={"seed_slug": "does-not-exist"})
        assert resp.status_code == 404

    def test_get_unknown_session_404s(self, web_data_dir):
        resp = client.get("/api/chat/sessions/nonexistent")
        assert resp.status_code == 404

    def test_discard_session(self, web_data_dir):
        session_id = client.post("/api/chat/sessions", json={}).json()["session_id"]
        resp = client.delete(f"/api/chat/sessions/{session_id}")
        assert resp.status_code == 200
        assert client.get(f"/api/chat/sessions/{session_id}").status_code == 404


class TestChatMessage:
    def test_streams_text_and_updates_draft(self, web_data_dir, monkeypatch):
        monkeypatch.setattr("server.routers.chat._get_client", _fake_client_with_tool_call)
        session_id = client.post("/api/chat/sessions", json={}).json()["session_id"]

        resp = client.post(f"/api/chat/sessions/{session_id}/message", json={"message": "add garlic"})
        assert resp.status_code == 200
        assert "Sure, " in resp.text
        assert "added garlic." in resp.text
        assert '"type": "draft"' in resp.text or '"type":"draft"' in resp.text

        session = client.get(f"/api/chat/sessions/{session_id}").json()
        assert session["draft"]["title"] == "Garlic Soup"

    def test_persists_synthetic_tool_result_for_next_turn(self, web_data_dir, monkeypatch):
        monkeypatch.setattr("server.routers.chat._get_client", _fake_client_with_tool_call)
        session_id = client.post("/api/chat/sessions", json={}).json()["session_id"]
        client.post(f"/api/chat/sessions/{session_id}/message", json={"message": "add garlic"})

        session = chat_store.load_session(session_id)
        # user turn, assistant turn (with tool_use), synthetic tool_result turn
        assert len(session["messages"]) == 3
        assert session["messages"][-1]["role"] == "user"
        assert session["messages"][-1]["content"][0]["type"] == "tool_result"
        assert session["messages"][-1]["content"][0]["tool_use_id"] == "tool-1"

    def test_unknown_session_404s(self, web_data_dir):
        resp = client.post("/api/chat/sessions/nonexistent/message", json={"message": "hi"})
        assert resp.status_code == 404

    def test_missing_api_key_returns_400(self, web_data_dir, monkeypatch):
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        session_id = client.post("/api/chat/sessions", json={}).json()["session_id"]
        resp = client.post(f"/api/chat/sessions/{session_id}/message", json={"message": "hi"})
        assert resp.status_code == 400


class TestPublish:
    def test_publish_new_recipe(self, web_data_dir):
        session_id = client.post("/api/chat/sessions", json={}).json()["session_id"]
        session = chat_store.load_session(session_id)
        session["draft"] = dict(DRAFT_INPUT)
        chat_store.save_session(session)

        resp = client.post(f"/api/chat/sessions/{session_id}/publish", json={})
        assert resp.status_code == 200
        assert resp.json()["slug"] == "garlic-soup"
        assert (web_data_dir / "garlic-soup" / "ingredients.json").exists()
        assert (web_data_dir / "garlic-soup" / "steps.md").exists()

    def test_publish_collision_returns_409_with_suggestions(self, web_data_dir):
        session_id = client.post("/api/chat/sessions", json={}).json()["session_id"]
        session = chat_store.load_session(session_id)
        session["draft"] = {**DRAFT_INPUT, "recipe_name_slug": "tuscan-chicken"}
        chat_store.save_session(session)

        resp = client.post(f"/api/chat/sessions/{session_id}/publish", json={})
        assert resp.status_code == 409
        detail = resp.json()["detail"]
        assert detail["conflict_slug"] == "tuscan-chicken"
        assert "tuscan-chicken-2" in detail["suggestions"]

    def test_publish_overwrite_allows_collision(self, web_data_dir):
        session_id = client.post("/api/chat/sessions", json={"seed_slug": "tuscan-chicken"}).json()["session_id"]
        resp = client.post(f"/api/chat/sessions/{session_id}/publish", json={"overwrite": True})
        assert resp.status_code == 200
        assert resp.json()["slug"] == "tuscan-chicken"

    def test_publish_unknown_session_404s(self, web_data_dir):
        resp = client.post("/api/chat/sessions/nonexistent/publish", json={})
        assert resp.status_code == 404

    def test_publish_explicit_slug_overrides_draft_slug(self, web_data_dir):
        session_id = client.post("/api/chat/sessions", json={}).json()["session_id"]
        session = chat_store.load_session(session_id)
        session["draft"] = dict(DRAFT_INPUT)
        chat_store.save_session(session)

        resp = client.post(f"/api/chat/sessions/{session_id}/publish", json={"slug": "my custom name"})
        assert resp.status_code == 200
        assert resp.json()["slug"] == "my-custom-name"
