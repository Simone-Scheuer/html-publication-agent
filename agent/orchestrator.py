"""Orchestrator — main agentic loop for the HTML publication agent.

Uses the OpenAI SDK with GPT-4o.
Connects to the three MCP server functions: web search (Tavily),
image search (Pexels), and HTML file I/O.

The agent runs in two phases:
  1. Draft phase  — research + design + write first HTML draft
  2. Review phase — critique the draft against a quality checklist and rewrite

After both phases the final HTML has images embedded as base64 data URIs and is
written to a unique slug-derived output file.

Progress is reported via an optional ``on_event`` callback. When no callback is
provided (CLI usage), events are printed to stdout in the original format.

Usage (CLI):
    from agent.orchestrator import run
    output_path = run("Create a brochure for the City of Portland")

Usage (web):
    from agent.orchestrator import run
    output_path = run("Create a brochure for Portland", on_event=queue.put)
"""
import json
import os
import re
from pathlib import Path
from typing import Callable

from openai import OpenAI
from dotenv import load_dotenv

from mcp_servers.html_server.server import read_html_file, write_html_file, embed_images_as_base64, OUTPUT_PATH
from mcp_servers.image_server.server import search_images
from mcp_servers.search_server.server import web_search
from agent.prompts import SYSTEM_PROMPT, REVIEW_PROMPT

load_dotenv()

MODEL = "gpt-4o"

_OUTPUT_DIR = OUTPUT_PATH.parent

_STOP_WORDS = {
    "a", "an", "the", "and", "or", "of", "in", "on", "at", "to", "for",
    "from", "with", "about", "create", "make", "write", "build", "generate",
    "online", "brochure", "publication", "guide", "page", "website", "site",
    "featuring", "including",
    # archetype labels — describe the type, not the subject:
    "menu", "recipe", "article", "program", "portfolio", "homepage",
    "showcase", "directory", "catalog",
}

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_web",
            "description": (
                "Search the web for factual content to populate an HTML publication. "
                "Use targeted, specific queries to gather real names, facts, and descriptions."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Specific research query (e.g. 'Powell\\'s Books Portland history founded year')",
                    },
                    "max_results": {
                        "type": "integer",
                        "description": "Number of results to return (default 5, max 10)",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_images",
            "description": (
                "Search Pexels for high-quality images. Use descriptive, photographic queries "
                "that describe the visual you want, not just the subject."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Descriptive image query (e.g. 'Portland Oregon waterfront aerial dusk')",
                    },
                    "count": {
                        "type": "integer",
                        "description": "Number of images to return (default 5, max 15)",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_html",
            "description": (
                "Read the current output HTML file. "
                "Call this before updating an existing publication."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_html",
            "description": (
                "Write the complete HTML publication to the output file. "
                "Always pass the full document — this overwrites the existing file."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {
                        "type": "string",
                        "description": "Complete HTML document to write.",
                    }
                },
                "required": ["content"],
            },
        },
    },
]


# ---------------------------------------------------------------------------
# Event emission — single path for both CLI (print) and web (callback)
# ---------------------------------------------------------------------------

def _emit(on_event: Callable[[dict], None] | None, event: dict) -> None:
    """Deliver a progress event to the callback or print it for CLI usage.

    Args:
        on_event: Callable that receives an event dict, or None for CLI mode.
        event:    Dict with at minimum {"type": str} plus type-specific fields.
    """
    if on_event is not None:
        on_event(event)
    else:
        _print_event(event)


def _print_event(event: dict) -> None:
    """Format and print an event dict for CLI output (backward-compatible)."""
    t = event.get("type")
    phase = event.get("phase", "")
    if t == "thinking":
        print(f"  [agent:{phase}] thinking...", flush=True)
    elif t == "tool_call":
        args_str = ", ".join(
            f"{k}={v!r}" for k, v in event.get("display_inputs", {}).items()
        )
        print(f"  [tool:{phase}] {event['name']}({args_str})", flush=True)
    elif t == "review_start":
        print("  [review] starting revision pass...", flush=True)
    elif t == "post_process":
        print("  [post-process] embedding images as base64...", flush=True)
    elif t == "warn":
        print(f"  [warn:{phase}] {event['message']}", flush=True)


# ---------------------------------------------------------------------------
# Slug helpers
# ---------------------------------------------------------------------------

def _prompt_to_slug(prompt: str) -> str:
    """Convert a prompt string to a short kebab-case filename slug.

    Strips filler words and keeps meaningful content words, joined with hyphens
    and truncated to 50 chars.
    """
    words = re.sub(r"[^a-z0-9\s]", "", prompt.lower()).split()
    meaningful = [w for w in words if w not in _STOP_WORDS]
    slug = "-".join(meaningful[:8])[:50].rstrip("-")
    return slug or "output"


def output_path_for(prompt: str) -> Path:
    """Return the output Path for a given prompt without overwriting previous runs."""
    slug = _prompt_to_slug(prompt)
    candidate = _OUTPUT_DIR / f"{slug}.html"
    if not candidate.exists():
        return candidate
    i = 2
    while True:
        candidate = _OUTPUT_DIR / f"{slug}-{i}.html"
        if not candidate.exists():
            return candidate
        i += 1


# ---------------------------------------------------------------------------
# Tool dispatch
# ---------------------------------------------------------------------------

def dispatch_tool(name: str, inputs: dict, output_path: Path = OUTPUT_PATH) -> str:
    """Route a tool call from the agent to the appropriate MCP server function.

    Note: write_html here saves raw HTML without base64 image embedding.
    Image embedding is handled once at the end of run() after both agent phases.

    Args:
        name:        Tool name as declared in TOOLS.
        inputs:      Argument dict parsed from the tool call's JSON arguments.
        output_path: Path to the HTML output file for this run.

    Returns a string result to feed back to the agent as a tool message.
    """
    pexels_key = os.environ.get("PEXELS_API_KEY", "")
    tavily_key = os.environ.get("TAVILY_API_KEY", "")

    if name == "search_web":
        results = web_search(
            inputs["query"],
            tavily_key,
            max_results=inputs.get("max_results", 5),
        )
        return str(results)

    if name == "search_images":
        results = search_images(
            inputs["query"],
            pexels_key,
            count=inputs.get("count", 5),
        )
        return str(results)

    if name == "read_html":
        content = read_html_file(output_path)
        if not content:
            return "(output file does not exist yet)"
        # Strip base64 data URIs to avoid blowing up the LLM context.
        # Images are re-embedded at the end of run() anyway.
        content = re.sub(
            r'data:image/[^;]+;base64,[A-Za-z0-9+/=]+',
            'data:image/png;base64,[embedded]',
            content,
        )
        return content

    if name == "write_html":
        # Save the raw HTML draft — image embedding happens once after both phases.
        write_html_file(output_path, inputs["content"])
        return "HTML draft saved successfully."

    return f"Unknown tool: {name}"


# ---------------------------------------------------------------------------
# Agent loop
# ---------------------------------------------------------------------------

def _run_agent_loop(
    client,
    messages: list[dict],
    out_path: Path,
    phase: str = "draft",
    on_event: Callable[[dict], None] | None = None,
) -> str | None:
    """Execute one agentic pass (draft or review).

    Runs until write_html is called or the model stops. Returns the HTML
    content string if write_html was invoked (or detected in stop text),
    otherwise returns None.

    Args:
        client:   OpenAI client instance.
        messages: Conversation history (mutated in place).
        out_path: Output file path for this run.
        phase:    Label for progress output ("draft" or "review").
        on_event: Optional callback for progress events.
    """
    html_content: str | None = None

    _emit(on_event, {"type": "thinking", "phase": phase})
    while True:
        response = client.chat.completions.create(
            model=MODEL,
            messages=messages,
            tools=TOOLS,
        )

        choice = response.choices[0]
        msg = choice.message

        assistant_entry: dict = {"role": "assistant", "content": msg.content or ""}
        if msg.tool_calls:
            assistant_entry["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    },
                }
                for tc in msg.tool_calls
            ]
        messages.append(assistant_entry)

        if choice.finish_reason == "stop":
            content = msg.content or ""
            if "<html" in content.lower() and "<!doctype" in content.lower():
                _emit(on_event, {
                    "type": "warn",
                    "phase": phase,
                    "message": "model stopped with HTML in text — capturing...",
                })
                html_start = content.lower().find("<!doctype")
                html_content = content[html_start:]
            break

        if choice.finish_reason == "tool_calls" and msg.tool_calls:
            wrote_html = False
            for tc in msg.tool_calls:
                inputs = json.loads(tc.function.arguments)
                display = {
                    k: (v[:80] + "...") if isinstance(v, str) and len(v) > 80 else v
                    for k, v in inputs.items()
                }
                # For write_html, pass real content length so the UI
                # doesn't show the truncated 83-char count.
                if tc.function.name == "write_html":
                    display["_content_length"] = len(inputs.get("content", ""))
                _emit(on_event, {
                    "type": "tool_call",
                    "phase": phase,
                    "name": tc.function.name,
                    "display_inputs": display,
                })
                result = dispatch_tool(tc.function.name, inputs, out_path)

                if tc.function.name == "write_html":
                    html_content = inputs["content"]
                    context_result = "HTML draft saved successfully."
                    wrote_html = True
                else:
                    context_result = result

                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": context_result,
                })

            if wrote_html:
                break
            _emit(on_event, {"type": "thinking", "phase": phase})

    return html_content


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def run(
    prompt: str,
    review: bool = True,
    on_event: Callable[[dict], None] | None = None,
    out_path: Path | None = None,
) -> str:
    """Run the publication agent for the given user prompt.

    Executes two agentic phases:
      1. Draft — research, design, and write the first HTML publication.
      2. Review — critique the draft against a quality checklist and rewrite
         (skipped when review=False, e.g. in tests).

    After both phases, images are embedded as base64 data URIs and the final
    HTML is written to a unique slug-derived filename.

    Args:
        prompt:   Natural language publication request.
        review:   Whether to run the reflection/revision pass (default True).
        on_event: Optional callback receiving progress event dicts. When None,
                  events are printed to stdout (CLI mode).
        out_path: If provided, update this existing file (iterative mode).
                  If None, a new slug-derived path is created.

    Returns the resolved path to the output HTML file as a string.
    """
    resolved_path = out_path if out_path is not None else output_path_for(prompt)

    client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY", ""))

    # ── Phase 1: Research + draft ────────────────────────────────────────────
    # When updating an existing publication, tell the model explicitly so it
    # calls read_html and applies the change rather than starting from scratch.
    user_content = prompt
    if out_path is not None and out_path.exists():
        user_content = (
            "You are UPDATING an existing publication. "
            "Call read_html first to see the current version, then apply "
            "the following change and call write_html with the complete "
            f"updated document.\n\nRequested change: {prompt}"
        )

    draft_messages: list[dict] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]
    html_draft = _run_agent_loop(
        client, draft_messages, resolved_path, phase="draft", on_event=on_event
    )

    # ── Phase 2: Review + revision ───────────────────────────────────────────
    html_final = html_draft
    if html_draft and review:
        _emit(on_event, {"type": "review_start"})
        review_messages: list[dict] = [
            {"role": "system", "content": REVIEW_PROMPT},
            {
                "role": "user",
                "content": (
                    f"Original request: {prompt!r}\n\n"
                    f"Draft HTML to review:\n\n{html_draft}\n\n"
                    "Check every item on the checklist. Fix all violations. "
                    "Call write_html with the complete corrected document."
                ),
            },
        ]
        html_revised = _run_agent_loop(
            client, review_messages, resolved_path, phase="review", on_event=on_event
        )
        html_final = html_revised or html_draft

    # ── Phase 3: Embed images + write final file ─────────────────────────────
    if html_final:
        _emit(on_event, {"type": "post_process", "message": "embedding images as base64..."})
        html_embedded = embed_images_as_base64(html_final)
        write_html_file(resolved_path, html_embedded)
        resolved_str = str(resolved_path.resolve())
        _emit(on_event, {"type": "html_ready", "path": resolved_str})
    else:
        _emit(on_event, {"type": "warn", "phase": "run", "message": "no HTML was generated!"})
        resolved_str = str(resolved_path.resolve())

    _emit(on_event, {"type": "done", "path": resolved_str})
    return resolved_str
