# Massive API Reference

Reference for the **Massive** market-data API (formerly Polygon.io) as used in FinAlly. Covers only the endpoints we actually need: real-time prices for many tickers in one call, plus end-of-day OHLC. Other endpoints (options, news, fundamentals, websockets) are out of scope.

> The API was rebranded from Polygon.io to Massive. The hosts `polygon.io` / `api.polygon.io` 301-redirect to `massive.com` / `api.massive.com`, and the official `polygon-api-client` package was renamed to `massive` on PyPI. URLs, JSON shapes and Python method names are unchanged.

---

## 1. Basics

| | |
|---|---|
| Base URL | `https://api.massive.com` |
| Authentication | API key — either `?apiKey=<KEY>` query param or `Authorization: Bearer <KEY>` header |
| Python client | `massive` on PyPI (Python ≥ 3.9) — handles auth automatically |
| Account dashboard | `https://massive.com/dashboard/api-keys` |

### Rate limits

| Tier | Limit | FinAlly poll interval |
|---|---|---|
| Free | 5 requests/minute | 15 s |
| Stocks Starter | unmetered (recommended ≤ 100 req/s) | 2–5 s |
| Higher tiers | unmetered | 1–2 s |

The free tier is the binding constraint. Because we fetch **all** watched tickers in one call (see §2.1), 4 polls/minute keeps us safely under the limit with headroom for ad-hoc requests.

### Install

```bash
uv add massive
# or
pip install -U massive
```

### Client initialization

```python
from massive import RESTClient

# Pass key explicitly (preferred — we already read .env)
client = RESTClient(api_key=os.environ["MASSIVE_API_KEY"])

# Optional: enable wire-level debug output
client = RESTClient(api_key=key, trace=True, verbose=True)
```

The client is **synchronous** — it uses `urllib3` under the hood. We always invoke it via `asyncio.to_thread(...)` so the FastAPI event loop is never blocked.

---

## 2. Endpoints used by FinAlly

### 2.1 Full-market snapshot (the one we live on)

Returns the latest trade, latest quote, today's running OHLC, and the previous day's OHLC for **many tickers in a single request**. This is what we poll every 15 s — one HTTP call gets prices for the entire watchlist.

**HTTP**

```
GET /v2/snapshot/locale/us/markets/stocks/tickers?tickers=AAPL,GOOGL,MSFT
```

| Param | Type | Required | Notes |
|---|---|---|---|
| `tickers` | comma-separated string | optional | omit / empty → returns all ~10,000 US stocks |
| `include_otc` | bool | optional | default `false` |

**Python**

```python
from massive import RESTClient
from massive.rest.models import SnapshotMarketType

client = RESTClient(api_key=KEY)

snapshots = client.get_snapshot_all(
    market_type=SnapshotMarketType.STOCKS,
    tickers=["AAPL", "GOOGL", "MSFT", "AMZN", "TSLA"],
)

for snap in snapshots:
    print(f"{snap.ticker}  ${snap.last_trade.price:>8.2f}  "
          f"day Δ {snap.todays_change:+.2f} ({snap.todays_change_percent:+.2f}%)  "
          f"prev close ${snap.prev_day.close:.2f}")
```

**Returned object** (`TickerSnapshot`)

```
ticker:                  str          # "AAPL"
todays_change:           float        # current_price - prev_day_close
todays_change_percent:   float        # signed percent
updated:                 int          # nanoseconds since Unix epoch (last update)
fair_market_value:       float|None   # FMV (paid plans)

day:        Agg          # today's running OHLCV (resets at market open)
prev_day:   Agg          # yesterday's final OHLCV — use prev_day.close as the EOD price
min:        MinuteSnapshot   # current minute bar
last_trade: LastTrade    # most recent trade — primary "current price" source
last_quote: LastQuote    # most recent NBBO bid/ask
```

```
Agg:                LastTrade:               LastQuote:
  open                price                    bid_price
  high                size                     bid_size
  low                 sip_timestamp            ask_price
  close               exchange                 ask_size
  volume              conditions (list[int])   sip_timestamp
  vwap                id                       conditions
  timestamp (ms)      tape
  transactions
```

**Field mapping** (Python attr → JSON key, since the wire format uses single-letter keys):

| Python attr | JSON key | Notes |
|---|---|---|
| `last_trade.price` | `lastTrade.p` | use this as "current price" |
| `last_trade.size` | `lastTrade.s` | shares |
| `last_trade.sip_timestamp` | `lastTrade.t` | **nanoseconds** (not ms) since epoch |
| `last_quote.bid_price` / `ask_price` | `lastQuote.p` / `P` | |
| `prev_day.close` | `prevDay.c` | end-of-day price for yesterday |
| `day.open` / `high` / `low` / `close` | `day.o/h/l/c` | running today |
| `todays_change_percent` | `todaysChangePerc` | top-level, not nested under `day` |

Common pitfalls:
- `last_trade.sip_timestamp` is **nanoseconds**. To convert: `seconds = ts / 1e9`. (The `t` field on bar/aggregate objects is **milliseconds** — different precision in different shapes.)
- During pre-market and after-hours, `day.*` may still reflect yesterday's session — guard against zero/None opens.
- Snapshot data is cleared daily at **00:00 ET** and repopulates from ~04:00 ET as exchanges report. Fields are `None` between those times.
- `prev_day.close` is your reliable "end-of-day" price for yesterday once the market closes and SIP processes settle.

### 2.2 Single-ticker snapshot

Same fields as §2.1, for a single symbol. We use this only for an ad-hoc detail view if needed — the watchlist always uses the multi-ticker endpoint.

```
GET /v2/snapshot/locale/us/markets/stocks/tickers/{ticker}
```

```python
snap = client.get_snapshot_ticker(
    market_type=SnapshotMarketType.STOCKS,
    ticker="AAPL",
)
print(snap.last_trade.price, snap.last_quote.bid_price, snap.last_quote.ask_price)
```

### 2.3 Previous-day bar (true end-of-day)

The most reliable EOD source. Returns final OHLCV for the most recent completed trading session.

```
GET /v2/aggs/ticker/{ticker}/prev?adjusted=true
```

```python
prev = client.get_previous_close_agg(ticker="AAPL", adjusted=True)
# prev is a list with exactly one PreviousCloseAgg
bar = prev[0]
print(f"{bar.ticker}  O={bar.open}  H={bar.high}  L={bar.low}  C={bar.close}  V={bar.volume}")
```

`PreviousCloseAgg` fields: `ticker`, `open`, `high`, `low`, `close`, `volume`, `vwap`, `timestamp` (ms).

The `adjusted=True` default applies stock-split adjustments. Pass `adjusted=False` if you need raw historical prices.

### 2.4 Custom-bar aggregates (historical chart data)

Stretch use only — for filling historical sparklines or a detail-chart back-fill. Not required for the live trading flow.

```
GET /v2/aggs/ticker/{ticker}/range/{multiplier}/{timespan}/{from}/{to}
```

| Path part | Example values |
|---|---|
| `multiplier` | `1`, `5`, `15` |
| `timespan` | `minute`, `hour`, `day`, `week`, `month` |
| `from` / `to` | `YYYY-MM-DD` or Unix-ms timestamp |

| Query param | Default | Notes |
|---|---|---|
| `adjusted` | `true` | split-adjust |
| `sort` | `asc` | `asc` or `desc` |
| `limit` | `5000` | max `50000` |

```python
# Last 60 trading days, daily bars
bars = list(client.list_aggs(
    ticker="AAPL",
    multiplier=1,
    timespan="day",
    from_="2026-02-01",
    to="2026-05-09",
    adjusted=True,
    sort="asc",
    limit=200,
))

for b in bars:
    print(b.timestamp, b.open, b.high, b.low, b.close, b.volume)
```

`list_aggs` returns an **iterator** that pages automatically. Each `Agg` has `open`, `high`, `low`, `close`, `volume`, `vwap`, `timestamp` (ms), `transactions`.

### 2.5 Last trade / last quote (fallback)

Standalone endpoints. Prefer the multi-ticker snapshot (§2.1) — these only exist as a fallback if a single ticker is missing from the snapshot response.

```python
trade = client.get_last_trade("AAPL")    # → LastTrade
quote = client.get_last_quote("AAPL")    # → LastQuote
```

Note: the standalone `/v2/last/trade/{ticker}` returns `t` in **nanoseconds**, matching the model's `sip_timestamp`.

---

## 3. Polling pattern (the only thing FinAlly really does)

```python
import asyncio
from massive import RESTClient
from massive.rest.models import SnapshotMarketType

class MassivePoller:
    def __init__(self, api_key: str, cache, get_tickers, interval: float = 15.0):
        self._client = RESTClient(api_key=api_key)
        self._cache = cache
        self._get_tickers = get_tickers
        self._interval = interval

    async def run(self):
        while True:
            await self._poll_once()
            await asyncio.sleep(self._interval)

    async def _poll_once(self):
        tickers = self._get_tickers()
        if not tickers:
            return
        try:
            snaps = await asyncio.to_thread(
                self._client.get_snapshot_all,
                market_type=SnapshotMarketType.STOCKS,
                tickers=tickers,
            )
        except Exception as e:
            log.warning("Massive poll failed: %s", e)   # 401/429/5xx — just retry next tick
            return

        for s in snaps:
            if s.last_trade and s.last_trade.price:
                self._cache.update(
                    ticker=s.ticker,
                    price=s.last_trade.price,
                    timestamp=s.last_trade.sip_timestamp / 1e9,   # ns → s
                )
```

Three properties make this safe under load:
1. **One HTTP call per poll**, regardless of watchlist size (up to ~250 tickers per request — well above any plausible watchlist).
2. **Exception-swallowing loop** — a transient 429 or network blip skips one cycle, doesn't kill the task.
3. **Synchronous client run in a thread** — no event-loop blocking.

---

## 4. Errors

| Status | Meaning | What we do |
|---|---|---|
| `200` | OK | parse |
| `401` | bad / missing key | log error, keep retrying — env may be wrong, user can fix without restart |
| `403` | endpoint not in plan | log once, give up on that endpoint (don't spam) |
| `429` | rate limit | sleep one extra interval, then continue |
| `5xx` | server | client retries 3× internally; if still failing, log + skip cycle |

The `massive` client raises `massive.exceptions.AuthError` for `401/403` and `massive.exceptions.BadResponse` for other non-2xx.

---

## 5. Things we deliberately do **not** use

- **WebSocket** (`WebSocketClient`) — adds reconnect/backpressure complexity and offers no demo benefit over 15-second polling for a 10-ticker watchlist. Available if a future tier upgrade makes second-by-second updates worthwhile.
- **Options / forex / crypto / indices** — out of scope.
- **News, fundamentals, technical indicators** — the LLM does its analysis from price + portfolio context only.
- **Trades/quotes streaming endpoints** — tick-level data is unnecessary for a market-order simulator.

---

## 6. References

- Full-market snapshot — https://massive.com/docs/rest/stocks/snapshots/full-market-snapshot
- Single-ticker snapshot — https://massive.com/docs/rest/stocks/snapshots/single-ticker-snapshot
- Previous-day bar — https://massive.com/docs/rest/stocks/aggregates/previous-day-bar
- Custom bars (aggregates) — https://massive.com/docs/rest/stocks/aggregates/custom-bars
- Last trade — https://massive.com/docs/rest/stocks/trades-quotes/last-trade
- Python client repo — https://github.com/massive-com/client-python
- Endpoint index — https://massive.com/docs/rest/llms.txt
