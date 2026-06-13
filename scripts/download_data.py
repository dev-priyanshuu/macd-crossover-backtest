"""Download EUR/USD H1 history and cache it to data/EURUSD_H1.csv.

All three backtests read this one CSV so they trade byte-identical data.

Primary source: Dukascopy (free, no API key, real interbank H1 bars) via the
`dukascopy-python` package. yfinance is NOT used as a fallback for this range
because its 1h history only reaches ~730 days back, which does not cover
2023-01-01.

Output CSV columns: timestamp (UTC, ISO8601), open, high, low, close, volume
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timezone

import pandas as pd

INSTRUMENT = "EUR/USD"
TIMEFRAME = "H1"
START = datetime(2023, 1, 1, tzinfo=timezone.utc)
END = datetime(2024, 12, 31, 23, 0, tzinfo=timezone.utc)

OUT_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
    "EURUSD_H1.csv",
)


def fetch_dukascopy() -> pd.DataFrame:
    import dukascopy_python
    from dukascopy_python.instruments import INSTRUMENT_FX_MAJORS_EUR_USD

    print(f"Fetching {INSTRUMENT} {TIMEFRAME} from Dukascopy "
          f"{START.date()} -> {END.date()} (bid side)...")
    df = dukascopy_python.fetch(
        INSTRUMENT_FX_MAJORS_EUR_USD,
        dukascopy_python.INTERVAL_HOUR_1,
        dukascopy_python.OFFER_SIDE_BID,
        START,
        END,
    )
    if df is None or df.empty:
        raise RuntimeError("Dukascopy returned no data")

    df = df.rename(columns={c: c.lower() for c in df.columns})
    df = df[["open", "high", "low", "close", "volume"]].copy()
    df.index = pd.to_datetime(df.index, utc=True)
    df.index.name = "timestamp"
    df = df[~df.index.duplicated(keep="first")].sort_index()
    # Drop weekend gap rows that some feeds emit as flat/zero-volume bars.
    df = df[df["volume"] > 0]
    return df


def main() -> int:
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    try:
        df = fetch_dukascopy()
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: data download failed: {exc}", file=sys.stderr)
        return 1

    df.to_csv(OUT_PATH)
    span = f"{df.index[0]} -> {df.index[-1]}"
    print(f"Wrote {len(df):,} bars to {OUT_PATH}")
    print(f"Date span: {span}")
    print(df.head(3).to_string())
    print("...")
    print(df.tail(3).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
