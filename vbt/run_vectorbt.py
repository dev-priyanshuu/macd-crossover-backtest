"""vectorbt backtest of the MACD-crossover reversal strategy.

MACD is computed with our own hand-written code in common/macd.py (no vectorbt
indicator). vectorbt only does the vectorised portfolio simulation.

Strategy: always-in-market reversal.
  * bullish cross  -> go long
  * bearish cross  -> go short (flip)
Signals are confirmed on a bar's close and executed at the NEXT bar's open
(signals shifted +1, fill price = open), which avoids look-ahead and matches
the Nautilus / MT5 timing.
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd
import vectorbt as vbt

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import macd as macd_mod  # noqa: E402
from common import metrics as metrics_mod  # noqa: E402
from common.data import load_ohlcv  # noqa: E402

INIT_CASH = 100_000.0
# Fixed position size in units of base currency (EUR). 70k EUR keeps the
# notional (<= ~78k USD at the period's high) within init_cash, so the full
# fixed lot always fills without leverage in every framework.
SIZE_UNITS = 70_000.0
RESULTS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "results"
)


def main() -> int:
    df = load_ohlcv()
    close = df["close"].to_numpy()
    open_ = df["open"].to_numpy()

    # --- our own MACD (no vectorbt indicator) ---
    macd_line, signal_line, _ = macd_mod.macd(close)
    bull, bear = macd_mod.crossovers(macd_line, signal_line)

    def run(fill: str):
        """Run the portfolio under one of two execution conventions.

        fill='close': trade at the signal bar's close (vectorbt's default;
                      same convention Nautilus's bar execution uses -> the two
                      engines are directly comparable here).
        fill='open' : trade at the NEXT bar's open (no look-ahead; what the
                      MT5 EA does when it acts on a new bar).
        """
        if fill == "open":
            entries = pd.Series(np.roll(bull, 1), index=df.index)
            short_entries = pd.Series(np.roll(bear, 1), index=df.index)
            entries.iloc[0] = False
            short_entries.iloc[0] = False
            price = pd.Series(open_, index=df.index)
        else:
            entries = pd.Series(bull, index=df.index)
            short_entries = pd.Series(bear, index=df.index)
            price = pd.Series(close, index=df.index)

        pf = vbt.Portfolio.from_signals(
            close=df["close"],
            entries=entries,
            short_entries=short_entries,
            price=price,
            size=SIZE_UNITS,
            size_type="amount",
            upon_opposite_entry="reverse",  # opposite signal flips long<->short
            init_cash=INIT_CASH,
            fees=0.0,
            slippage=0.0,
            allow_partial=False,  # fill the full fixed lot or reject
            freq="1h",
        )
        equity = pf.value().to_numpy()
        return pf, equity, int(pf.trades.count())

    # Headline = signal-bar close (comparable with Nautilus). Also report open-fill.
    pf_close, eq_close, n_close = run("close")
    pf_open, eq_open, n_open = run("open")

    # Sanity: confirm the held position is the intended fixed +/-70k lot.
    pos = pf_close.assets().to_numpy()
    held = np.unique(np.round(pos[pos != 0], 1))
    print(f"[debug] distinct non-zero position sizes held: {held}")

    m_close = metrics_mod.compute(eq_close, n_close)
    m_open = metrics_mod.compute(eq_open, n_open)
    m_close.print_table("vectorbt — fill at SIGNAL-BAR CLOSE (comparable w/ Nautilus)")
    m_open.print_table("vectorbt — fill at NEXT-BAR OPEN (no look-ahead)")

    # Cross-check our shared metric defs against vectorbt's native stats (close-fill).
    print("\n[vectorbt native cross-check, close-fill]")
    print(f"  pf.total_return() : {pf_close.total_return() * 100:+.2f}%")
    print(f"  pf.sharpe_ratio() : {pf_close.sharpe_ratio():.3f}")
    print(f"  pf.max_drawdown() : {pf_close.max_drawdown() * 100:.2f}%")

    os.makedirs(RESULTS_DIR, exist_ok=True)
    with open(os.path.join(RESULTS_DIR, "vectorbt.md"), "w") as fh:
        fh.write(m_close.to_markdown(
            "vectorbt — EUR/USD H1 MACD crossover (reversal, signal-bar close fill)"))
        fh.write("\n")
        fh.write(m_open.to_markdown(
            "vectorbt — same strategy, next-bar OPEN fill (no look-ahead)"))
    pd.Series(eq_close, index=df.index, name="equity").to_csv(
        os.path.join(RESULTS_DIR, "vectorbt_equity.csv")
    )
    print(f"\nSaved results to {RESULTS_DIR}/vectorbt.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
