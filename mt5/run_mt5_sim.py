"""MT5 logic-equivalent simulation of MacdCrossover.mq5.

MetaTrader 5 (terminal + MetaTrader5 Python package) is Windows-only, so a
native Strategy Tester report cannot be produced on this macOS machine without
Wine/CrossOver (see mt5/MT5_SETUP.md for that attempt).

This script reproduces the EXACT logic of the MQL5 Expert Advisor using the same
hand-written MACD (common/macd.py) on the same EUR/USD H1 CSV, so the README has
a third, directly comparable metric set. It is a faithful port of the EA's
decision/execution model -- NOT a screenshot from the MT5 tester.

Execution model (matches the EA): the cross is evaluated on each closed bar and
the market order fills at the OPEN of the next bar. A configurable spread models
the MT5 broker cost (buys fill above, sells below the open).
"""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import macd as macd_mod  # noqa: E402
from common import metrics as metrics_mod  # noqa: E402
from common.data import load_ohlcv  # noqa: E402

INIT_CASH = 100_000.0
SIZE_UNITS = 70_000.0  # 0.7 lot, same as the Python runs and the EA's InpLots
RESULTS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "results"
)


def simulate(df: pd.DataFrame, spread_pips: float) -> tuple[np.ndarray, int]:
    """Cash + mark-to-market equity for the EA logic, filling at next-bar open."""
    close = df["close"].to_numpy()
    open_ = df["open"].to_numpy()
    n = close.size

    macd_line, signal_line, _ = macd_mod.macd(close)
    bull, bear = macd_mod.crossovers(macd_line, signal_line)

    half_spread = (spread_pips * 1e-4) / 2.0
    equity = np.empty(n, dtype=np.float64)
    cash = INIT_CASH
    pos = 0.0
    pending = 0  # +1 want long, -1 want short, 0 none, decided on prev bar's close
    trades = 0

    for i in range(n):
        # Execute a decision made on the previous bar at THIS bar's open.
        if pending != 0:
            target = SIZE_UNITS if pending > 0 else -SIZE_UNITS
            delta = target - pos
            if abs(delta) > 1e-9:
                fill = open_[i] + (half_spread if delta > 0 else -half_spread)
                cash -= delta * fill
                pos = target
                trades += 1
            pending = 0

        equity[i] = cash + pos * close[i]

        # Decide on this bar's close; act next bar.
        if bull[i]:
            pending = 1
        elif bear[i]:
            pending = -1

    return equity, trades


def main() -> int:
    df = load_ohlcv()

    eq0, n0 = simulate(df, spread_pips=0.0)
    m0 = metrics_mod.compute(eq0, n0)
    m0.print_table("MT5 EA logic-sim — EUR/USD H1 (next-bar open, frictionless)")

    eq1, n1 = simulate(df, spread_pips=0.5)
    m1 = metrics_mod.compute(eq1, n1)
    m1.print_table("MT5 EA logic-sim — EUR/USD H1 (next-bar open, 0.5 pip spread)")

    os.makedirs(RESULTS_DIR, exist_ok=True)
    with open(os.path.join(RESULTS_DIR, "mt5_sim.md"), "w") as fh:
        fh.write(m0.to_markdown("MT5 EA logic-sim (next-bar open, frictionless)"))
        fh.write("\n")
        fh.write(m1.to_markdown("MT5 EA logic-sim (next-bar open, 0.5 pip spread)"))
    pd.Series(eq0, index=df.index, name="equity").to_csv(
        os.path.join(RESULTS_DIR, "mt5_sim_equity.csv")
    )
    print(f"\nSaved results to {RESULTS_DIR}/mt5_sim.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
