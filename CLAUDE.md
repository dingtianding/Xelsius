# Xelsius

**Cursor for accountants** — an agent layer that proposes deterministic diffs on audit workpaper data. Never mutates directly.

Users describe what they want in natural language. The agent resolves it to a structured tool call, the tool computes a diff, and the diff is returned for human review before anything changes.

## Architecture

```
Request → Agent → Tool → Adapter → Diff → Audit Log → Response
```

| Layer | Location | Role |
|-------|----------|------|
| Agent | `app/agent/` | LLM-powered intent router — ONLY outputs `{ tool, args }`. Multi-provider (`providers.py`), RAG context (`context.py`), streaming (`stream.py`), suggestions (`suggestions.py`) |
| Tools | `app/tools/` | Pure functions that compute diffs (no side effects), wired through `registry.py` |
| Ingest | `app/ingest/` | File parsing: `data.py` (CSV/Excel), `ocr.py` (image/PDF via vision) |
| Adapters | `app/adapters/` | Data sources: `memory.py` (in-memory), `sqlite.py` (persistence) |
| Export | `app/export/` | `pdf.py` — financial-statement / workpaper PDF export |
| Sessions | `app/sessions.py` | Per-session workpaper state |
| Rate Limit | `app/ratelimit.py` | IP-based free tier (10 req/24h), BYOK unlimited |
| Audit | `app/audit/logger.py` | Logs every prompt, tool, args, diff, timestamp |
| API | `app/main.py` | FastAPI endpoints (see below) |
| Frontend | `web/` | Next.js (App Router, TypeScript, Tailwind, AG Grid) |

## Backend (FastAPI)

- Runs on port 8888
- Sample data: 10 transactions in `app/adapters/memory.py`
- The `Workpaper` (`app/models.py`) is the single source of truth — holds transactions, accounts, adjusting entries, sample items, analytical results, tickmarks, and conclusion
- All tools return diffs (`update_cells`, `create_sheet`, `set_materiality`, `add_tickmark`, `add_adjusting_entries`, `set_sample_results`), never mutate data
- Persistence via SQLite (`app/adapters/sqlite.py`) — data survives server restarts
- Models in `app/models.py` (Pydantic)

### Tools

Registered in `app/tools/` via the `@register` decorator:

- `categorize_transactions`, `create_summary_sheet`, `highlight_anomalies`, `reset_transactions`
- Audit workpaper: `build_trial_balance`, `build_lead_sheet`, `compute_materiality`,
  `propose_adjusting_entry`, `add_tickmark`, `generate_tickmark_legend`

### API endpoints

```
POST /session               → new session id
GET  /providers             → available LLM providers
POST /agent/run             { prompt, api_key?, provider? } → { tool, args, diff, remaining? }
POST /tools/run             { tool, args } → run a tool directly (no LLM)
GET  /transactions          → Transaction[]
GET  /workpaper             → Workpaper
POST /cells/edit            → manual cell edit
POST /agent/apply           { diff } → { transactions }
POST /ingest/data           multipart file (CSV/Excel) → { transactions, count }
POST /ingest/ocr            multipart file (image/PDF) → { transactions, count }
GET  /agent/suggestions     → suggested prompts
GET  /export/financial-statements → PDF
GET  /audit/log             → AuditEntry[]
```

- `x-api-key` header or `api_key` body field for BYOK
- Free tier: 10 requests/24h per IP (configurable via `XELSIUS_FREE_LIMIT`)

## Frontend (Next.js)

- Located in `web/`
- App Router, TypeScript, Tailwind, AG Grid
- Cursor-style chat sidebar with multiple chat tabs, transaction table, diff preview, apply button, audit log

## Execution Model

- Agent ONLY selects tool + args (non-deterministic, uses LLM)
- Tools perform ALL computation deterministically (pure functions, no LLM)
- Agent NEVER generates diffs, modifies data, or computes aggregates
- AI is a router, NOT part of the data pipeline

## Core Principles

1. System NEVER directly mutates data
2. Always returns a proposed diff for human review
3. Tools are deterministic and auditable — same input, same output
4. Adapter-based (not tied to any UI or spreadsheet)
5. AI hallucination is impossible because AI never touches data

## Project Plan

- Phase 1: Full-stack web demo (portfolio piece)
- Phase 2: Google Sheets sidebar addon

## Testing

- `python -m pytest app/ -v` — ~121 tests, ~1s
- Tests colocated with source (`*_test.py`)
- LLM providers mocked in integration tests — no API key needed for CI
- CI: `.github/workflows/backend.yml` (Python 3.11, runs on push/PR to main)

## Stack

- Backend: Python / FastAPI / Pydantic
- Frontend: Next.js / TypeScript / Tailwind / AG Grid
- Persistence: SQLite (in-memory adapter also available)
- LLM: multi-provider with runtime selection — Claude (`anthropic`), Gemini, and Groq.
  Default provider via `XELSIUS_LLM_PROVIDER` (defaults to `gemini`); models configurable
  via `XELSIUS_MODEL`, `XELSIUS_GEMINI_MODEL`, `XELSIUS_GROQ_MODEL`. Frontend can override per request.
