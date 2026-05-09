# Market Data Interface

Unified Python API for retrieving live and end-of-day stock prices in FinAlly. One abstract interface, two implementations: a **simulator** (default — see `MARKET_SIMULATOR.md`) and a **Massive client** (when `MASSIVE_API_KEY` is set — see `MASSIVE_API.md`). Everything downstream — SSE streaming, portfolio valuation, trade execution — is source-agnostic.

---

## 1. Design goals

1. **One interface, two implementations.** Downstream code never imports `simulator` or `massive_client` — only the abstract base.
2. **Push, don't pull.** Data sources write into a shared `PriceCache` on their own schedule. Consumers read from the cache. No polling on the hot path.
3. **Async lifecycle.** Single `start(tickers)` to spin up the background producer, dynamic `add_ticker` / `remove_ticker` for watchlist changes, single `stop()` for shutdown.
4. **Single-process, multi-reader.** Many SSE clients, the trade endpoint, and the snapshot job all read the same in-memory cache concurrently. The cache is thread-safe.
5. **Selection by environment.** A factory inspects `MASSIVE_API_KEY` at startup. Unit tests construct sources directly and never go through the factory.

---

## 2. Architecture

```
┌──────────────────────────┐
│   MarketDataSource (ABC) │       (interface.py)
└─────────────┬────────────┘
              │
   ┌──────────┴───────────┐
   │                      │
┌──┴───────────────┐  ┌──┴────────────────┐
│ SimulatorDataSrc │  │ MassiveDataSource │
│ (GBM in-process) │  │ (REST poller)     │
└────────┬─────────┘  └─────────┬─────────┘
         │                      │
         └──────────┬───────────┘
                    ▼
            ┌─────────────┐
            │ PriceCache  │      (thread-safe, in-memory)
            └──────┬──────┘
                   │
         ┌─────────┼──────────┬──────────────┐
         ▼         ▼          ▼              ▼
    SSE stream  Trade exec  Portfolio val  Snapshot job
```

The **producer side** (a single background task) owns the rate of writes — 500 ms ticks for the simulator, 15 s polls for Massive. The **consumer side** is read-only: SSE streamers tail the cache's `version` counter, the trade endpoint reads on demand, the portfolio valuator and snapshot job read on their own cadence.

---

## 3. Module layout

```
backend/app/market/
├── __init__.py        # Public API surface (re-exports)
├── models.py          # PriceUpdate dataclass
├── interface.py       # MarketDataSource ABC
├── cache.py           # PriceCache
├── seed_prices.py     # Default tickers, GBM params, correlation groups
├── simulator.py       # GBMSimulator + SimulatorDataSource
├── massive_client.py  # MassiveDataSource
├── factory.py         # create_market_data_source()
└── stream.py          # FastAPI SSE router (consumer of PriceCache)
```

Public surface (re-exported from `app.market`):

```python
from app.market import (
    PriceUpdate,
    PriceCache,
    MarketDataSource,
    create_market_data_source,
    create_stream_router,
)
```

---

## 4. Data model

```python
# models.py
from dataclasses import dataclass, field
import time

@dataclass(frozen=True, slots=True)
class PriceUpdate:
    """Immutable snapshot of one ticker at one moment."""
    ticker: str
    price: float
    previous_price: float
    timestamp: float = field(default_factory=time.time)   # Unix seconds

    @property
    def change(self) -> float:
        return round(self.price - self.previous_price, 4)

    @property
    def change_percent(self) -> float:
        if self.previous_price == 0:
            return 0.0
        return round((self.price - self.previous_price) / self.previous_price * 100, 4)

    @property
    def direction(self) -> str:
        if self.price > self.previous_price: return "up"
        if self.price < self.previous_price: return "down"
        return "flat"

    def to_dict(self) -> dict: ...
```

This is the **only** type that crosses the market-data boundary. Frontend, portfolio code, and the LLM context builder all consume `PriceUpdate` objects (or their `to_dict()` form for SSE).

`previous_price` is the price from the previous cache write — useful for flash animations and direction arrows. It is **not** "previous trading day's close." For end-of-day comparisons, downstream code calls Massive's `prev_day.close` directly via a separate path (or the simulator returns its own seed price as a synthetic prev close).

---

## 5. Abstract interface

```python
# interface.py
from abc import ABC, abstractmethod

class MarketDataSource(ABC):
    """Producer of price updates. Writes into a shared PriceCache on its own schedule."""

    @abstractmethod
    async def start(self, tickers: list[str]) -> None:
        """Start the background producer for the given initial tickers.
        Must be called exactly once before any add/remove. Idempotent calls are undefined."""

    @abstractmethod
    async def stop(self) -> None:
        """Stop the producer and release resources. Safe to call multiple times."""

    @abstractmethod
    async def add_ticker(self, ticker: str) -> None:
        """Add a ticker to the active set. No-op if already present.
        Implementations should normalize (uppercase, strip)."""

    @abstractmethod
    async def remove_ticker(self, ticker: str) -> None:
        """Remove a ticker from the active set AND from the PriceCache.
        No-op if not present."""

    @abstractmethod
    def get_tickers(self) -> list[str]:
        """Current active ticker list."""
```

Rules every implementation must obey:
- Writes to the cache **only** via `cache.update(ticker, price, timestamp=...)`.
- On `remove_ticker`, also call `cache.remove(ticker)` so consumers see the ticker disappear.
- Long-running work runs in an `asyncio.Task` started in `start()` and cancelled in `stop()`. `stop()` must `await` the cancelled task to suppress `CancelledError`.
- Synchronous I/O (e.g. the Massive REST client) must run via `asyncio.to_thread`.
- Exceptions from the producer loop must be caught and logged — never let a transient failure kill the task.

---

## 6. Price cache

Single in-memory store, written by exactly one producer, read by many consumers.

```python
# cache.py
from threading import Lock
import time

class PriceCache:
    def __init__(self) -> None:
        self._prices: dict[str, PriceUpdate] = {}
        self._lock = Lock()
        self._version: int = 0      # bumped on every write — cheap change detection

    def update(self, ticker: str, price: float, timestamp: float | None = None) -> PriceUpdate:
        with self._lock:
            ts = timestamp if timestamp is not None else time.time()
            prev = self._prices.get(ticker)
            previous_price = prev.price if prev else price
            update = PriceUpdate(
                ticker=ticker,
                price=round(price, 2),
                previous_price=round(previous_price, 2),
                timestamp=ts,
            )
            self._prices[ticker] = update
            self._version += 1
            return update

    def get(self, ticker: str) -> PriceUpdate | None: ...
    def get_price(self, ticker: str) -> float | None: ...
    def get_all(self) -> dict[str, PriceUpdate]: ...
    def remove(self, ticker: str) -> None: ...

    @property
    def version(self) -> int: ...
```

**Why a regular `threading.Lock` and not `asyncio.Lock`?** Writes happen from a thread (the Massive client runs synchronously via `to_thread`). The lock has to span both async and sync writers; `threading.Lock` does, `asyncio.Lock` doesn't.

**Why a version counter?** SSE streamers want to push only on actual change. Each consumer remembers the version it last sent and emits the diff when the version advances. No timestamp comparison, no diffing — O(1).

---

## 7. Factory

```python
# factory.py
import os
from .cache import PriceCache
from .interface import MarketDataSource

def create_market_data_source(price_cache: PriceCache) -> MarketDataSource:
    api_key = os.environ.get("MASSIVE_API_KEY", "").strip()
    if api_key:
        from .massive_client import MassiveDataSource
        return MassiveDataSource(api_key=api_key, price_cache=price_cache)
    from .simulator import SimulatorDataSource
    return SimulatorDataSource(price_cache=price_cache)
```

Two design choices worth calling out:
- **`.strip()` matters.** A `.env` line like `MASSIVE_API_KEY=` (empty) or with stray whitespace must not be treated as "set."
- **Imports are lazy.** Importing `massive_client` triggers `import massive` (the SDK). When using the simulator we don't want to require `massive` to be importable. (In our `pyproject.toml` it's a real dependency, but the laziness future-proofs against making it optional.)

---

## 8. Simulator implementation

Full design in `MARKET_SIMULATOR.md`. Sketch of the `MarketDataSource` wrapper:

```python
# simulator.py
class SimulatorDataSource(MarketDataSource):
    def __init__(self, price_cache: PriceCache, update_interval: float = 0.5):
        self._cache = price_cache
        self._interval = update_interval
        self._sim: GBMSimulator | None = None
        self._task: asyncio.Task | None = None

    async def start(self, tickers: list[str]) -> None:
        self._sim = GBMSimulator(tickers=tickers)
        # Seed cache so SSE has data on the first frame
        for t in tickers:
            self._cache.update(t, self._sim.get_price(t))
        self._task = asyncio.create_task(self._run_loop(), name="simulator-loop")

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try: await self._task
            except asyncio.CancelledError: pass
        self._task = None

    async def _run_loop(self) -> None:
        while True:
            try:
                for t, p in self._sim.step().items():
                    self._cache.update(t, p)
            except Exception:
                logger.exception("simulator step failed")
            await asyncio.sleep(self._interval)
```

---

## 9. Massive implementation

Full API reference in `MASSIVE_API.md`. Sketch:

```python
# massive_client.py
from massive import RESTClient
from massive.rest.models import SnapshotMarketType

class MassiveDataSource(MarketDataSource):
    def __init__(self, api_key: str, price_cache: PriceCache, poll_interval: float = 15.0):
        self._api_key = api_key
        self._cache = price_cache
        self._interval = poll_interval
        self._tickers: list[str] = []
        self._client: RESTClient | None = None
        self._task: asyncio.Task | None = None

    async def start(self, tickers: list[str]) -> None:
        self._client = RESTClient(api_key=self._api_key)
        self._tickers = [t.upper().strip() for t in tickers]
        await self._poll_once()                              # fill cache before SSE arrives
        self._task = asyncio.create_task(self._poll_loop(), name="massive-poller")

    async def _poll_once(self) -> None:
        if not self._tickers or not self._client: return
        try:
            snaps = await asyncio.to_thread(
                self._client.get_snapshot_all,
                market_type=SnapshotMarketType.STOCKS,
                tickers=self._tickers,
            )
        except Exception as e:
            logger.error("Massive poll failed: %s", e)
            return
        for s in snaps:
            try:
                self._cache.update(
                    ticker=s.ticker,
                    price=s.last_trade.price,
                    timestamp=s.last_trade.sip_timestamp / 1e9,   # ns → s
                )
            except (AttributeError, TypeError):
                continue        # malformed entry — skip, don't break the batch
```

Key behaviors:
- **Immediate first poll** so the SSE endpoint never serves an empty cache to the first connecting client.
- **Per-snapshot try/except** so one bad entry doesn't drop the whole batch.
- **Outer try/except** so 401 / 429 / network errors retry on the next interval instead of killing the task.
- **`add_ticker` is just a list mutation** — the next poll picks it up. No special-case immediate fetch (a 15 s wait once is the worst case).

---

## 10. Lifecycle wiring (in FastAPI)

```python
# app/main.py
from fastapi import FastAPI
from app.market import PriceCache, create_market_data_source, create_stream_router

DEFAULT_TICKERS = ["AAPL", "GOOGL", "MSFT", "AMZN", "TSLA",
                   "NVDA", "META", "JPM", "V", "NFLX"]

price_cache = PriceCache()
market = create_market_data_source(price_cache)

app = FastAPI()
app.include_router(create_stream_router(price_cache))

@app.on_event("startup")
async def _startup():
    initial = load_watchlist_from_db() or DEFAULT_TICKERS
    await market.start(initial)

@app.on_event("shutdown")
async def _shutdown():
    await market.stop()

# Watchlist mutation
@app.post("/api/watchlist")
async def add_ticker(req: TickerReq):
    await market.add_ticker(req.ticker)
    ...
```

---

## 11. Consumer patterns

**SSE stream (push only on cache change):**

```python
async def event_stream(cache: PriceCache):
    last_version = -1
    while True:
        if cache.version != last_version:
            last_version = cache.version
            payload = {t: u.to_dict() for t, u in cache.get_all().items()}
            yield f"event: prices\ndata: {json.dumps(payload)}\n\n"
        await asyncio.sleep(0.25)
```

**Trade execution (pull current price):**

```python
update = price_cache.get(ticker)
if update is None or time.time() - update.timestamp > STALE_THRESHOLD_SECONDS:
    raise HTTPException(503, "no recent price")
fill_price = update.price
```

**Portfolio valuation (snapshot all):**

```python
prices = price_cache.get_all()
total = cash + sum(pos.quantity * prices[pos.ticker].price for pos in positions if pos.ticker in prices)
```

---

## 12. Testing strategy

| Surface | Approach |
|---|---|
| `PriceCache` | unit tests (`test_cache.py`) — direct calls, version counter assertions |
| `PriceUpdate` | unit tests — derived properties (`change`, `direction`) |
| `GBMSimulator` | unit tests — math invariants (prices > 0, distribution shape, correlation rebuild) |
| `SimulatorDataSource` | unit tests — start/stop/add/remove + cache integration |
| `MassiveDataSource` | unit tests with mocked `_fetch_snapshots` — error paths, ticker normalization, timestamp conversion |
| `factory` | unit tests — env var present/absent/empty/whitespace |
| End-to-end | Playwright tests run with the simulator only (no API key required in CI) |

The interface is small enough that a fake third implementation in tests is one file:

```python
class FakeSource(MarketDataSource):
    async def start(self, tickers): self._tickers = list(tickers)
    async def stop(self): pass
    async def add_ticker(self, t): self._tickers.append(t)
    async def remove_ticker(self, t): self._tickers.remove(t)
    def get_tickers(self): return list(self._tickers)
```

This makes downstream code (chat agent, portfolio service) testable without touching either real implementation.

---

## 13. Things explicitly out of scope

- **Multi-source aggregation.** No "use Massive when fresh, fall back to simulator when stale" — pick one at startup, run it for the lifetime of the process.
- **Historical back-fill of sparklines.** Sparklines accumulate from the SSE stream after page load. Adding a "fetch last 60 minutes" call is a future enhancement.
- **Per-user watchlists in the cache.** The cache is global because the watchlist is global. When/if multi-user lands, the cache becomes the union of all users' tickers and the per-user view is filtered at read time.
- **Cross-process or distributed caching.** Single FastAPI process. If we ever scale out, the cache becomes Redis and the producer becomes a sidecar.
