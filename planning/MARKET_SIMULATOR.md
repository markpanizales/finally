# Market Simulator

Approach and code structure for the **default** market-data backend in FinAlly — used whenever `MASSIVE_API_KEY` is unset. It produces realistic, correlated, continuously-updating stock prices with no external dependencies, so the demo runs offline and out-of-the-box.

> Implements the `MarketDataSource` interface defined in `MARKET_INTERFACE.md`. The simulator only knows how to compute the next price; the `SimulatorDataSource` wrapper drives it on an asyncio loop and writes to the shared `PriceCache`.

---

## 1. Goals

1. **Look real.** Prices move continuously, never go negative, exhibit the lognormal distribution and rough volatility profile of actual stocks.
2. **Move together.** Tech stocks rise and fall together; finance does its own thing; TSLA is uncorrelated. The dashboard shouldn't look like 10 independent random walks.
3. **Be dramatic.** Occasional sharp moves keep the visual interesting during demos.
4. **Be cheap.** Sub-millisecond per tick for 10–50 tickers — the loop runs at 500 ms cadence and we don't want it to be the bottleneck.
5. **Be deterministic-friendly.** Optional seed control for reproducible tests.

---

## 2. Math: Geometric Brownian Motion

GBM is the standard model used in Black-Scholes. It's a multiplicative random walk in log-price space:

```
S(t + dt) = S(t) · exp( (μ − ½σ²)·dt + σ·√dt · Z )
```

| Symbol | Meaning | Typical value |
|---|---|---|
| `S(t)` | current price | starts at seed price |
| `μ` (mu) | annualized drift / expected return | 0.03 – 0.08 |
| `σ` (sigma) | annualized volatility | 0.17 – 0.50 |
| `dt` | time step as a fraction of a trading year | ~8.48 × 10⁻⁸ |
| `Z` | standard normal random variable, possibly correlated | drawn each tick |

Why these properties matter:
- **`exp(...)` is always positive** → prices can't go negative. ✓
- **`(μ − ½σ²)` is the Itô correction** — without it, simulated paths drift slightly upward purely from compounding noise.
- **`σ·√dt` scales the noise to the timestep** — so a 500 ms tick of a 22 %-vol stock gives sub-cent moves on a $200 stock, while a TSLA-like 50 %-vol stock gives ~3× larger moves at the same price.

### Choosing `dt`

We tick every 500 ms. A trading year is 252 days × 6.5 hours × 3600 s = **5,896,800 seconds**.

```python
TRADING_SECONDS_PER_YEAR = 252 * 6.5 * 3600     # 5,896,800
DEFAULT_DT = 0.5 / TRADING_SECONDS_PER_YEAR     # ≈ 8.48 × 10⁻⁸
```

This `dt` is intentionally small. Per-tick moves accumulate — over ~13,000 ticks/day (one full simulated trading day) the price drifts the right amount on average.

---

## 3. Correlation

Independent random walks look wrong: real stocks move together. We use a **Cholesky decomposition** of a fixed correlation matrix to generate correlated draws.

Given a positive-semi-definite correlation matrix `C`, compute `L = cholesky(C)` once (rebuild only when tickers are added/removed). Each tick:

```python
z_independent = np.random.standard_normal(n)   # n iid N(0,1)
z_correlated  = L @ z_independent              # correlated N(0,1)^n
```

`z_correlated` then plays the role of `Z` per ticker in the GBM step.

### Sector groups and pairwise correlations

| Group | Tickers | Intra-group ρ |
|---|---|---|
| Tech | AAPL, GOOGL, MSFT, AMZN, META, NVDA, NFLX | 0.6 |
| Finance | JPM, V | 0.5 |
| TSLA | TSLA | — (treated separately) |
| Cross-sector / unknown | everything else | 0.3 |

**TSLA is special**: nominally a tech/auto stock, but in practice it does its own thing. Pairwise correlation 0.3 with everything keeps it from dragging the tech group around.

The matrix is built pairwise:

```python
def pairwise_correlation(t1: str, t2: str) -> float:
    if t1 == "TSLA" or t2 == "TSLA":          return 0.3
    if t1 in TECH and t2 in TECH:              return 0.6
    if t1 in FINANCE and t2 in FINANCE:        return 0.5
    return 0.3                                 # cross-sector / unknown
```

The diagonal is 1. The matrix is symmetric. With these values it's always positive semi-definite — Cholesky won't fail. (If someone changes the correlations, `numpy.linalg.cholesky` will raise; the test suite catches this.)

When tickers are added or removed mid-session, the matrix and its decomposition are rebuilt. Cost is O(n²) for the matrix and O(n³) for Cholesky, but n < 50 and watchlist mutations are rare.

---

## 4. Random shock events

Pure GBM is too smooth for a live trading-terminal demo — it looks lifeless. So each tick, each ticker has a small probability of an additional sharp move:

```python
EVENT_PROBABILITY = 0.001    # 0.1 % per tick per ticker

if random.random() < EVENT_PROBABILITY:
    magnitude = random.uniform(0.02, 0.05)        # 2–5 %
    sign = random.choice([-1, 1])
    price *= 1 + sign * magnitude
```

Expected event rate with 10 tickers at 2 ticks/sec: **~one event every 50 s somewhere in the watchlist** — just often enough to keep the eye moving without feeling cartoonish. Tunable via constructor arg.

---

## 5. Seed prices and per-ticker parameters

Realistic seeds (the simulator never claims to be at "today's" price — it's a fresh GBM path starting from these values).

```python
# seed_prices.py
SEED_PRICES: dict[str, float] = {
    "AAPL": 190.00, "GOOGL": 175.00, "MSFT": 420.00, "AMZN": 185.00,
    "TSLA": 250.00, "NVDA": 800.00, "META": 500.00, "JPM": 195.00,
    "V":    280.00, "NFLX": 600.00,
}

# Annualized GBM parameters per ticker
TICKER_PARAMS: dict[str, dict[str, float]] = {
    "AAPL":  {"sigma": 0.22, "mu": 0.05},
    "GOOGL": {"sigma": 0.25, "mu": 0.05},
    "MSFT":  {"sigma": 0.20, "mu": 0.05},
    "AMZN":  {"sigma": 0.28, "mu": 0.05},
    "TSLA":  {"sigma": 0.50, "mu": 0.03},   # high vol, modest drift
    "NVDA":  {"sigma": 0.40, "mu": 0.08},   # high vol, strong drift
    "META":  {"sigma": 0.30, "mu": 0.05},
    "JPM":   {"sigma": 0.18, "mu": 0.04},   # bank — low vol
    "V":     {"sigma": 0.17, "mu": 0.04},   # payments — low vol
    "NFLX":  {"sigma": 0.35, "mu": 0.05},
}

DEFAULT_PARAMS = {"sigma": 0.25, "mu": 0.05}     # for tickers added at runtime
```

A ticker added dynamically (e.g., the LLM puts `PYPL` on the watchlist) gets a random seed price between $50 and $300 plus the default params.

---

## 6. `GBMSimulator` — the math kernel

Single-purpose class: holds prices, advances them by one step, knows nothing about asyncio, caches, or watchlists.

```python
# simulator.py
class GBMSimulator:
    """Geometric Brownian Motion price generator with correlated draws."""

    TRADING_SECONDS_PER_YEAR = 252 * 6.5 * 3600
    DEFAULT_DT = 0.5 / TRADING_SECONDS_PER_YEAR

    def __init__(self, tickers: list[str], dt: float = DEFAULT_DT,
                 event_probability: float = 0.001):
        self._dt = dt
        self._event_prob = event_probability
        self._tickers: list[str] = []
        self._prices: dict[str, float] = {}
        self._params: dict[str, dict[str, float]] = {}
        self._cholesky: np.ndarray | None = None

        for t in tickers:
            self._add_ticker_internal(t)
        self._rebuild_cholesky()

    def step(self) -> dict[str, float]:
        n = len(self._tickers)
        if n == 0: return {}

        z_indep = np.random.standard_normal(n)
        z = self._cholesky @ z_indep if self._cholesky is not None else z_indep

        result: dict[str, float] = {}
        for i, t in enumerate(self._tickers):
            mu = self._params[t]["mu"]
            sigma = self._params[t]["sigma"]
            drift = (mu - 0.5 * sigma ** 2) * self._dt
            diffusion = sigma * math.sqrt(self._dt) * z[i]
            self._prices[t] *= math.exp(drift + diffusion)

            if random.random() < self._event_prob:
                shock = random.uniform(0.02, 0.05) * random.choice([-1, 1])
                self._prices[t] *= 1 + shock

            result[t] = round(self._prices[t], 2)
        return result

    def add_ticker(self, ticker: str) -> None: ...        # rebuilds cholesky
    def remove_ticker(self, ticker: str) -> None: ...     # rebuilds cholesky
    def get_price(self, ticker: str) -> float | None: ...
    def get_tickers(self) -> list[str]: ...
    def _rebuild_cholesky(self) -> None: ...
```

Performance notes:
- `step()` is the hot path. Vectorize the matrix multiply (one `np.dot`) but keep the per-ticker loop in pure Python — for n ≤ 50, the constant factor on the numpy call dominates anything else.
- Don't re-seed the RNG each call. `random` and `numpy.random` keep state implicitly; we want continuous paths, not fresh ones every tick.
- The `round(..., 2)` is cosmetic — internal `self._prices[t]` keeps full precision so rounding error doesn't accumulate.

---

## 7. `SimulatorDataSource` — the async wrapper

Connects the kernel to the rest of the system: drives `step()` on a 500 ms loop and writes results to the `PriceCache`.

```python
class SimulatorDataSource(MarketDataSource):
    def __init__(self, price_cache: PriceCache,
                 update_interval: float = 0.5,
                 event_probability: float = 0.001):
        self._cache = price_cache
        self._interval = update_interval
        self._event_prob = event_probability
        self._sim: GBMSimulator | None = None
        self._task: asyncio.Task | None = None

    async def start(self, tickers: list[str]) -> None:
        self._sim = GBMSimulator(tickers=tickers, event_probability=self._event_prob)
        # Seed the cache so SSE has data on the first frame
        for t in tickers:
            p = self._sim.get_price(t)
            if p is not None:
                self._cache.update(ticker=t, price=p)
        self._task = asyncio.create_task(self._run_loop(), name="simulator-loop")

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try: await self._task
            except asyncio.CancelledError: pass
        self._task = None

    async def add_ticker(self, ticker: str) -> None:
        if self._sim:
            self._sim.add_ticker(ticker)
            p = self._sim.get_price(ticker)
            if p is not None:
                self._cache.update(ticker=ticker, price=p)

    async def remove_ticker(self, ticker: str) -> None:
        if self._sim:
            self._sim.remove_ticker(ticker)
        self._cache.remove(ticker)

    def get_tickers(self) -> list[str]:
        return self._sim.get_tickers() if self._sim else []

    async def _run_loop(self) -> None:
        while True:
            try:
                if self._sim:
                    for t, p in self._sim.step().items():
                        self._cache.update(ticker=t, price=p)
            except Exception:
                logger.exception("simulator step failed")    # log + continue, never die
            await asyncio.sleep(self._interval)
```

Behavioral notes:
- **Seed on start** — the very first SSE event always has prices, no empty state.
- **Seed on add** — when a new ticker joins mid-session, frontends see it immediately rather than waiting up to 500 ms.
- **Remove from cache on remove_ticker** — keeps the cache from carrying ghost entries.
- **Catch and log everything** in the loop. A simulator step should never crash, but if it does (e.g., a Cholesky rebuild fails because someone monkey-patched the correlation table), the next tick should still happen.

---

## 8. End-of-day prices

The simulator has no real "yesterday" — so for the few places that ask for end-of-day data:
- **Treat the seed price as the synthetic "previous close."** A property `seed_price(ticker)` on `GBMSimulator` exposes this.
- **Today's high / low / open** are tracked optionally if needed for a future detail-chart view; not currently exposed.

This is fine for the demo: the dashboard's main "% change" indicator uses `previous_price` from `PriceUpdate` (last-vs-this tick) for flash animations, not a true EOD comparison.

---

## 9. File layout

```
backend/app/market/
├── seed_prices.py     # SEED_PRICES, TICKER_PARAMS, DEFAULT_PARAMS,
│                      # CORRELATION_GROUPS, INTRA_TECH_CORR,
│                      # INTRA_FINANCE_CORR, CROSS_GROUP_CORR, TSLA_CORR
└── simulator.py       # GBMSimulator + SimulatorDataSource
```

`seed_prices.py` is **just constants** — easy to find, easy to tweak, no logic. `simulator.py` holds the kernel + async wrapper together because they're tightly coupled and short.

---

## 10. Testing approach

| Test | What it verifies |
|---|---|
| `test_step_returns_dict_with_all_tickers` | one entry per ticker, every step |
| `test_prices_stay_positive` | run 10,000 steps, assert no price ≤ 0 |
| `test_prices_distribution_lognormal` | run many steps, log-returns roughly normal |
| `test_correlation_observed_close_to_target` | compute sample correlation over 100k steps, check intra-tech ≈ 0.6 ± tolerance |
| `test_add_ticker_rebuilds_cholesky` | matrix size grows, no exception |
| `test_remove_ticker_rebuilds_cholesky` | matrix size shrinks |
| `test_unknown_ticker_uses_default_params` | added ticker has DEFAULT_PARAMS |
| `test_event_probability_zero_no_shocks` | with `event_probability=0`, no >2% jumps |
| `test_step_returns_empty_dict_when_no_tickers` | edge case — empty after removeAll |
| `test_async_wrapper_seeds_cache_on_start` | SimulatorDataSource cache integration |
| `test_async_wrapper_run_loop_cancellable` | stop() cleanly cancels the task |

Distribution-shape tests are stochastic — run them with a fixed `numpy.random.seed()` in test setup, or use a tolerance generous enough to pass reliably.

---

## 11. Tunable parameters (cheat sheet)

| Parameter | Default | Effect of increasing |
|---|---|---|
| `update_interval` | 0.5 s | smoother price-flash UX, more CPU |
| `dt` | 8.48e-8 | larger per-tick moves, looks busier |
| `sigma` (per ticker) | 0.17–0.50 | wilder swings |
| `mu` (per ticker) | 0.03–0.08 | upward / downward bias over time |
| `event_probability` | 0.001 | more frequent dramatic moves |
| Intra-tech correlation | 0.6 | more "everything moves together" |

For the demo, the defaults work — tweak only when you have a specific reason (e.g., for a screenshot you want a particularly active TSLA).
