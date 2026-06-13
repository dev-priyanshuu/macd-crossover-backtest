"""Hand-written MACD implementation shared across all three backtests.

NO library indicator functions are used here (no pandas .ewm MACD helper, no
TA-Lib, no vectorbt indicator, no iMACD). The EMA recursion and the MACD/signal
math are written from scratch so that vectorbt, Nautilus Trader and the MQL5 EA
all compute *identical* values from identical conventions.

Conventions
-----------
* EMA smoothing factor: alpha = 2 / (period + 1)
* Each EMA is **seeded with the SMA of its first `period` values**, then the
  recursion ema[t] = alpha * x[t] + (1 - alpha) * ema[t-1] runs forward.
  (SMA-seeding matches MetaTrader 5's own EMA seeding, giving the closest parity
  with the MT5 Strategy Tester.)
* Values before an EMA is seeded are NaN.
* MACD line   = EMA(fast) - EMA(slow)        -> defined from index slow-1
* Signal line = EMA(signal) of the MACD line -> defined from index slow-1+signal-1
* Histogram   = MACD - Signal

Two code paths are provided and are numerically identical:
  - vectorised `ema` / `macd` (used by vectorbt and the analysis/sim scripts)
  - streaming `EmaStreamer` / `MacdStreamer` (used by Nautilus, bar-by-bar)
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

FAST_DEFAULT = 12
SLOW_DEFAULT = 26
SIGNAL_DEFAULT = 9


# --------------------------------------------------------------------------- #
# Vectorised path
# --------------------------------------------------------------------------- #
def ema(values: np.ndarray, period: int) -> np.ndarray:
    """SMA-seeded exponential moving average.

    Returns an array the same length as `values`; entries before the seed
    (index `period - 1`) are NaN.
    """
    values = np.asarray(values, dtype=np.float64)
    n = values.size
    out = np.full(n, np.nan, dtype=np.float64)
    if n < period:
        return out

    alpha = 2.0 / (period + 1.0)
    # Seed: simple average of the first `period` observations.
    seed = values[:period].mean()
    out[period - 1] = seed
    prev = seed
    for t in range(period, n):
        prev = alpha * values[t] + (1.0 - alpha) * prev
        out[t] = prev
    return out


def macd(
    close: np.ndarray,
    fast: int = FAST_DEFAULT,
    slow: int = SLOW_DEFAULT,
    signal: int = SIGNAL_DEFAULT,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (macd_line, signal_line, histogram) as NaN-padded arrays.

    The signal line is the SMA-seeded EMA of the *defined* portion of the MACD
    line, then placed back at the correct absolute indices.
    """
    close = np.asarray(close, dtype=np.float64)
    ema_fast = ema(close, fast)
    ema_slow = ema(close, slow)
    macd_line = ema_fast - ema_slow  # NaN until index slow-1

    n = close.size
    signal_line = np.full(n, np.nan, dtype=np.float64)

    # MACD is defined starting at index slow-1; run the signal EMA over that tail.
    start = slow - 1
    valid = macd_line[start:]
    if valid.size >= signal:
        sig_tail = ema(valid, signal)  # NaN for first signal-1 of the tail
        signal_line[start:] = sig_tail

    hist = macd_line - signal_line
    return macd_line, signal_line, hist


def crossovers(
    macd_line: np.ndarray, signal_line: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Boolean arrays (bullish, bearish) for cross events on each bar's close.

    bullish[t]: macd[t] > signal[t] and macd[t-1] <= signal[t-1]
    bearish[t]: macd[t] < signal[t] and macd[t-1] >= signal[t-1]
    A bar where either side is NaN is never a cross.
    """
    macd_line = np.asarray(macd_line, dtype=np.float64)
    signal_line = np.asarray(signal_line, dtype=np.float64)
    n = macd_line.size
    bull = np.zeros(n, dtype=bool)
    bear = np.zeros(n, dtype=bool)

    diff = macd_line - signal_line
    for t in range(1, n):
        prev, cur = diff[t - 1], diff[t]
        if np.isnan(prev) or np.isnan(cur):
            continue
        if cur > 0.0 and prev <= 0.0:
            bull[t] = True
        elif cur < 0.0 and prev >= 0.0:
            bear[t] = True
    return bull, bear


# --------------------------------------------------------------------------- #
# Streaming path (one value at a time) - used by the Nautilus strategy
# --------------------------------------------------------------------------- #
@dataclass
class EmaStreamer:
    """SMA-seeded EMA fed one observation at a time.

    `update(x)` returns the current EMA value, or None until the seed (the
    `period`-th observation) has been formed.
    """

    period: int
    alpha: float = field(init=False)
    _buffer: list[float] = field(default_factory=list, init=False)
    _value: float | None = field(default=None, init=False)
    seeded: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        self.alpha = 2.0 / (self.period + 1.0)

    @property
    def value(self) -> float | None:
        return self._value

    def update(self, x: float) -> float | None:
        if not self.seeded:
            self._buffer.append(float(x))
            if len(self._buffer) == self.period:
                self._value = sum(self._buffer) / self.period
                self.seeded = True
            return self._value
        self._value = self.alpha * float(x) + (1.0 - self.alpha) * self._value
        return self._value


@dataclass
class MacdStreamer:
    """Streaming MACD/signal that mirrors the vectorised `macd` exactly."""

    fast: int = FAST_DEFAULT
    slow: int = SLOW_DEFAULT
    signal: int = SIGNAL_DEFAULT

    def __post_init__(self) -> None:
        self._fast = EmaStreamer(self.fast)
        self._slow = EmaStreamer(self.slow)
        self._sig = EmaStreamer(self.signal)
        self.macd: float | None = None
        self.signal_value: float | None = None
        self._prev_diff: float | None = None
        self.bullish_cross = False
        self.bearish_cross = False

    @property
    def ready(self) -> bool:
        """True once both MACD and signal lines are defined."""
        return self.macd is not None and self.signal_value is not None

    def update(self, close: float) -> None:
        """Feed one close; refresh macd/signal and set cross flags for this bar."""
        self.bullish_cross = False
        self.bearish_cross = False

        f = self._fast.update(close)
        s = self._slow.update(close)
        if f is None or s is None:
            self.macd = None
            return
        self.macd = f - s

        sig = self._sig.update(self.macd)  # signal EMA runs over the MACD stream
        if sig is None:
            self.signal_value = None
            return
        self.signal_value = sig

        diff = self.macd - self.signal_value
        if self._prev_diff is not None:
            if diff > 0.0 and self._prev_diff <= 0.0:
                self.bullish_cross = True
            elif diff < 0.0 and self._prev_diff >= 0.0:
                self.bearish_cross = True
        self._prev_diff = diff
