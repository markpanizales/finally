# FinAlly — AI Trading Workstation

## Project Specification

## 1. Vision

FinAlly (Finance Ally) is a visually stunning AI-powered trading workstation that streams live market data, lets users trade a simulated portfolio, and integrates an LLM chat assistant that can analyze positions and execute trades on the user's behalf. It looks and feels like a modern Bloomberg terminal with an AI copilot.

This is the capstone project for an agentic AI coding course. It is built entirely by Coding Agents demonstrating how orchestrated AI agents can produce a production-quality full-stack application. Agents interact through files in `planning/`.

## 2. User Experience

### First Launch

The user runs a single Docker command (or a provided start script). A browser opens to `http://localhost:8000`. No login, no signup. They immediately see:

- A watchlist of 10 default tickers with live-updating prices in a grid
- $10,000 in virtual cash
- A dark, data-rich trading terminal aesthetic
- An AI chat panel ready to assist

### What the User Can Do

- **Watch prices stream** — prices flash green (uptick) or red (downtick) with subtle CSS animations that fade
- **View sparkline mini-charts** — price action beside each ticker in the watchlist, accumulated on the frontend from the SSE stream since page load (sparklines fill in progressively)
- **Click a ticker** to see a larger detailed chart in the main chart area
- **Buy and sell shares** — market orders only, instant fill at current price, no fees, no confirmation dialog
- **Monitor their portfolio** — a heatmap (treemap) showing positions sized by weight and colored by P&L, plus a P&L chart tracking total portfolio value over time
- **View a positions table** — ticker, quantity, average cost, current price, unrealized P&L, % change
- **Chat with the AI assistant** — ask about their portfolio, get analysis, and have the AI execute trades and manage the watchlist through natural language
- **Manage the watchlist** — add/remove tickers manually or via the AI chat

### Visual Design

- **Dark theme**: backgrounds around `#0d1117` or `#1a1a2e`, muted gray borders, no pure black
- **Price flash animations**: brief green/red background highlight on price change, fading over ~500ms via CSS transitions
- **Connection status indicator**: a small colored dot (green = connected, yellow = reconnecting, red = disconnected) visible in the header
- **Professional, data-dense layout**: inspired by Bloomberg/trading terminals — every pixel earns its place
- **Responsive but desktop-first**: optimized for wide screens, functional on tablet

### Color Scheme
- Accent Yellow: `#ecad0a`
- Blue Primary: `#209dd7`
- Purple Secondary: `#753991` (submit buttons)

## 3. Architecture Overview

### Single Container, Single Port

```
┌─────────────────────────────────────────────────┐
│  Docker Container (port 8000)                   │
│                                                 │
│  FastAPI (Python/uv)                            │
│  ├── /api/*          REST endpoints             │
│  ├── /api/stream/*   SSE streaming              │
│  └── /*              Static file serving         │
│                      (Next.js export)            │
│                                                 │
│  SQLite database (volume-mounted)               │
│  Background task: market data polling/sim        │
└─────────────────────────────────────────────────┘
```

- **Frontend**: Next.js with TypeScript, built as a static export (`output: 'export'`), served by FastAPI as static files
- **Backend**: FastAPI (Python), managed as a `uv` project
- **Database**: SQLite, single file at `db/finally.db`, volume-mounted for persistence
- **Real-time data**: Server-Sent Events (SSE) — simpler than WebSockets, one-way server→client push, works everywhere
- **AI integration**: LiteLLM → OpenRouter (Cerebras for fast inference), with structured outputs for trade execution
- **Market data**: Environment-variable driven — simulator by default, real data via Massive API if key provided

### Why These Choices

| Decision | Rationale |
|---|---|
| SSE over WebSockets | One-way push is all we need; simpler, no bidirectional complexity, universal browser support |
| Static Next.js export | Single origin, no CORS issues, one port, one container, simple deployment |
| SQLite over Postgres | No auth = no multi-user = no need for a database server; self-contained, zero config |
| Single Docker container | Students run one command; no docker-compose for production, no service orchestration |
| uv for Python | Fast, modern Python project management; reproducible lockfile; what students should learn |
| Market orders only | Eliminates order book, limit order logic, partial fills — dramatically simpler portfolio math |

---

## 4. Directory Structure

```
finally/
├── frontend/                 # Next.js TypeScript project (static export)
├── backend/                  # FastAPI uv project (Python)
│   └── db/                   # Schema definitions, seed data, migration logic
├── planning/                 # Project-wide documentation for agents
│   ├── PLAN.md               # This document
│   └── ...                   # Additional agent reference docs
├── scripts/
│   ├── start_mac.sh          # Launch Docker container (macOS/Linux)
│   ├── stop_mac.sh           # Stop Docker container (macOS/Linux)
│   ├── start_windows.ps1     # Launch Docker container (Windows PowerShell)
│   └── stop_windows.ps1      # Stop Docker container (Windows PowerShell)
├── test/                     # Playwright E2E tests + docker-compose.test.yml
├── db/                       # Volume mount target (SQLite file lives here at runtime)
│   └── .gitkeep              # Directory exists in repo; finally.db is gitignored
├── Dockerfile                # Multi-stage build (Node → Python)
├── docker-compose.yml        # Optional convenience wrapper
├── .env                      # Environment variables (gitignored, .env.example committed)
└── .gitignore
```

### Key Boundaries

- **`frontend/`** is a self-contained Next.js project. It knows nothing about Python. It talks to the backend via `/api/*` endpoints and `/api/stream/*` SSE endpoints. Internal structure is up to the Frontend Engineer agent.
- **`backend/`** is a self-contained uv project with its own `pyproject.toml`. It owns all server logic including database initialization, schema, seed data, API routes, SSE streaming, market data, and LLM integration. Internal structure is up to the Backend/Market Data agents.
- **`backend/db/`** contains schema SQL definitions and seed logic. The backend lazily initializes the database on first request — creating tables and seeding default data if the SQLite file doesn't exist or is empty.
- **`db/`** at the top level is the runtime volume mount point. The SQLite file (`db/finally.db`) is created here by the backend and persists across container restarts via Docker volume.
- **`planning/`** contains project-wide documentation, including this plan. All agents reference files here as the shared contract.
- **`test/`** contains Playwright E2E tests and supporting infrastructure (e.g., `docker-compose.test.yml`). Unit tests live within `frontend/` and `backend/` respectively, following each framework's conventions.
- **`scripts/`** contains start/stop scripts that wrap Docker commands.

---

## 5. Environment Variables

```bash
# Required: OpenRouter API key for LLM chat functionality
OPENROUTER_API_KEY=your-openrouter-api-key-here

# Optional: Massive (Polygon.io) API key for real market data
# If not set, the built-in market simulator is used (recommended for most users)
MASSIVE_API_KEY=

# Optional: Set to "true" for deterministic mock LLM responses (testing)
LLM_MOCK=false
```

### Behavior

- If `MASSIVE_API_KEY` is set and non-empty → backend uses Massive REST API for market data
- If `MASSIVE_API_KEY` is absent or empty → backend uses the built-in market simulator
- If `LLM_MOCK=true` → backend returns deterministic mock LLM responses (for E2E tests)
- The backend reads `.env` from the project root (mounted into the container or read via docker `--env-file`)

---

## 6. Market Data

### Two Implementations, One Interface

Both the simulator and the Massive client implement the same abstract interface. The backend selects which to use based on the environment variable. All downstream code (SSE streaming, price cache, frontend) is agnostic to the source.

### Simulator (Default)

- Generates prices using geometric Brownian motion (GBM) with configurable drift and volatility per ticker
- Updates at ~500ms intervals
- Correlated moves across tickers (e.g., tech stocks move together)
- Occasional random "events" — sudden 2-5% moves on a ticker for drama
- Starts from realistic seed prices (e.g., AAPL ~$190, GOOGL ~$175, etc.)
- Runs as an in-process background task — no external dependencies

### Massive API (Optional)

- REST API polling (not WebSocket) — simpler, works on all tiers
- Polls for the union of all watched tickers on a configurable interval
- Free tier (5 calls/min): poll every 15 seconds
- Paid tiers: poll every 2-15 seconds depending on tier
- Parses REST response into the same format as the simulator

### Shared Price Cache

- A single background task (simulator or Massive poller) writes to an in-memory price cache
- The cache holds the latest price, previous price, and timestamp for each ticker
- SSE streams read from this cache and push updates to connected clients
- This architecture supports future multi-user scenarios without changes to the data layer

### SSE Streaming

- Endpoint: `GET /api/stream/prices`
- Long-lived SSE connection; client uses native `EventSource` API
- Server pushes price updates for all tickers known to the system at a regular cadence (~500ms) — in the single-user model this is equivalent to the user's watchlist
- Each SSE event contains ticker, price, previous price, timestamp, and change direction
- Client handles reconnection automatically (EventSource has built-in retry)

---

## 7. Database

### SQLite with Lazy Initialization

The backend checks for the SQLite database on startup (or first request). If the file doesn't exist or tables are missing, it creates the schema and seeds default data. This means:

- No separate migration step
- No manual database setup
- Fresh Docker volumes start with a clean, seeded database automatically

### Schema

All tables include a `user_id` column defaulting to `"default"`. This is hardcoded for now (single-user) but enables future multi-user support without schema migration.

**users_profile** — User state (cash balance)
- `id` TEXT PRIMARY KEY (default: `"default"`)
- `cash_balance` REAL (default: `10000.0`)
- `created_at` TEXT (ISO timestamp)

**watchlist** — Tickers the user is watching
- `id` TEXT PRIMARY KEY (UUID)
- `user_id` TEXT (default: `"default"`)
- `ticker` TEXT
- `added_at` TEXT (ISO timestamp)
- UNIQUE constraint on `(user_id, ticker)`

**positions** — Current holdings (one row per ticker per user)
- `id` TEXT PRIMARY KEY (UUID)
- `user_id` TEXT (default: `"default"`)
- `ticker` TEXT
- `quantity` REAL (fractional shares supported)
- `avg_cost` REAL
- `updated_at` TEXT (ISO timestamp)
- UNIQUE constraint on `(user_id, ticker)`

**trades** — Trade history (append-only log)
- `id` TEXT PRIMARY KEY (UUID)
- `user_id` TEXT (default: `"default"`)
- `ticker` TEXT
- `side` TEXT (`"buy"` or `"sell"`)
- `quantity` REAL (fractional shares supported)
- `price` REAL
- `executed_at` TEXT (ISO timestamp)

**portfolio_snapshots** — Portfolio value over time (for P&L chart). Recorded every 30 seconds by a background task, and immediately after each trade execution.
- `id` TEXT PRIMARY KEY (UUID)
- `user_id` TEXT (default: `"default"`)
- `total_value` REAL
- `recorded_at` TEXT (ISO timestamp)

**chat_messages** — Conversation history with LLM
- `id` TEXT PRIMARY KEY (UUID)
- `user_id` TEXT (default: `"default"`)
- `role` TEXT (`"user"` or `"assistant"`)
- `content` TEXT
- `actions` TEXT (JSON — trades executed, watchlist changes made; null for user messages)
- `created_at` TEXT (ISO timestamp)

### Default Seed Data

- One user profile: `id="default"`, `cash_balance=10000.0`
- Ten watchlist entries: AAPL, GOOGL, MSFT, AMZN, TSLA, NVDA, META, JPM, V, NFLX

---

## 8. API Endpoints

### Market Data
| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/stream/prices` | SSE stream of live price updates |

### Portfolio
| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/portfolio` | Current positions, cash balance, total value, unrealized P&L |
| POST | `/api/portfolio/trade` | Execute a trade: `{ticker, quantity, side}` |
| GET | `/api/portfolio/history` | Portfolio value snapshots over time (for P&L chart) |

### Watchlist
| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/watchlist` | Current watchlist tickers with latest prices |
| POST | `/api/watchlist` | Add a ticker: `{ticker}` |
| DELETE | `/api/watchlist/{ticker}` | Remove a ticker |

### Chat
| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/chat` | Send a message, receive complete JSON response (message + executed actions) |

### System
| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/health` | Health check (for Docker/deployment) |

---

## 9. LLM Integration

When writing code to make calls to LLMs, use cerebras-inference skill to use LiteLLM via OpenRouter to the `openrouter/openai/gpt-oss-120b` model with Cerebras as the inference provider. Structured Outputs should be used to interpret the results.

There is an OPENROUTER_API_KEY in the .env file in the project root.

### How It Works

When the user sends a chat message, the backend:

1. Loads the user's current portfolio context (cash, positions with P&L, watchlist with live prices, total portfolio value)
2. Loads recent conversation history from the `chat_messages` table
3. Constructs a prompt with a system message, portfolio context, conversation history, and the user's new message
4. Calls the LLM via LiteLLM → OpenRouter, requesting structured output, using the cerebras-inference skill
5. Parses the complete structured JSON response
6. Auto-executes any trades or watchlist changes specified in the response
7. Stores the message and executed actions in `chat_messages`
8. Returns the complete JSON response to the frontend (no token-by-token streaming — Cerebras inference is fast enough that a loading indicator is sufficient)

### Structured Output Schema

The LLM is instructed to respond with JSON matching this schema:

```json
{
  "message": "Your conversational response to the user",
  "trades": [
    {"ticker": "AAPL", "side": "buy", "quantity": 10}
  ],
  "watchlist_changes": [
    {"ticker": "PYPL", "action": "add"}
  ]
}
```

- `message` (required): The conversational text shown to the user
- `trades` (optional): Array of trades to auto-execute. Each trade goes through the same validation as manual trades (sufficient cash for buys, sufficient shares for sells)
- `watchlist_changes` (optional): Array of watchlist modifications

### Auto-Execution

Trades specified by the LLM execute automatically — no confirmation dialog. This is a deliberate design choice:
- It's a simulated environment with fake money, so the stakes are zero
- It creates an impressive, fluid demo experience
- It demonstrates agentic AI capabilities — the core theme of the course

If a trade fails validation (e.g., insufficient cash), the error is included in the chat response so the LLM can inform the user.

### System Prompt Guidance

The LLM should be prompted as "FinAlly, an AI trading assistant" with instructions to:
- Analyze portfolio composition, risk concentration, and P&L
- Suggest trades with reasoning
- Execute trades when the user asks or agrees
- Manage the watchlist proactively
- Be concise and data-driven in responses
- Always respond with valid structured JSON

### LLM Mock Mode

When `LLM_MOCK=true`, the backend returns deterministic mock responses instead of calling OpenRouter. This enables:
- Fast, free, reproducible E2E tests
- Development without an API key
- CI/CD pipelines

---

## 10. Frontend Design

### Layout

The frontend is a single-page application with a dense, terminal-inspired layout. The specific component architecture and layout system is up to the Frontend Engineer, but the UI should include these elements:

- **Watchlist panel** — grid/table of watched tickers with: ticker symbol, current price (flashing green/red on change), daily change %, and a sparkline mini-chart (accumulated from SSE since page load)
- **Main chart area** — larger chart for the currently selected ticker, with at minimum price over time. Clicking a ticker in the watchlist selects it here.
- **Portfolio heatmap** — treemap visualization where each rectangle is a position, sized by portfolio weight, colored by P&L (green = profit, red = loss)
- **P&L chart** — line chart showing total portfolio value over time, using data from `portfolio_snapshots`
- **Positions table** — tabular view of all positions: ticker, quantity, avg cost, current price, unrealized P&L, % change
- **Trade bar** — simple input area: ticker field, quantity field, buy button, sell button. Market orders, instant fill.
- **AI chat panel** — docked/collapsible sidebar. Message input, scrolling conversation history, loading indicator while waiting for LLM response. Trade executions and watchlist changes shown inline as confirmations.
- **Header** — portfolio total value (updating live), connection status indicator, cash balance

### Technical Notes

- Use `EventSource` for SSE connection to `/api/stream/prices`
- Canvas-based charting library preferred (Lightweight Charts or Recharts) for performance
- Price flash effect: on receiving a new price, briefly apply a CSS class with background color transition, then remove it
- All API calls go to the same origin (`/api/*`) — no CORS configuration needed
- Tailwind CSS for styling with a custom dark theme

---

## 11. Docker & Deployment

### Multi-Stage Dockerfile

```
Stage 1: Node 20 slim
  - Copy frontend/
  - npm install && npm run build (produces static export)

Stage 2: Python 3.12 slim
  - Install uv
  - Copy backend/
  - uv sync (install Python dependencies from lockfile)
  - Copy frontend build output into a static/ directory
  - Expose port 8000
  - CMD: uvicorn serving FastAPI app
```

FastAPI serves the static frontend files and all API routes on port 8000.

### Docker Volume

The SQLite database persists via a named Docker volume:

```bash
docker run -v finally-data:/app/db -p 8000:8000 --env-file .env finally
```

The `db/` directory in the project root maps to `/app/db` in the container. The backend writes `finally.db` to this path.

### Start/Stop Scripts

**`scripts/start_mac.sh`** (macOS/Linux):
- Builds the Docker image if not already built (or if `--build` flag passed)
- Runs the container with the volume mount, port mapping, and `.env` file
- Prints the URL to access the app
- Optionally opens the browser

**`scripts/stop_mac.sh`** (macOS/Linux):
- Stops and removes the running container
- Does NOT remove the volume (data persists)

**`scripts/start_windows.ps1`** / **`scripts/stop_windows.ps1`**: PowerShell equivalents for Windows.

All scripts should be idempotent — safe to run multiple times.

### Optional Cloud Deployment

The container is designed to deploy to AWS App Runner, Render, or any container platform. A Terraform configuration for App Runner may be provided in a `deploy/` directory as a stretch goal, but is not part of the core build.

---

## 12. Testing Strategy

### Unit Tests (within `frontend/` and `backend/`)

**Backend (pytest)**:
- Market data: simulator generates valid prices, GBM math is correct, Massive API response parsing works, both implementations conform to the abstract interface
- Portfolio: trade execution logic, P&L calculations, edge cases (selling more than owned, buying with insufficient cash, selling at a loss)
- LLM: structured output parsing handles all valid schemas, graceful handling of malformed responses, trade validation within chat flow
- API routes: correct status codes, response shapes, error handling

**Frontend (React Testing Library or similar)**:
- Component rendering with mock data
- Price flash animation triggers correctly on price changes
- Watchlist CRUD operations
- Portfolio display calculations
- Chat message rendering and loading state

### E2E Tests (in `test/`)

**Infrastructure**: A separate `docker-compose.test.yml` in `test/` that spins up the app container plus a Playwright container. This keeps browser dependencies out of the production image.

**Environment**: Tests run with `LLM_MOCK=true` by default for speed and determinism.

**Key Scenarios**:
- Fresh start: default watchlist appears, $10k balance shown, prices are streaming
- Add and remove a ticker from the watchlist
- Buy shares: cash decreases, position appears, portfolio updates
- Sell shares: cash increases, position updates or disappears
- Portfolio visualization: heatmap renders with correct colors, P&L chart has data points
- AI chat (mocked): send a message, receive a response, trade execution appears inline
- SSE resilience: disconnect and verify reconnection

---

## 13. Review Feedback — Questions, Clarifications & Simplifications

This section captures open questions and feedback after a doc review, intended to be resolved before downstream agents (portfolio, chat, frontend) lock in implementation choices. The market data subsystem is already complete (see `MARKET_DATA_SUMMARY.md`), so feedback there is informational only.

### A. Open Questions

**Trade execution**
1. **What is "current price" for a market order?** The latest `PriceCache` value? If the cache is stale (Massive free tier polls every 15s), a buy executes at a price up to 15 seconds old. Acceptable, but the spec should say so explicitly. Should `/api/portfolio/trade` reject if the cached timestamp is older than some threshold?
2. **Fractional shares — what's the UX?** The schema is `REAL`, so 0.0001 AAPL is allowed. Is there a minimum quantity? Decimal-place display? Or should v1 enforce integer quantities and add fractional later?
3. **Selling more than owned / buying with insufficient cash** — what does the API return? 400 with a structured error? The frontend needs to know how to render this, and the LLM needs the same shape so it can explain failures to the user.

**Watchlist**
4. **Adding an unknown ticker** — what happens if a user types `XYZQ`? Massive will return nothing; the simulator has no seed price. Reject up-front, or accept and show "no data"?
5. **Removing a ticker the user has a position in** — allowed? Today the spec implies yes (positions and watchlist are independent), but the UI should make this clear (positions table still shows it; watchlist no longer does).
6. **Does removing a ticker from the watchlist also stop polling/simulating it?** Section 6 says the data source covers tickers known to the system. Need to define whether tickers stick around because they're in `positions`, or are dropped as soon as the watchlist drops them.

**Chat / LLM**
7. **Conversation history window** — how many prior messages are sent in each prompt? Unbounded growth is a cost/latency risk. Suggest "last 20 messages" or "last 4k tokens, whichever is smaller."
8. **Trade safety guardrails** — should the backend reject LLM-proposed trades that exceed some sanity threshold (e.g., > 50% of cash in one order)? Today the spec auto-executes anything that passes basic validation. A model hallucination could plausibly spend the entire balance on one ticker.
9. **What action verbs are supported in `watchlist_changes`?** The example shows `"add"`. Confirm `"remove"` is the only other value.
10. **What if the LLM proposes a trade for a ticker not in the watchlist or not in the price cache?** Auto-add to watchlist? Reject? Return error so the LLM can apologize?
11. **How is "ask vs agree" disambiguated?** System prompt says "Execute trades when the user asks or agrees." Is this purely the LLM's judgment, or is there a backend rule (e.g., only execute when a previous assistant turn proposed the same trade)?
12. **`POST /api/chat` request shape** — is it just `{message: string}`? Does it return the new message ID, executed trades with prices, validation errors, etc.? Schema should be specified.
13. **Loading chat history on page reload** — there's no `GET /api/chat/history` endpoint. Either add one or document that chat starts blank each session.

**Portfolio history**
14. **`GET /api/portfolio/history`** — needs query parameters for time range (e.g., `?since=...&until=...&granularity=...`) or it returns all snapshots forever. After a few days of running, that's thousands of points.
15. **`portfolio_snapshots` retention** — the table grows unbounded at 1 row/30s = 2,880 rows/day. Suggest a downsampling job (keep 30s for last hour, 1m for last day, 1h for older) or a hard cap.

**Operational**
16. **What happens if `OPENROUTER_API_KEY` is missing/invalid and `LLM_MOCK=false`?** The chat endpoint will fail at request time. Should startup validate the key (with a `models.list` ping) and fail fast, or auto-flip to mock mode with a warning?
17. **Market hours** — real Massive prices are static after-hours. Should the simulator also pause overnight, or always run for demo punch?

### B. Inconsistencies to Resolve

1. **Volume strategy mismatch.** Section 4 says "the `db/` directory in the project root maps to `/app/db`" (a bind mount). Section 11's example uses `-v finally-data:/app/db` (a named Docker volume). Pick one. Bind mount is friendlier for dev (you can `sqlite3 db/finally.db` directly); named volume is cleaner for prod. Suggest bind mount for the start scripts and document named-volume as an alternative.
2. **SSE cadence vs price-change cadence.** Section 6 says SSE pushes every ~500ms, but Massive free tier only refreshes every 15s. The doc should distinguish "push frequency" (how often the server emits) from "refresh frequency" (how often the underlying value changes), and clarify that with Massive most of those ticks are duplicates. (The implementation already uses a version counter, so it's likely change-only — verify and document.)
3. **Background task count.** Section 3 implies one background task ("market data polling/sim"); Section 7 introduces a second (portfolio snapshots every 30s). Section 9 implicitly adds nothing for chat. Be explicit about all background tasks in one place.
4. **Charting library guidance is contradictory.** Section 10 says "Canvas-based charting library preferred (Lightweight Charts or Recharts)." Recharts is SVG-based, not canvas. Lightweight Charts is canvas. Pick one (Lightweight Charts seems aligned with the trading-terminal aesthetic and price/sparkline performance).
5. **Table naming.** `users_profile` is singular+singular hybrid; conventional SQL style is plural (`users`) or singular throughout. Minor, but the rest of the schema uses plural (`positions`, `trades`, `chat_messages`).

### C. Missing Details Worth Specifying

1. **Response shapes for every endpoint.** Each table row says "current positions, cash balance, total value, unrealized P&L" — but the JSON shape (field names, types, nesting) isn't specified. Lock this down so frontend and backend agents don't drift.
2. **SSE event shape.** Section 6 lists fields but doesn't show a sample event. Add a concrete `event: price\ndata: {...}\n\n` example.
3. **Error response convention.** RFC 7807 problem details? `{error, code, message}`? Whatever is chosen, document it once and reuse.
4. **Ticker validation rules.** Uppercase enforced? Length limits? Allowed characters? (Polygon/Massive accepts symbols like `BRK.B` — does the schema?)
5. **Indexes.** No indexes are specified beyond primary keys and uniqueness. At minimum: `trades(user_id, executed_at)`, `chat_messages(user_id, created_at)`, `portfolio_snapshots(user_id, recorded_at)`.
6. **Concurrency model.** SQLite + multiple SSE clients + background snapshot writer + trade execution — is everything serialized through a single async lock, or does each handler open its own connection? Document the chosen approach (WAL mode? `check_same_thread=False`?).
7. **`.dockerignore`.** Mentioned implicitly via gitignore but a separate `.dockerignore` is needed to keep `node_modules`, `__pycache__`, `.venv`, `db/`, etc. out of the build context.
8. **Healthcheck.** `/api/health` exists; the Dockerfile should include a `HEALTHCHECK` instruction that uses it.
9. **Frontend test framework.** Section 12 says "React Testing Library or similar" but doesn't pick a runner (Vitest vs Jest). Next.js 14+ defaults to Jest; Vitest is faster. Pick one.
10. **CI.** No mention of GitHub Actions or any CI config — is that out of scope, or to be added by a later agent?

### D. Simplification Opportunities

1. **Drop `users_profile` for v1.** A single global `cash_balance` could live in a 1-row `app_state` table (or even a JSON file), removing the `user_id` plumbing without losing real functionality. The current design pays the cost of multi-user (every query joins or filters by `user_id`) without any of the benefit. **Either commit to multi-user fully or drop the `user_id` columns.** The middle ground is the worst of both.
2. **Drop the Windows PowerShell scripts.** Most developers using Docker on Windows already run WSL2 (which executes `start_mac.sh` natively) or use Docker Desktop's GUI. Replace both pairs of scripts with a single `Makefile` (`make start`, `make stop`, `make logs`) — or, even simpler, just commit a one-line `docker compose up` command and let `docker-compose.yml` do the work. This removes ~4 files and a maintenance surface.
3. **Use `docker-compose.yml` as the primary entry point, not "optional."** A single `docker compose up` is the most universally understood "run this thing" command in 2026, works on Mac/Windows/Linux identically, handles env files, ports, and volumes declaratively, and eliminates the start/stop scripts entirely.
4. **Auto-enable `LLM_MOCK` when `OPENROUTER_API_KEY` is empty.** First-time users without an API key get a working app with canned responses, instead of a broken chat panel. Removes one source of "why doesn't this work?" confusion.
5. **Reconstruct portfolio history from trades + cached prices instead of `portfolio_snapshots`.** The trades table is append-only and authoritative; combined with current prices (and historical prices from Massive if available), the full history can be computed on demand. Removes one background task, one table, and the retention question. Tradeoff: querying becomes more expensive — but for a single-user demo with hundreds of trades max, that's fine.
6. **Drop `chat_messages.actions`.** Trades are already logged in the `trades` table with timestamps. Walk forward from the message's `created_at` to find executed actions, or annotate the assistant's `content` with action markers the frontend can parse. One less denormalized JSON column.
7. **Drop the heatmap from v1.** A treemap is genuinely complex (hierarchical layout, label fitting, animation on resize) and shines when there are 30+ positions. With 1-10 positions in a demo, a horizontal bar chart of position weights colored by P&L conveys the same information with a fraction of the implementation effort. Heatmap can be a v2 polish pass.
8. **Make the chat panel non-collapsible for v1.** Collapsibility adds animation, layout reflow, persisted state, and a keyboard shortcut to design. Fix it docked-right at a fixed width; ship faster.
9. **Skip integer-vs-fractional debate: enforce integer quantities.** Easier validation, cleaner numbers in the UI, no rounding bugs in P&L. Doesn't reduce demo value at all.
10. **Combine "default watchlist" and "default seed prices" lists.** Section 7 lists 10 default watchlist tickers; the simulator already has seed prices for these. Cross-reference them in one place to keep them in sync.
11. **Drop the Massive integration from the core deliverable.** The simulator is sufficient for a compelling demo, has correlation and shock events for drama, runs offline, and removes a paid-API dependency. Massive could move to a "stretch goal" doc. (The market data subsystem already supports this cleanly via the factory; this is purely a docs/scope question.)
12. **Drop the "Optional Cloud Deployment" paragraph.** It dilutes scope. If it ships, mention it in a `deploy/README.md`. If it doesn't, no one notices.
13. **Drop `RAW`/`TEXT` for ISO timestamps in favor of `INTEGER` Unix epoch.** Smaller, sortable, no parsing needed. Matter of taste, but TEXT timestamps tend to bite in unexpected ways (timezone, microsecond precision). If sticking with TEXT, document the format (`YYYY-MM-DDTHH:MM:SS.sssZ`).

### E. Out-of-Scope Decisions Worth Acknowledging

These are deliberately out of scope per the spec, but the document should call them out so reviewers don't assume oversight rather than choice:

- **No authentication / multi-user.** Schema has `user_id` plumbing but it's vestigial.
- **No order book, limit orders, stop-loss, options.** Market orders only.
- **No realistic transaction costs, slippage, or borrowing.** Instant fill at cache price, no fees, no margin.
- **No persistence of sparkline data across page reloads.** Chart fills in over time on each load.
- **No explicit handling of stock splits, dividends, or corporate actions.** (Especially relevant if Massive is enabled and a position spans an action.)
- **No rate limiting on `/api/chat` or anywhere else.** Trivially exploitable from `localhost`, which is fine for a single-user local app.
