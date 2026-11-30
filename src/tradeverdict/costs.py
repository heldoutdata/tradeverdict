"""Apply a SymbolSpec to a list of trades."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import Iterable, Optional

from .spec import SymbolSpec, mt5_day_to_python


@dataclass(frozen=True)
class Trade:
    """One closed trade.

    gross_pnl is the price result in the account currency before any costs
    this tool adds. open_price is only needed for interest-mode swaps.
    """

    open_time: datetime
    close_time: datetime
    side: str
    lots: float
    gross_pnl: float
    open_price: Optional[float] = None

    def __post_init__(self) -> None:
        if self.side not in ("buy", "sell"):
            raise ValueError(f"side must be 'buy' or 'sell', got {self.side!r}")
        if self.close_time < self.open_time:
            raise ValueError("close_time is before open_time")
        if self.lots <= 0:
            raise ValueError("lots must be positive")


@dataclass(frozen=True)
class CostedTrade:
    trade: Trade
    spread: float
    commission: float
    swap: float
    swap_nights: int

    @property
    def net_pnl(self) -> float:
        return self.trade.gross_pnl - self.spread - self.commission + self.swap


def swap_nights(open_time: datetime, close_time: datetime, triple_day_mt5: int = 3) -> int:
    """Count the swap nights a position pays between open and close.

    Swap is charged at each server midnight the position is held through.
    The night that closes a Saturday or Sunday is free, and the night that
    closes the triple day counts three times to cover the weekend.
    Times are taken as broker server time.
    """
    triple = mt5_day_to_python(triple_day_mt5)
    nights = 0
    day: date = open_time.date()
    last: date = close_time.date()
    while day < last:
        wd = day.weekday()
        if wd < 5:
            nights += 3 if wd == triple else 1
        day += timedelta(days=1)
    return nights


def apply_costs(trades: Iterable[Trade], spec: SymbolSpec,
                cost_multiplier: float = 1.0,
                spread_included: bool = False) -> list[CostedTrade]:
    """Charge spread, commission and swap on each trade.

    cost_multiplier scales spread and commission, and scales swap only when
    it is a charge. A swap credit is never inflated by the stress factor.
    Set spread_included=True when gross_pnl already comes from bid/ask
    fills, as MT5 tester reports do. The spread is then charged only for the
    part of the multiplier above 1x.
    """
    out = []
    for t in trades:
        one_spread = (spec.spread_points * spec.point * spec.contract_size
                      * t.lots * spec.profit_to_account)
        # A result from bid/ask fills has paid one spread already; under
        # stress only the extra part is charged.
        spread_factor = cost_multiplier - 1.0 if spread_included else cost_multiplier
        spread = one_spread * max(spread_factor, 0.0)
        commission = spec.commission_per_lot_rt * t.lots * cost_multiplier
        nights = swap_nights(t.open_time, t.close_time, spec.swap_triple_day)
        swap = nights * _swap_per_night(t, spec)
        if swap < 0:
            swap *= cost_multiplier
        out.append(CostedTrade(t, spread, commission, swap, nights))
    return out


def _swap_per_night(t: Trade, spec: SymbolSpec) -> float:
    rate = spec.swap_long if t.side == "buy" else spec.swap_short
    if spec.swap_mode == "points":
        return rate * spec.point * spec.contract_size * t.lots * spec.profit_to_account
    if spec.swap_mode == "money":
        return rate * t.lots
    if t.open_price is None:
        raise ValueError("interest-mode swap needs open_price on every trade")
    notional = t.open_price * spec.contract_size * t.lots * spec.profit_to_account
    return notional * rate / 100.0 / 360.0


def with_lots(trade: Trade, lots: float) -> Trade:
    """Rescale a trade to a new size, keeping its result per lot."""
    return replace(trade, lots=lots, gross_pnl=trade.gross_pnl * lots / trade.lots)
