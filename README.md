# FinAlly — AI Trading Workstation

A visually rich, AI-powered trading workstation with live streaming prices, a simulated $10k portfolio, and an LLM copilot that can analyze positions and execute trades on your behalf.

This is the capstone project for an agentic AI coding course — built end-to-end by orchestrated coding agents that coordinate through files in `planning/`.

## Stack

- **Frontend** — Next.js + TypeScript, static export, Tailwind dark theme
- **Backend** — FastAPI (Python, managed with `uv`)
- **Database** — SQLite, lazily initialized and seeded on first run
- **Streaming** — Server-Sent Events for live price ticks
- **LLM** — LiteLLM → OpenRouter (`openrouter/openai/gpt-oss-120b` via Cerebras), structured outputs for tool calls
- **Market data** — Built-in GBM simulator by default; Massive (Polygon.io) when `MASSIVE_API_KEY` is set

The whole app is designed to ship as a single Docker container on port 8000.

## Status

Active build. The market data subsystem is complete (simulator, Massive client, price cache, SSE stream — 73 tests passing). Portfolio, chat, frontend, and Docker packaging are still in progress. See `planning/PLAN.md` for the full spec and `planning/MARKET_DATA_SUMMARY.md` for what's done.

## Repo Layout

```
finally/
├── backend/      # FastAPI app + market data subsystem (uv project)
├── frontend/     # Next.js static export (planned)
├── planning/     # Project spec, agent contracts, status docs
├── scripts/      # start/stop helpers (planned)
├── test/         # Playwright E2E (planned)
└── db/           # SQLite volume mount (runtime)
```

## Quickstart (backend, today)

```bash
cd backend
uv sync --extra dev
uv run pytest                 # run the test suite
uv run market_data_demo.py    # live terminal dashboard of streaming prices
```

See `backend/CLAUDE.md` for the market data API reference.

## Environment

Create a `.env` in the project root:

```bash
OPENROUTER_API_KEY=...        # required for live chat (mock mode otherwise)
MASSIVE_API_KEY=              # optional; simulator runs when empty
LLM_MOCK=false                # true for deterministic mock LLM responses
```

## License

See `LICENSE`.
