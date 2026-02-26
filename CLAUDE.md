# CLAUDE.md — HTML Publication Agent

## Project Overview

An LLM-powered agent that generates visually distinct, professional HTML publications from natural language prompts. The domain is generalized — travel brochures, event programs, product pages, educational content, etc. The agent reasons about the content type to inform all design decisions.

## Architecture

```
User Prompt
    │
    ▼
Orchestrator Agent (Claude)
    │
    ├── [MCP] Image Search Server (Pexels API)   → fetches contextually relevant images
    ├── [MCP] Web Search Server (Brave/Tavily)   → researches factual content
    └── [MCP] HTML Writer Server                 → reads/writes output HTML file
    │
    ▼
output.html  ← single target file, iteratively refined on each run
```

**Key design decisions:**
- Agent is stateful across calls: it reads the current `output.html` before updating it
- Three MCP servers via **stdio transport** (local subprocess, no networking required)
- All design choices (colors, fonts, layout, imagery) are reasoned, not templated
- Target output is a single self-contained HTML file (inline CSS + image URLs)
- Web search is in scope — agent researches facts before generating content

## Design Philosophy

Generated HTML must feel hand-crafted, not templated:
- Typography choices informed by content domain (e.g., serif for editorial, geometric sans for tech)
- Color palette derived from the subject matter or imagery
- Layout structures vary per context — not a fixed grid every time
- Professional graphic design principles: hierarchy, whitespace, contrast, consistency
- Avoid flat/generic designs; favor depth, character, and intentionality

**Minimum output structure:**
1. Header (title, subtitle, hero image or visual treatment)
2. 2–4 relevant images with captions
3. 2–4 text content sections providing context/narrative
4. Footer

## Development Workflow

### Before Writing Any Code
1. Identify what is ambiguous or underspecified in the request
2. Ask clarifying questions — do not assume on consequential design/API decisions
3. State your intended approach before implementing
4. Get confirmation on architecture changes that affect multiple files

### Test-Driven Development (mandatory)
- Write tests **before** implementation for all non-trivial logic
- Test file naming: `test_<module>.py` co-located with source or in `tests/`
- Run tests before marking any task done: `pytest`
- Coverage targets: 80%+ on pure logic; agent integration tested via fixtures/mocks
- LLM calls in tests must be mocked — no live API calls in unit tests

### Code Standards
- Python (primary language); type hints on all function signatures
- Modules stay focused: one responsibility per file
- No premature abstractions — build for current requirements, not hypothetical future ones
- Secrets (API keys) in `.env` only, never hardcoded
- All external API calls isolated in their own modules so they can be mocked

### Documentation
- After any non-trivial change, update the relevant section of this file
- Each module gets a one-paragraph docstring at the top explaining its purpose
- Complex functions get a docstring explaining inputs, outputs, and side effects
- Keep docs brief and accurate — stale docs are worse than none

## Project Structure (target)

```
assignment3/
├── CLAUDE.md                      ← this file
├── specs.txt                      ← original assignment spec
├── .env                           ← API keys (never commit)
├── .gitignore
├── requirements.txt
├── main.py                        ← entry point; runs the orchestrator
│
├── agent/
│   ├── __init__.py
│   ├── orchestrator.py            ← main agentic loop (tool_use)
│   └── prompts.py                 ← system prompt + design guidelines
│
├── mcp_servers/
│   ├── image_server/
│   │   ├── server.py              ← MCP server: Pexels image search
│   │   └── test_image_server.py
│   ├── search_server/
│   │   ├── server.py              ← MCP server: Tavily web search
│   │   └── test_search_server.py
│   └── html_server/
│       ├── server.py              ← MCP server: read/write output.html
│       └── test_html_server.py
│
├── tests/
│   ├── test_orchestrator.py       ← agent loop tests (mocked LLM)
│   └── fixtures/
│       └── sample_output.html
│
└── output/
    └── output.html                ← generated artifact (gitignored)
```

## Key APIs & Dependencies

| Dependency | Purpose | Notes |
|---|---|---|
| `anthropic` | LLM orchestration | Use tool_use / agentic loop |
| `mcp` | MCP server SDK | Python SDK, stdio transport |
| `requests` | HTTP calls to Pexels / web search | Used inside MCP servers |
| `python-dotenv` | Secret management | Load `.env` on startup |
| `pytest` | Testing | Mandatory |
| `pytest-mock` | Mocking LLM/API calls | Use in all unit tests |

**Environment variables (`.env`):**
```
GEMINI_API_KEY=...        # https://aistudio.google.com/app/apikey (free)
PEXELS_API_KEY=...        # https://www.pexels.com/api/
TAVILY_API_KEY=...        # https://tavily.com
```

## Architecture Decisions (locked)

| Decision | Choice | Rationale |
|---|---|---|
| LLM | Gemini 2.0 Flash (free) | via OpenAI-compat endpoint; no billing required |
| SDK | openai (pointed at Gemini) | Minimal code; swap model/provider by changing base_url |
| Image source | Pexels API | Free tier, high quality, no attribution wall |
| Web search | Tavily API | Designed for LLM agents; clean structured results |
| MCP transport | stdio | Local dev simplicity; no server to manage |
| Output | Single HTML file | Simpler, self-contained, easy to preview |
| Content source | Agent researches via web search | Richer, more accurate output |

## Open Questions (resolve before implementing)

- [x] Single-file HTML output confirmed
- [x] Tavily confirmed for web search

## Changelog

| Date | Change |
|---|---|
| 2026-02-18 | Initial CLAUDE.md created; architecture and workflow defined |
| 2026-02-18 | Locked: Pexels (images), Tavily (web search), stdio MCP transport, single HTML output, web research in scope |
| 2026-02-18 | html_server complete: read_html_file / write_html_file + MCP wiring; 9/9 tests passing |
| 2026-02-18 | image_server complete: search_images() wrapping Pexels API; 10/10 tests passing |
| 2026-02-18 | search_server complete: web_search() wrapping Tavily SDK; 9/9 tests passing; 28/28 total |
| 2026-02-18 | agent/prompts.py: system prompt with full design reasoning workflow |
| 2026-02-18 | agent/orchestrator.py: tool_use loop + dispatch; 12/12 tests; 40/40 total |
| 2026-02-18 | Switched to Gemini free tier (OpenAI-compat endpoint); updated orchestrator + tests; 40/40 |
| 2026-02-19 | Generalized agent: 7-archetype TYPE GUIDE in SYSTEM_PROMPT; conditional REVIEW_PROMPT; stop words extended; 57/57 tests passing |
| 2026-02-24 | Web GUI complete: static/app.js (session mgmt, SSE streaming, live preview); tests/test_app.py (27 Flask route + helper tests); 89/89 total |
| 2026-02-25 | Bug fixes: base64 stripping on read_html (429 fix), refinement context for updates, write_html char count display; README + PRD; 93/93 tests |
