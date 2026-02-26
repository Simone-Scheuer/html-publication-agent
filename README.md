# HTML Publication Agent

An LLM-powered agent that generates visually distinct, professional HTML publications from natural language prompts. Describe what you want — a city brochure, restaurant menu, event program, recipe page — and the agent researches real content, finds relevant images, and produces a polished, self-contained HTML file.

## Demo

The split-panel web UI streams agent progress on the left (tool calls, thinking, review) while the generated publication renders live on the right:

```
┌─────────────────────────┬──────────────────────────────────────┐
│  Chat Panel (38%)       │  Live Preview (62%)                  │
│                         │                                      │
│  [User] Create a        │  ┌──────────────────────────────┐   │
│  brochure for Portland  │  │                              │   │
│                         │  │   ✦ City of Portland         │   │
│  ⊡ Searching web:       │  │     Oregon's Crown Jewel     │   │
│    Portland culture...  │  │                              │   │
│  ⊡ Finding images:      │  │   [hero image]               │   │
│    Portland aerial...   │  │                              │   │
│  ⊡ Writing HTML         │  │   Powell's Books · ...       │   │
│    (14,200 chars)...    │  │                              │   │
│  ⊡ Starting review...   │  │   [cards] [cards] [cards]    │   │
│  ⊡ Writing HTML         │  │                              │   │
│    (15,100 chars)...    │  └──────────────────────────────┘   │
│                         │                                      │
│  [Agent] Publication    │                                      │
│  ready!                 │                                      │
│                         │                                      │
│  ┌─────────────────┐   │                                      │
│  │ Describe the... │   │                                      │
│  └─────────────────┘   │                                      │
│         [Generate]      │                                      │
└─────────────────────────┴──────────────────────────────────────┘
```

## How It Works

### Architecture

```
User Prompt
    │
    ▼
Orchestrator (GPT-4o via OpenAI SDK)
    │
    ├── search_web    → Tavily API (factual research)
    ├── search_images → Pexels API (high-quality photos)
    ├── read_html     → read current output file
    └── write_html    → write/update output file
    │
    ▼
Two-Phase Pipeline:
    1. Draft  — classify → research → find images → design → write HTML
    2. Review — audit against quality checklist → fix violations → rewrite
    │
    ▼
Post-Processing:
    - Embed all images as base64 data URIs (self-contained file)
    - Write final output to output/<slug>.html
```

### What the Agent Does

1. **Classifies** the request into one of 7 archetypes (Editorial, Menu, Article, Event, Personal, Recipe, Product) — this drives every structural and visual decision
2. **Researches** real content via web search (minimum 3 queries) — no placeholder text
3. **Finds images** via Pexels with descriptive photographic queries
4. **Reasons about design** explicitly: palette derived from subject matter, typography paired to domain, layout matched to archetype
5. **Writes** a complete, self-contained HTML file with inline CSS and Google Fonts
6. **Reviews** its own output against a quality checklist (contrast, container widths, hero overlays, section alternation, card hover effects)
7. **Embeds** all images as base64 so the output file works offline with no external dependencies

### Iterative Refinement

After generating a publication, you can ask for changes ("add more pictures", "make the cards bigger", "change the color scheme to blue"). The agent reads the existing HTML, applies the requested change, and re-embeds images.

## Setup

```bash
# Install dependencies
pip install -r requirements.txt

# Configure API keys
cp .env.example .env
# Edit .env with your keys:
#   OPENAI_API_KEY=...    (GPT-4o)
#   PEXELS_API_KEY=...    (free at pexels.com/api)
#   TAVILY_API_KEY=...    (free at tavily.com)
```

## Usage

### Web UI (recommended)

```bash
python app.py
# Open http://127.0.0.1:5000
```

### CLI

```bash
python main.py "Create an online brochure for the City of Portland"
# → output/city-portland.html
```

## Project Structure

```
assignment3/
├── main.py                        # CLI entry point
├── app.py                         # Flask web server (SSE streaming, sessions)
├── agent/
│   ├── orchestrator.py            # Two-phase agentic loop + tool dispatch
│   └── prompts.py                 # System prompt (7 archetypes) + review prompt
├── mcp_servers/
│   ├── html_server/server.py      # Read/write HTML + base64 image embedding
│   ├── image_server/server.py     # Pexels API wrapper
│   └── search_server/server.py    # Tavily API wrapper
├── templates/index.html           # Split-panel UI template
├── static/
│   ├── app.js                     # Client-side JS (SSE, DOM, preview refresh)
│   └── style.css                  # Dark-theme UI styles
├── tests/                         # 93 tests, all passing
└── output/                        # Generated HTML publications
```

## Tests

```bash
pytest -v
# 93 passed in ~1s
```

All LLM and API calls are mocked in tests — no live network requests during test runs.

| Module | Tests | Coverage |
|--------|-------|----------|
| html_server | 20 | File I/O, base64 embedding, error handling |
| image_server | 10 | Pexels API, field mapping, error handling |
| search_server | 9 | Tavily API, field mapping, error handling |
| orchestrator | 25 | Tool dispatch, slug generation, draft/review loop, refinement context |
| app (Flask) | 29 | All routes, SSE streaming, session management, helpers |

## Techniques for Working with Claude Code

This project was built entirely with Claude Code as the development partner. Here are the techniques that made it productive:

### 1. Write a CLAUDE.md First, Not Code

The single most impactful decision was writing a comprehensive `CLAUDE.md` before any implementation. This file acts as the project constitution — architecture decisions, coding standards, workflow rules, and the changelog. Claude Code reads it at the start of every session and follows it faithfully.

**What to include:** Locked architecture decisions (with rationale), file structure, dependency table, workflow rules (TDD mandatory, ask before building), and an open questions section to resolve ambiguity upfront.

**Why it works:** Without CLAUDE.md, each session starts from zero context. With it, Claude Code picks up exactly where it left off and follows the same conventions every time.

### 2. Lock Decisions Early, Update the Doc

Every consequential choice (Pexels for images, Tavily for search, stdio MCP transport) was discussed, decided, and immediately recorded in CLAUDE.md as "locked." This prevents Claude Code from re-litigating settled decisions in future sessions.

The changelog at the bottom of CLAUDE.md tracks what was built and when, so Claude Code can quickly assess project state without re-reading every file.

### 3. Enforce TDD Through Instructions

Adding "Test-Driven Development (mandatory)" to CLAUDE.md with specific rules (test file naming, coverage targets, "run tests before marking any task done") made Claude Code write tests first consistently. Without this instruction, it tends to write implementation first and tests as an afterthought.

### 4. Plan Before Implementing

For non-trivial features, using Claude Code's plan mode to explore the codebase and propose an approach before writing code prevented wasted effort. The plan for the web GUI, for example, identified that the Flask backend, HTML template, and CSS were already complete — only `app.js` was missing. Without planning, it might have rewritten existing working code.

### 5. Keep Modules Focused and Mockable

Each MCP server is a single file with pure functions that take API keys as parameters (not read from env internally). This made testing trivial — every test mocks the API call and verifies behavior without network access. Claude Code naturally follows this pattern when the CLAUDE.md says "all external API calls isolated in their own modules so they can be mocked."

### 6. Use the Changelog as a Session Bridge

The CLAUDE.md changelog (`| 2026-02-18 | html_server complete: 9/9 tests |`) gives Claude Code a quick summary of what's done. At the start of a new session, it reads this and knows not to rebuild what already works. Without it, Claude Code sometimes proposes reimplementing existing functionality.

### 7. Let Bugs Surface, Then Fix Forward

When the app hit a 429 rate limit (base64 images inflated the token count to 243K), the fix was surgical: strip base64 data URIs in `dispatch_tool("read_html")` since images are re-embedded at the end anyway. Similarly, when refinement prompts failed ("no HTML was generated"), the fix was adding update context to the user message when `out_path` exists. Both fixes were test-driven — write the failing test first, then implement.

### 8. Vague Specs Are a Feature

The assignment spec was intentionally minimal ("make an assistant who can create online publications"). Rather than asking for clarification from the instructor, we treated this as a product design exercise: wrote a detailed CLAUDE.md that defined what "done" looks like, then built to that spec. Claude Code works best when the spec is precise, even if you have to write it yourself.

## License

MIT
