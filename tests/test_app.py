"""Tests for Flask web frontend routes and helpers.

All agent calls are mocked — no LLM or API calls during test runs.
Tests target the HTTP routes, SSE streaming behavior, and helper functions.
"""
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app import (
    _SENTINEL,
    _create_session,
    _event_to_sse,
    _get_session,
    _MAX_SESSIONS,
    _sessions,
    _tool_label,
    app,
)


@pytest.fixture
def client():
    """Flask test client with a fresh session store each time."""
    _sessions.clear()
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


# ── TestIndex ──────────────────────────────────────────────────────────────


class TestIndex:
    def test_returns_200_with_html(self, client):
        resp = client.get("/")
        assert resp.status_code == 200
        assert b"Publication Agent" in resp.data


# ── TestCreateSession ──────────────────────────────────────────────────────


class TestCreateSession:
    def test_returns_201(self, client):
        resp = client.post("/api/sessions")
        assert resp.status_code == 201

    def test_returns_session_id(self, client):
        resp = client.post("/api/sessions")
        data = resp.get_json()
        assert "session_id" in data
        assert isinstance(data["session_id"], str)
        assert len(data["session_id"]) > 0

    def test_stores_session(self, client):
        resp = client.post("/api/sessions")
        sid = resp.get_json()["session_id"]
        assert sid in _sessions
        assert _sessions[sid]["out_path"] is None
        assert _sessions[sid]["history"] == []

    def test_evicts_oldest_when_cap_reached(self, client):
        # Fill to capacity
        first_ids = []
        for _ in range(_MAX_SESSIONS):
            resp = client.post("/api/sessions")
            first_ids.append(resp.get_json()["session_id"])

        assert len(_sessions) == _MAX_SESSIONS
        oldest = first_ids[0]
        assert oldest in _sessions

        # One more should evict the oldest
        client.post("/api/sessions")
        assert oldest not in _sessions
        assert len(_sessions) == _MAX_SESSIONS


# ── TestChatSSE ────────────────────────────────────────────────────────────


class TestChatSSE:
    def test_returns_404_for_unknown_session(self, client):
        resp = client.get("/api/sessions/nonexistent/chat?message=hi")
        assert resp.status_code == 404

    def test_returns_400_for_missing_message(self, client):
        sid = client.post("/api/sessions").get_json()["session_id"]
        resp = client.get(f"/api/sessions/{sid}/chat")
        assert resp.status_code == 400

    def test_returns_400_for_empty_message(self, client):
        sid = client.post("/api/sessions").get_json()["session_id"]
        resp = client.get(f"/api/sessions/{sid}/chat?message=")
        assert resp.status_code == 400

    def test_returns_event_stream_content_type(self, client):
        sid = client.post("/api/sessions").get_json()["session_id"]

        def fake_run(session_id, message, event_queue):
            event_queue.put(_SENTINEL)

        with patch("app.threading.Thread") as MockThread:
            instance = MagicMock()
            instance.start = lambda: fake_run(
                sid, "test", MockThread.call_args[1]["args"][2]
            )
            MockThread.return_value = instance

            resp = client.get(f"/api/sessions/{sid}/chat?message=hello")
            assert "text/event-stream" in resp.content_type

    def test_streams_events_from_agent(self, client):
        sid = client.post("/api/sessions").get_json()["session_id"]

        def fake_run(session_id, message, event_queue):
            event_queue.put({"type": "thinking", "phase": "draft"})
            event_queue.put({
                "type": "tool_call",
                "name": "search_web",
                "display_inputs": {"query": "Portland"},
            })
            event_queue.put({"type": "done", "path": "/tmp/test.html"})
            event_queue.put(_SENTINEL)

        with patch("app._run_agent_in_thread", side_effect=fake_run):
            resp = client.get(f"/api/sessions/{sid}/chat?message=hello")
            text = resp.data.decode()
            assert "event: thinking" in text
            assert "event: tool_call" in text
            assert "event: done" in text


# ── TestPreview ────────────────────────────────────────────────────────────


class TestPreview:
    def test_returns_404_for_unknown_session(self, client):
        resp = client.get("/api/sessions/nonexistent/preview")
        assert resp.status_code == 404

    def test_returns_204_when_no_html_generated(self, client):
        sid = client.post("/api/sessions").get_json()["session_id"]
        resp = client.get(f"/api/sessions/{sid}/preview")
        assert resp.status_code == 204

    def test_returns_html_when_file_exists(self, client, tmp_path):
        sid = client.post("/api/sessions").get_json()["session_id"]
        html_file = tmp_path / "test.html"
        html_file.write_text("<html><body>Hello</body></html>")
        _sessions[sid]["out_path"] = html_file

        resp = client.get(f"/api/sessions/{sid}/preview")
        assert resp.status_code == 200
        assert b"Hello" in resp.data


# ── TestHelpers ────────────────────────────────────────────────────────────


class TestToolLabel:
    def test_search_web(self):
        label = _tool_label("search_web", {"query": "Portland attractions"})
        assert "Searching web" in label
        assert "Portland attractions" in label

    def test_search_images(self):
        label = _tool_label("search_images", {"query": "sunset beach"})
        assert "Finding images" in label
        assert "sunset beach" in label

    def test_read_html(self):
        label = _tool_label("read_html", {})
        assert "Reading" in label

    def test_write_html(self):
        label = _tool_label("write_html", {"content": "x" * 1000})
        assert "Writing HTML" in label
        assert "1,000" in label

    def test_write_html_uses_content_length_field_over_truncated_content(self):
        """When _content_length is present, use it instead of len(content)."""
        label = _tool_label("write_html", {
            "content": "x" * 80 + "...",  # truncated display (83 chars)
            "_content_length": 15000,
        })
        assert "15,000" in label

    def test_unknown_tool(self):
        label = _tool_label("unknown_tool", {})
        assert label == "unknown_tool"


class TestEventToSse:
    def test_thinking_event(self):
        result = _event_to_sse({"type": "thinking", "phase": "draft"})
        assert result is not None
        assert "event: thinking" in result
        assert '"phase"' in result

    def test_tool_call_event(self):
        result = _event_to_sse({
            "type": "tool_call",
            "name": "search_web",
            "display_inputs": {"query": "test"},
        })
        assert result is not None
        assert "event: tool_call" in result

    def test_done_event(self):
        result = _event_to_sse({"type": "done", "path": "/tmp/out.html"})
        assert result is not None
        assert "event: done" in result

    def test_review_start_event(self):
        result = _event_to_sse({"type": "review_start"})
        assert result is not None
        assert "event: review_start" in result

    def test_post_process_event(self):
        result = _event_to_sse({"type": "post_process", "message": "embedding..."})
        assert result is not None
        assert "event: post_process" in result

    def test_html_ready_event(self):
        result = _event_to_sse({"type": "html_ready", "path": "/tmp/out.html"})
        assert result is not None
        assert "event: html_ready" in result

    def test_error_event(self):
        result = _event_to_sse({"type": "error", "message": "oops"})
        assert result is not None
        assert "event: error" in result

    def test_warn_event(self):
        result = _event_to_sse({"type": "warn", "message": "careful"})
        assert result is not None
        assert "event: warn" in result

    def test_unknown_event_returns_none(self):
        result = _event_to_sse({"type": "tool_result_preview"})
        assert result is None
