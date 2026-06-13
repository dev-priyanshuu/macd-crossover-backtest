"""Nautilus Trader backtest of the MACD-crossover reversal strategy.

MACD is computed bar-by-bar with our own streaming code (common.macd.MacdStreamer);
NO Nautilus built-in MACD indicator is used. The strategy keeps an always-in-market
position that reverses long<->short on each confirmed cross.

A cross is confirmed on a bar's close (on_bar fires after the bar closes); the
resulting market order is filled by Nautilus's SimulatedExchange at the next bar.

Equity, total return, Sharpe and max drawdown are reconstructed from the actual
fills Nautilus produced (real fill prices/timing) and run through common.metrics,
so the metric *definitions* match the vectorbt run exactly.
"""

from __future__ import annotations

import os
import sys
from decimal import Decimal

import numpy as np
import pandas as pd

from nautilus_trader.backtest.engine import BacktestEngine, BacktestEngineConfig
from nautilus_trader.config import LoggingConfig
from nautilus_trader.model.currencies import USD
from nautilus_trader.model.data import Bar, BarType
from nautilus_trader.model.enums import AccountType, OmsType, OrderSide
from nautilus_trader.model.identifiers import Venue
from nautilus_trader.model.objects import Money, Quantity
from nautilus_trader.persistence.wranglers import BarDataWrangler
from nautilus_trader.test_kit.providers import TestInstrumentProvider
from nautilus_trader.trading.config import StrategyConfig
from nautilus_trader.trading.strategy import Strategy

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import macd as macd_mod  # noqa: E402
from common import metrics as metrics_mod  # noqa: E402
from common.data import load_ohlcv  # noqa: E402

INIT_CASH = 100_000.0
SIZE_UNITS = 70_000  # same fixed EUR lot as the vectorbt run
RESULTS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "results"
)
VENUE = Venue("SIM")


class MacdReversalConfig(StrategyConfig, frozen=True):
    instrument_id: str
    bar_type: str
    trade_size: int
    fast: int = macd_mod.FAST_DEFAULT
    slow: int = macd_mod.SLOW_DEFAULT
    signal: int = macd_mod.SIGNAL_DEFAULT


class MacdReversal(Strategy):
    def __init__(self, config: MacdReversalConfig) -> None:
        super().__init__(config)
        self.bar_type = BarType.from_str(config.bar_type)
        self.instrument_id = self.bar_type.instrument_id
        self.macd = macd_mod.MacdStreamer(
            fast=config.fast, slow=config.slow, signal=config.signal
        )
        self.trade_size = config.trade_size
        self.fills: list[tuple[int, float, float]] = []  # (ts_ns, signed_qty, price)
        self.bar_count = 0
        self.signal_count = 0
        self.order_count = 0

    def on_start(self) -> None:
        self.subscribe_bars(self.bar_type)

    def on_bar(self, bar: Bar) -> None:
        self.bar_count += 1
        self.macd.update(float(bar.close))
        if not self.macd.ready:
            return
        if self.macd.bullish_cross:
            self.signal_count += 1
            self._reverse_to(self.trade_size)
        elif self.macd.bearish_cross:
            self.signal_count += 1
            self._reverse_to(-self.trade_size)

    def on_order_denied(self, event) -> None:
        self.log.error(f"ORDER DENIED: {event}")

    def on_order_rejected(self, event) -> None:
        self.log.error(f"ORDER REJECTED: {event}")

    def _reverse_to(self, target: int) -> None:
        net = float(self.portfolio.net_position(self.instrument_id))
        delta = target - net
        if abs(delta) < 1e-9:
            return
        side = OrderSide.BUY if delta > 0 else OrderSide.SELL
        order = self.order_factory.market(
            instrument_id=self.instrument_id,
            order_side=side,
            quantity=Quantity.from_int(int(round(abs(delta)))),
        )
        self.order_count += 1
        self.submit_order(order)

    def on_order_filled(self, event) -> None:
        signed = float(event.last_qty) * (1.0 if event.order_side == OrderSide.BUY else -1.0)
        self.fills.append((event.ts_event, signed, float(event.last_px)))

    def on_stop(self) -> None:
        self.close_all_positions(self.instrument_id)


def build_equity(df: pd.DataFrame, fills: list[tuple[int, float, float]]) -> np.ndarray:
    """Cash + mark-to-market equity on the bar-close grid from Nautilus fills.

    Identical accounting to the vectorbt run: cash decreases when buying and
    increases when selling at the fill price; equity = cash + position * close.
    """
    ts_ns = df.index.view("int64")  # bar timestamps in ns (UTC)
    close = df["close"].to_numpy()
    fills_sorted = sorted(fills, key=lambda f: f[0])

    equity = np.empty(len(df), dtype=np.float64)
    cash = INIT_CASH
    pos = 0.0
    fi = 0
    nfills = len(fills_sorted)
    for i in range(len(df)):
        # Apply every fill stamped up to and including this bar's timestamp.
        while fi < nfills and fills_sorted[fi][0] <= ts_ns[i]:
            _, signed_qty, price = fills_sorted[fi]
            cash -= signed_qty * price
            pos += signed_qty
            fi += 1
        equity[i] = cash + pos * close[i]
    return equity


def main() -> int:
    df = load_ohlcv()

    engine = BacktestEngine(
        config=BacktestEngineConfig(logging=LoggingConfig(log_level="ERROR"))
    )
    engine.add_venue(
        venue=VENUE,
        oms_type=OmsType.NETTING,
        account_type=AccountType.MARGIN,
        base_currency=USD,
        starting_balances=[Money(INIT_CASH, USD)],
        default_leverage=Decimal(10),
    )

    instrument = TestInstrumentProvider.default_fx_ccy("EUR/USD", venue=VENUE)
    engine.add_instrument(instrument)

    # LAST (traded) price bars: the SimulatedExchange fills market orders at the
    # single OHLC price series (zero spread), matching the frictionless vectorbt
    # run. BID-only bars give the exchange no ask side -> "no market" rejections.
    bar_type = BarType.from_str(f"{instrument.id}-1-HOUR-LAST-EXTERNAL")
    wrangler = BarDataWrangler(bar_type, instrument)
    bars = wrangler.process(df[["open", "high", "low", "close", "volume"]])
    engine.add_data(bars)

    cfg = MacdReversalConfig(
        instrument_id=str(instrument.id),
        bar_type=str(bar_type),
        trade_size=SIZE_UNITS,
    )
    strategy = MacdReversal(config=cfg)
    engine.add_strategy(strategy)

    engine.run()

    # --- metrics from actual Nautilus fills ---
    equity = build_equity(df, strategy.fills)
    positions = engine.trader.generate_positions_report()
    num_trades = len(positions)  # round-trip positions (each reversal closes one)

    # --- characterise execution: fill price vs the signal bar's close ---
    close_by_ts = {int(ts): float(c) for ts, c in zip(df.index.view("int64"), df["close"])}
    buy_slip, sell_slip = [], []
    for ts_ns, sq, px in strategy.fills:
        c = close_by_ts.get(int(ts_ns))
        if c is None:
            continue
        if sq > 0:          # buy: positive slippage = paid above the close
            buy_slip.append(px - c)
        else:               # sell: positive slippage = sold below the close
            sell_slip.append(c - px)
    avg_buy = (sum(buy_slip) / len(buy_slip)) if buy_slip else 0.0
    avg_sell = (sum(sell_slip) / len(sell_slip)) if sell_slip else 0.0
    print(
        f"\n[execution] avg fill-vs-close slippage (pips): "
        f"buys {avg_buy * 1e4:+.3f}, sells {avg_sell * 1e4:+.3f} "
        f"(positive = worse than the bar close; Nautilus fills across the "
        f"bar's O/H/L/C ticks, vectorbt fills at one price)"
    )

    m = metrics_mod.compute(equity, num_trades)
    m.print_table("Nautilus Trader — MACD crossover (EUR/USD H1, reversal)")
    print(
        f"\n[debug] bars={strategy.bar_count} signals={strategy.signal_count} "
        f"orders={strategy.order_count} fills={len(strategy.fills)} "
        f"positions(report rows)={num_trades}"
    )

    os.makedirs(RESULTS_DIR, exist_ok=True)
    with open(os.path.join(RESULTS_DIR, "nautilus.md"), "w") as fh:
        fh.write(m.to_markdown("Nautilus Trader — EUR/USD H1 MACD crossover (reversal)"))
    pd.Series(equity, index=df.index, name="equity").to_csv(
        os.path.join(RESULTS_DIR, "nautilus_equity.csv")
    )
    print(f"\nSaved results to {RESULTS_DIR}/nautilus.md")

    engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
