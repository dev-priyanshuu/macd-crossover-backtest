# MACD-Crossover Backtest across vectorbt, Nautilus Trader & MetaTrader 5

One MACD-crossover strategy, implemented three times on identical data, with the
MACD math **written by hand** in every implementation (no `iMACD`, no library
MACD/EMA indicator). The point of the exercise is to read each framework's
conventions, get a working backtest out of each, and reason about why the numbers
differ.

## TL;DR results

EUR/USD · H1 · 2023-01-01 → 2024-12-31 · always-in-market long↔short reversal ·
0.7 lot (70,000 EUR) · start $100,000 · **968 trades in every run**.

| Implementation | Fill convention | Total return | Sharpe (ann.) | Max DD | Trades |
|---|---|---:|---:|---:|---:|
| **vectorbt** | signal-bar close | **+0.52%** | 0.090 | −3.87% | 968 |
| **vectorbt** | next-bar open (no look-ahead) | **+0.75%** | 0.116 | −3.88% | 968 |
| **Nautilus Trader** | bar exec (close + intra-bar fill) | **−0.80%** | −0.061 | −4.70% | 968 |
| **MT5 EA logic-sim** | next-bar open, frictionless | **+0.75%** | 0.116 | −3.88% | 968 |
| **MT5 EA logic-sim** | next-bar open, 0.5-pip spread | **−2.64%** | −0.271 | −5.97% | 968 |

Identical signals (968 crossovers, proven bit-for-bit equal across code paths),
yet the result swings from **+0.75% to −2.64%** purely on execution assumptions.
That spread *is* the finding — details in [Why the results differ](#why-the-results-differ).

> **MetaTrader 5 note:** this is an Apple-Silicon macOS machine and MT5 is
> Windows-only. The compilable `MacdCrossover.mq5` EA is included and a genuine
> Wine install was attempted (documented in [mt5/MT5_SETUP.md](mt5/MT5_SETUP.md));
> it was blocked by a sudo-required dependency + Gatekeeper + the GUI-only tester.
> The "MT5 EA logic-sim" rows above are a faithful Python port of the EA's logic
> on the same data, **not** a screenshot from the MT5 Strategy Tester.

---

## Instrument, timeframe, date range (identical across all three)

| | |
|---|---|
| Instrument | **EUR/USD** |
| Timeframe | **H1 (1 hour)** |
| Date range | **2023-01-01 → 2024-12-31** (2 years) |
| Data source | **Dukascopy** bid bars, fetched via `dukascopy-python` (free, no API key) |
| Bars | **12,474** H1 bars, `2023-01-01 22:00 UTC` → `2024-12-31 21:00 UTC` |
| Cached file | [`data/EURUSD_H1.csv`](data/EURUSD_H1.csv) — committed so all three read byte-identical data |

## The strategy & the hand-written MACD

**MACD crossover, reversal variant (always in the market):**
- Go **long** when the MACD line crosses **above** the signal line.
- Flip to **short** when the MACD line crosses **below** the signal line.

**MACD math (identical conventions everywhere — see [`common/macd.py`](common/macd.py)):**
- EMA smoothing `α = 2/(period+1)`.
- Each EMA is **seeded with the SMA of its first `period` values**, then the
  recursion `ema[t] = α·x[t] + (1−α)·ema[t−1]` runs forward. SMA-seeding matches
  MT5's own EMA seeding, giving the closest cross-framework parity.
- `MACD = EMA(12) − EMA(26)`; `Signal = EMA(9)` of the MACD line; periods 12/26/9.
- Cross on a **closed** bar *t*: `bull = macd>sig & prev macd≤prev sig`;
  `bear = macd<sig & prev macd≥prev sig`.

The same code is provided as a **vectorised** path (`macd()`, used by vectorbt and
the MT5 sim) and a **streaming** path (`MacdStreamer`, used bar-by-bar by Nautilus).
[`scripts/check_macd.py`](scripts/check_macd.py) asserts the two paths are
**numerically identical** (max error `0.00e+00`) and both find exactly 968
crossovers — so any backtest difference is execution, not indicator math.

## Repo layout

```
common/macd.py        hand-written EMA/MACD/crossovers (vectorised + streaming)
common/metrics.py     shared total-return / Sharpe / max-DD from an equity curve
common/data.py        shared CSV loader
scripts/download_data.py   Dukascopy EUR/USD H1 -> data/EURUSD_H1.csv
scripts/check_macd.py      proves vectorised == streaming MACD
vbt/run_vectorbt.py        vectorbt backtest (both fill conventions)
nautilus/run_nautilus.py   Nautilus Trader backtest
mt5/MacdCrossover.mq5       MQL5 Expert Advisor (hand-written MACD)
mt5/run_mt5_sim.py          logic-equivalent Python sim of the EA
mt5/MT5_SETUP.md            Wine attempt + how to run the real tester
results/                    per-framework metric tables + equity curves
```

Metrics are computed from each engine's **equity curve** via the *same*
`common/metrics.py`, so the metric **definitions** are identical and only
execution differs. Sharpe is annualised for a 24h FX market (`8760` H1 bars/yr).

## Environment & how to run

System Python here is 3.14 — too new for vectorbt's `numba` and Nautilus's wheels.
`uv` pins **Python 3.12** (the only version satisfying both: Nautilus needs
`>=3.12,<3.15`, vectorbt needs `numba>=0.60`). The two stacks have conflicting
numpy pins, so each gets its **own venv**.

```bash
# 1) vectorbt env (also runs the data download, the MACD check, and the MT5 sim)
uv venv --python 3.12 .venv-vbt
uv pip install --python .venv-vbt -r requirements-vbt.txt

.venv-vbt/bin/python scripts/download_data.py     # -> data/EURUSD_H1.csv
.venv-vbt/bin/python scripts/check_macd.py        # MACD sanity check
.venv-vbt/bin/python vbt/run_vectorbt.py          # vectorbt backtest
.venv-vbt/bin/python mt5/run_mt5_sim.py           # MT5 EA logic-sim

# 2) Nautilus env
uv venv --python 3.12 .venv-nautilus
uv pip install --python .venv-nautilus -r requirements-nautilus.txt
.venv-nautilus/bin/python nautilus/run_nautilus.py

# 3) MetaTrader 5 -> see mt5/MT5_SETUP.md
```

## Why the results differ

All three use the **same 968 crossovers** and the same hand-written MACD, so every
difference below is execution mechanics — exactly the kind of thing the brief asks
about. The strategy is essentially a **coin-flip edge** on H1 (MACD whipsaws ~once
a day), so it is very sensitive to per-trade cost, and tiny differences flip the
sign of the headline return.

1. **Fill timing — close vs next-open (vectorbt: +0.52% → +0.75%).**
   Filling at the *signal bar's close* vs the *next bar's open* is a ~0.2-pip
   difference per trade. Over 968 trades that is enough to move the return by
   ~0.2%. Next-bar-open is the realistic, no-look-ahead convention (and what the
   MT5 EA does); signal-bar close is vectorbt's default and is the convention that
   lines up with Nautilus's bar execution.

2. **Nautilus's intra-bar fill model (−0.80%).** Nautilus's `SimulatedExchange`
   turns each bar into O/H/L/C ticks and fills a market order across them, so fills
   land on average **0.05 pip worse than the bar close on both sides** (measured in
   the run). vectorbt fills the whole order at one price. That implicit ~0.1-pip
   round-trip cost × ~968 reversals (each trading 140k units through zero) drags a
   +0.5% result down to −0.8%. This is Nautilus being *more* realistic, not wrong.

3. **Spread (MT5).** A real MT5 run fills at bid/ask, not a single mid/bid price.
   The EA logic-sim with **0 spread reproduces vectorbt's open-fill to the cent**
   (+0.75%), and with a typical **0.5-pip** spread drops to **−2.64%** — the
   clearest illustration that, for a ~break-even high-turnover strategy, **the cost
   model dominates the edge**.

4. **What is *not* a source of difference.** The MACD values, the seeding, and the
   968 cross locations are identical across frameworks (verified). Position size
   (±70k units) and starting capital ($100k) are identical. So the comparison is
   clean: execution assumptions account for the entire spread of outcomes.

**Cross-checks that build confidence:**
- vectorbt (signal-bar close) ↔ Nautilus: same convention, same direction of
  result; the residual gap is fully explained by Nautilus's intra-bar slippage (2).
- vectorbt (next-bar open) ↔ MT5 logic-sim (frictionless): **identical** to the
  cent — independent code, same answer.
- `common/metrics.py` ↔ vectorbt's native `pf.total_return()/sharpe_ratio()/
  max_drawdown()`: identical, so the shared metric definitions are trustworthy.

## Issues encountered & how AI tools helped / misled

- **Python 3.14 vs the libraries (real blocker).** The system interpreter is 3.14;
  vectorbt's `numba` and Nautilus's wheels don't support it. Diagnosed by reading
  each package's `requires_python`/`numba` pins and settled on **uv-pinned 3.12**
  in two isolated venvs. AI suggestions tended to assume "just pip install" on the
  default interpreter, which would have failed — checking the actual PyPI metadata
  was what resolved it.
- **vectorbt 1.0.0 API drift.** AI/older docs suggested a `leverage=` kwarg and
  `direction='both'` *with* `short_entries` for `Portfolio.from_signals`. In this
  version `leverage` doesn't exist and `direction` is ignored when `short_entries`
  is set. Fixed by introspecting the real signature, sizing the fixed lot to fit
  cash (70k units < $100k), and driving the reversal with
  `short_entries` + `upon_opposite_entry='reverse'`.
- **Nautilus "no market for EUR/USD.SIM" (every order rejected).** Caused by
  feeding **BID-only** bars: the simulated exchange then has a bid but no ask, so a
  market **buy** finds no market. Fix: feed the single OHLC series as **LAST**
  (traded) price bars, which fills both sides at that price (zero spread) and
  matches the frictionless assumption. Generic AI guidance pointed at the
  `bar_execution` flag (already `True`); reading the rejection text and the
  bid/ask requirement was what actually solved it.
- **MT5 on Apple-Silicon macOS.** Windows-only; the Wine route was attempted and
  blocked by a sudo-required `gstreamer` dependency, Gatekeeper deprecation, and an
  ultimately GUI-only tester. Documented fully in
  [mt5/MT5_SETUP.md](mt5/MT5_SETUP.md), with the EA + logic-sim standing in for the
  metrics and exact steps to produce the real report on Windows.
- **Data source.** `yfinance` 1h history only reaches ~730 days back, so it can't
  cover 2023; switched to **Dukascopy** which serves arbitrary historical H1 bars
  with no API key, and committed the CSV for reproducibility.


---

Built by [Priyanshu Shukla](https://www.linkedin.com/in/priyanshu-shukla1217).
