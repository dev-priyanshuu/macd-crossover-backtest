"""Shared performance metrics, computed from an equity curve.

Every backtest (vectorbt, Nautilus, the MT5 logic-sim) funnels its equity curve
through these functions, so the *definitions* of total return / Sharpe / max
drawdown are identical across frameworks. Any difference in the reported numbers
then comes purely from execution (fill timing, costs, broker data) -- which is
exactly what the write-up compares.

Sharpe is annualised for hourly bars on a 24h x 365d market (forex):
    periods_per_year = 24 * 365 = 8760
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

PERIODS_PER_YEAR_H1 = 24 * 365  # 8760 hourly bars per year (24/5 forex week)


def total_return(equity: np.ndarray) -> float:
    """Fractional return from first to last equity point (0.10 == +10%)."""
    equity = np.asarray(equity, dtype=np.float64)
    if equity.size < 2 or equity[0] == 0:
        return 0.0
    return float(equity[-1] / equity[0] - 1.0)


def sharpe_ratio(
    equity: np.ndarray, periods_per_year: int = PERIODS_PER_YEAR_H1
) -> float:
    """Annualised Sharpe from per-bar simple returns (risk-free rate = 0)."""
    equity = np.asarray(equity, dtype=np.float64)
    if equity.size < 3:
        return 0.0
    rets = np.diff(equity) / equity[:-1]
    rets = rets[np.isfinite(rets)]
    sd = rets.std(ddof=1)
    if sd == 0 or rets.size < 2:
        return 0.0
    return float(rets.mean() / sd * np.sqrt(periods_per_year))


def max_drawdown(equity: np.ndarray) -> float:
    """Largest peak-to-trough decline as a negative fraction (-0.20 == -20%)."""
    equity = np.asarray(equity, dtype=np.float64)
    if equity.size == 0:
        return 0.0
    running_max = np.maximum.accumulate(equity)
    drawdown = equity / running_max - 1.0
    return float(drawdown.min())


@dataclass
class Metrics:
    total_return: float
    sharpe: float
    max_drawdown: float
    num_trades: int

    def as_dict(self) -> dict:
        return asdict(self)

    def to_markdown(self, title: str) -> str:
        return (
            f"### {title}\n\n"
            "| Metric | Value |\n"
            "|---|---|\n"
            f"| Total return | {self.total_return * 100:.2f}% |\n"
            f"| Sharpe ratio (annualised) | {self.sharpe:.3f} |\n"
            f"| Max drawdown | {self.max_drawdown * 100:.2f}% |\n"
            f"| Number of trades | {self.num_trades} |\n"
        )

    def print_table(self, title: str) -> None:
        print(f"\n=== {title} ===")
        print(f"  Total return : {self.total_return * 100:+.2f}%")
        print(f"  Sharpe       : {self.sharpe:.3f}")
        print(f"  Max drawdown : {self.max_drawdown * 100:.2f}%")
        print(f"  Trades       : {self.num_trades}")


def compute(equity: np.ndarray, num_trades: int) -> Metrics:
    """Build a Metrics bundle from an equity curve and a trade count."""
    return Metrics(
        total_return=total_return(equity),
        sharpe=sharpe_ratio(equity),
        max_drawdown=max_drawdown(equity),
        num_trades=int(num_trades),
    )
