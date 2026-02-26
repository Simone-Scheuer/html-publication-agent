"""Flask web frontend for the HTML publication agent.

Split-panel UI: chat panel on the left with real-time SSE streaming of
tool-call progress; iframe preview on the right that refreshes when HTML
is ready. Each browser session has its own in-memory state tracking the
current output file path, enabling iterative refinement.

Routes:
    GET  /                              → serve the split-panel UI
    POST /api/sessions                  → create a new session
    GET  /api/sessions/<id>/chat        → SSE stream (?message= query param)
    GET  /api/sessions/<id>/preview     → serve current HTML or 204 if not ready

Sessions are in-memory only (no database). A cap of 20 sessions evicts
the oldest when exceeded.
"""
import json
import queue
import threading
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Iterator

from dotenv import load_dotenv
from flask import Flask, Response, jsonify, render_template, request, send_file

from agent.orchestrator import run

load_dotenv()

app = Flask(__name__)

# ---------------------------------------------------------------------------
# Session store
# ---------------------------------------------------------------------------

_MAX_SESSIONS = 20
_sessions: OrderedDict[str, dict] = OrderedDict()

_SENTINEL = object()  # signals the SSE generator to stop


def _create_session() -> str:
    """Create a new session and return its ID. Evicts oldest if cap reached."""
    if len(_sessions) >= _MAX_SESSIONS:
        _sessions.popitem(last=False)
    session_id = str(uuid.uuid4())
    _sessions[session_id] = {"out_path": None, "history": []}
    return session_id


def _get_session(session_id: str) -> dict | None:
    return _sessions.get(session_id)


# ---------------------------------------------------------------------------
# SSE helpers
# ---------------------------------------------------------------------------

def _sse_line(event_type: str, data: str) -> str:
    return f"event: {event_type}\ndata: {data}\n\n"


def _tool_label(name: str, inputs: dict) -> str:
    if name == "search_web":
        return f"Searching web: {inputs.get('query', '')}"
    if name == "search_images":
        return f"Finding images: {inputs.get('query', '')}"
    if name == "read_html":
        return "Reading current publication..."
    if name == "write_html":
        chars = inputs.get("_content_length", len(inputs.get("content", "")))
        return f"Writing HTML ({chars:,} chars)..."
    return name


def _event_to_sse(event: dict) -> str | None:
    """Convert an agent event dict to an SSE string, or None to skip it."""
    t = event.get("type")
    if t == "thinking":
        return _sse_line("thinking", json.dumps({"phase": event.get("phase")}))
    if t == "tool_call":
        label = _tool_label(event.get("name", ""), event.get("display_inputs", {}))
        return _sse_line("tool_call", json.dumps({"name": event.get("name"), "label": label}))
    if t == "review_start":
        return _sse_line("review_start", "{}")
    if t == "post_process":
        return _sse_line("post_process", json.dumps({"message": event.get("message")}))
    if t == "html_ready":
        return _sse_line("html_ready", json.dumps({"path": event.get("path")}))
    if t == "warn":
        return _sse_line("warn", json.dumps({"message": event.get("message")}))
    if t == "done":
        return _sse_line("done", json.dumps({"path": event.get("path")}))
    if t == "error":
        return _sse_line("error", json.dumps({"message": event.get("message")}))
    return None  # tool_result_preview and others are not forwarded


def _sse_generator(event_queue: queue.Queue) -> Iterator[str]:
    """Yield SSE strings from the queue until the sentinel is received."""
    while True:
        event = event_queue.get()
        if event is _SENTINEL:
            break
        sse = _event_to_sse(event)
        if sse:
            yield sse


# ---------------------------------------------------------------------------
# Background agent runner
# ---------------------------------------------------------------------------

def _run_agent_in_thread(
    session_id: str,
    message: str,
    event_queue: queue.Queue,
) -> None:
    """Run the agent in a background thread, pushing events to the SSE queue.

    Always pushes _SENTINEL when done so the SSE generator terminates.
    """
    session = _get_session(session_id)
    if session is None:
        event_queue.put({"type": "error", "message": "Session not found"})
        event_queue.put(_SENTINEL)
        return

    session["history"].append(message)
    out_path: Path | None = session.get("out_path")

    try:
        result_path = run(
            prompt=message,
            review=True,
            on_event=event_queue.put,
            out_path=out_path,
        )
        session["out_path"] = Path(result_path)
    except Exception as exc:
        event_queue.put({"type": "error", "message": str(exc)})
    finally:
        event_queue.put(_SENTINEL)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def index() -> str:
    return render_template("index.html")


@app.route("/api/sessions", methods=["POST"])
def create_session() -> Response:
    """Create a new publication session.

    Returns:
        201 JSON: {"session_id": "<uuid>"}
    """
    session_id = _create_session()
    return jsonify({"session_id": session_id}), 201


@app.route("/api/sessions/<session_id>/chat")
def chat_sse(session_id: str) -> Response:
    """SSE endpoint — runs the agent and streams progress events.

    Query params:
        message (str): Publication request or refinement instruction.

    Returns text/event-stream. The agent runs in a daemon thread; events
    are streamed until the sentinel terminates the generator.
    """
    session = _get_session(session_id)
    if session is None:
        return jsonify({"error": "session not found"}), 404

    message = request.args.get("message", "").strip()
    if not message:
        return jsonify({"error": "message query param is required"}), 400

    event_queue: queue.Queue = queue.Queue()
    thread = threading.Thread(
        target=_run_agent_in_thread,
        args=(session_id, message, event_queue),
        daemon=True,
    )
    thread.start()

    return Response(
        _sse_generator(event_queue),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@app.route("/api/sessions/<session_id>/preview")
def preview(session_id: str) -> Response:
    """Serve the current generated HTML for this session.

    Returns:
        200 with HTML if the file exists.
        204 No Content if the file has not been generated yet.
        404 if the session does not exist.
    """
    session = _get_session(session_id)
    if session is None:
        return jsonify({"error": "session not found"}), 404

    out_path: Path | None = session.get("out_path")
    if out_path is None or not out_path.exists():
        return Response(status=204)

    return send_file(out_path, mimetype="text/html")


if __name__ == "__main__":
    app.run(debug=True, port=5000, use_reloader=False)
