"""Shared OHLCV loader so every backtest reads the same CSV identically."""

from __future__ import annotations

import os

import pandas as pd

DATA_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
    "EURUSD_H1.csv",
)


def load_ohlcv(path: str = DATA_PATH) -> pd.DataFrame:
    """Load EUR/USD H1 bars with a tz-aware UTC DatetimeIndex."""
    df = pd.read_csv(path, parse_dates=["timestamp"])
    df = df.set_index("timestamp").sort_index()
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    return df[["open", "high", "low", "close", "volume"]]
