# Product Requirements Document: HTML Publication Agent

## 1. Problem Statement

Creating visually appealing HTML publications (brochures, menus, event programs, etc.) requires three distinct skills: content research, graphic design, and front-end development. Most people have at most one of these. Existing tools either produce generic templates (Canva, Squarespace) or require technical skill (hand-coded HTML/CSS). There is no tool that takes a natural language description and produces a publication with real researched content, intentional design, and professional-quality HTML — all in one step.

## 2. Target Users

- **Students** creating project presentations or portfolio pieces
- **Small business owners** who need a quick menu, event page, or product showcase
- **Content creators** who want a standalone HTML artifact without learning web development
- **Anyone** who would otherwise spend hours on research + design + coding for a one-off publication

## 3. Product Goals

| Goal | Success Metric |
|------|---------------|
| Generate publication-quality HTML from a single prompt | Output passes visual inspection by a design-aware reviewer |
| Content is factual and researched, not placeholder text | All text content traceable to web search results |
| Output is self-contained and portable | Single HTML file, no external dependencies, opens in any browser |
| Iterative refinement works naturally | User can request changes and the agent updates without starting over |
| Process is transparent | User sees what the agent is doing (searching, writing, reviewing) in real time |

## 4. Functional Requirements

### 4.1 Core Agent Pipeline

| ID | Requirement | Priority |
|----|------------|----------|
| F1 | Agent classifies the request into a publication archetype (Editorial, Menu, Article, Event, Personal, Recipe, Product) | Must |
| F2 | Agent researches factual content via web search (minimum 3 queries per publication) | Must |
| F3 | Agent finds relevant, high-quality images via image search API | Must |
| F4 | Agent reasons about design decisions (palette, typography, layout) based on the archetype and subject matter | Must |
| F5 | Agent produces a complete, valid HTML5 document with inline CSS | Must |
| F6 | Agent reviews its own output against a quality checklist and fixes violations | Must |
| F7 | All images are embedded as base64 data URIs for portability | Must |
| F8 | Agent can read and update an existing publication when asked for refinements | Must |

### 4.2 Web Interface

| ID | Requirement | Priority |
|----|------------|----------|
| W1 | Split-panel layout: chat on the left, live preview on the right | Must |
| W2 | Real-time streaming of agent progress (tool calls, thinking state, review phase) | Must |
| W3 | Live preview refreshes automatically when HTML is ready | Must |
| W4 | User can start a new session (fresh publication) without reloading the page | Must |
| W5 | "Open full page" link to view the publication in a new tab | Should |
| W6 | Keyboard shortcut (Ctrl+Enter) to send messages | Should |

### 4.3 CLI Interface

| ID | Requirement | Priority |
|----|------------|----------|
| C1 | Accept a prompt as a command-line argument or via interactive input | Must |
| C2 | Print tool-call progress to stdout during generation | Must |
| C3 | Output the path to the generated HTML file on completion | Must |

### 4.4 MCP Server Modules

| ID | Requirement | Priority |
|----|------------|----------|
| M1 | Web search server wrapping Tavily API with error handling | Must |
| M2 | Image search server wrapping Pexels API with error handling | Must |
| M3 | HTML file server with read, write, and base64 image embedding | Must |
| M4 | All servers are importable as pure functions with injectable API keys (mockable) | Must |

## 5. Non-Functional Requirements

| ID | Requirement | Target |
|----|------------|--------|
| N1 | Test coverage | 93 tests, all passing; all LLM/API calls mocked |
| N2 | Token efficiency | Refinement reads strip base64 images (~200K tokens saved per edit) |
| N3 | Output quality | Generated HTML uses semantic HTML5, CSS custom properties, responsive layout, 4.5:1 contrast minimum |
| N4 | Portability | Output HTML works offline with no external dependencies (except Google Fonts) |
| N5 | Session isolation | Web UI supports up to 20 concurrent sessions without interference |

## 6. Architecture

### System Diagram

```
                    ┌─────────────────────┐
                    │   Web UI (Flask)    │
                    │   app.py + app.js   │
                    └────────┬────────────┘
                             │ SSE events
                    ┌────────▼────────────┐
                    │   Orchestrator      │
                    │   orchestrator.py   │
                    │                     │
                    │  Phase 1: Draft     │
                    │  Phase 2: Review    │
                    └──┬──────┬──────┬────┘
                       │      │      │
              ┌────────▼─┐ ┌─▼────┐ ┌▼─────────┐
              │ search   │ │image │ │ html     │
              │ server   │ │server│ │ server   │
              │(Tavily)  │ │(Pex.)│ │(file I/O)│
              └──────────┘ └──────┘ └──────────┘
```

### Key Technical Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| LLM | GPT-4o via OpenAI SDK | Strong tool-use support, good at structured HTML output |
| Image API | Pexels | Free tier, high quality, no attribution wall |
| Search API | Tavily | Designed for LLM agents, returns clean structured results |
| Transport | Direct function import | Simpler than stdio subprocess for this scale |
| Frontend | Vanilla JS + Flask SSE | No build step, no framework dependencies |
| Output format | Single HTML file with base64 images | Maximum portability |

## 7. Design System

The agent doesn't use templates. Instead, it follows a design reasoning framework:

### 7 Publication Archetypes

| Archetype | Layout | Visual Treatment |
|-----------|--------|-----------------|
| Editorial/Brochure | Sticky nav + full-bleed hero + alternating text/image rows + card grid | Gradient hero overlay, section alternation, CTA button |
| Menu/Directory | Compact header + category sections + item listings | Minimal imagery, typographic focus, uniform background |
| Article/Guide | Article header + prose-dominant sections + pull-quotes | Inline images, table of contents, callout boxes |
| Event/Program | Bold typographic hero + schedule/timeline | Flat color hero (no image overlay), performer cards |
| Personal/Portfolio | Bio section + skills + project grid + contact | Card hover effects, optional CTA |
| Recipe | Dish hero + metadata bar + ingredients + numbered steps | Sidebar layout, clean typography |
| Product/Showcase | Sticky nav + hero + feature grid + social proof + CTA | Prominent call-to-action, testimonials |

### Design Constraints (enforced by review phase)

- All text/background pairs must have 4.5:1 contrast minimum
- All content sections must be width-constrained (max-width: 1200px)
- Hero images must have a dark gradient overlay for text readability
- No two consecutive sections may share the same background color
- Cards must have box-shadow and hover transform
- CSS custom properties for palette: `--primary`, `--secondary`, `--bg`, `--text`

## 8. Data Flow

### New Publication
```
User prompt
  → Classify archetype
  → 3+ web searches (Tavily)
  → 1-3 image searches (Pexels)
  → Design reasoning (palette, fonts, layout)
  → Write HTML (draft)
  → Review against checklist
  → Fix violations, rewrite HTML
  → Embed images as base64
  → Save to output/<slug>.html
```

### Refinement
```
User edit request
  → Prepend "UPDATING" context
  → Read existing HTML (base64 stripped)
  → Apply requested change
  → Write updated HTML
  → Review against checklist
  → Re-embed images as base64
  → Overwrite output/<slug>.html
```

## 9. Risk Mitigation

| Risk | Mitigation |
|------|-----------|
| LLM generates placeholder text | System prompt explicitly forbids it; review phase catches it |
| Base64 images blow up token count on refinement | `read_html` strips data URIs before sending to LLM |
| Model stops without calling `write_html` | Orchestrator detects HTML in stop text and captures it |
| API rate limits (429 errors) | Base64 stripping reduces tokens from ~243K to ~15K per refinement |
| Image fetch fails during embedding | Graceful fallback to original URL |
| Model produces low-contrast text | Review phase has explicit contrast checks |

## 10. Out of Scope (v1)

- Multi-page publications (navigation between pages)
- User accounts or persistent session storage
- PDF export
- Collaborative editing
- Custom template upload
- Image upload (only API-sourced images)
- Deployment to hosting providers
