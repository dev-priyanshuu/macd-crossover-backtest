"""Sanity check: the vectorised MACD (used by vectorbt) and the streaming MACD
(used bar-by-bar by Nautilus) must produce identical values and identical
crossovers on the same data. If this passes, any difference in backtest results
comes from execution, not from the indicator math.
"""

from __future__ import annotations

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import macd as m  # noqa: E402
from common.data import load_ohlcv  # noqa: E402


def main() -> int:
    close = load_ohlcv()["close"].to_numpy()

    # Vectorised path.
    macd_v, sig_v, _ = m.macd(close)
    bull_v, bear_v = m.crossovers(macd_v, sig_v)

    # Streaming path (mirrors Nautilus on_bar).
    streamer = m.MacdStreamer()
    macd_s = np.full(close.size, np.nan)
    sig_s = np.full(close.size, np.nan)
    bull_s = np.zeros(close.size, dtype=bool)
    bear_s = np.zeros(close.size, dtype=bool)
    for i, px in enumerate(close):
        streamer.update(px)
        if streamer.macd is not None:
            macd_s[i] = streamer.macd
        if streamer.signal_value is not None:
            sig_s[i] = streamer.signal_value
        bull_s[i] = streamer.bullish_cross
        bear_s[i] = streamer.bearish_cross

    # Compare only where both are defined.
    defined = ~np.isnan(macd_v) & ~np.isnan(sig_v)
    max_macd_err = np.nanmax(np.abs(macd_v[defined] - macd_s[defined]))
    max_sig_err = np.nanmax(np.abs(sig_v[defined] - sig_s[defined]))

    assert np.array_equal(bull_v, bull_s), "bullish crossovers differ!"
    assert np.array_equal(bear_v, bear_s), "bearish crossovers differ!"
    assert max_macd_err < 1e-12, f"MACD line differs by {max_macd_err}"
    assert max_sig_err < 1e-12, f"signal line differs by {max_sig_err}"

    print("OK: vectorised MACD == streaming MACD")
    print(f"  bars                 : {close.size}")
    print(f"  max MACD-line error  : {max_macd_err:.2e}")
    print(f"  max signal-line error: {max_sig_err:.2e}")
    print(f"  bullish crossovers   : {int(bull_v.sum())}")
    print(f"  bearish crossovers   : {int(bear_v.sum())}")
    print(f"  total crossovers     : {int(bull_v.sum() + bear_v.sum())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
