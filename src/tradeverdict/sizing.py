"""Would the broker even accept this order at the risk you planned?"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .spec import SymbolSpec


@dataclass(frozen=True)
class SizeResult:
    lots: float
    accepted: bool
    risk_at_min_lot_pct: float
    reason: str = ""


def size_for_risk(spec: SymbolSpec, balance: float, risk_pct: float,
                  stop_distance: float) -> SizeResult:
    """Lot size that risks ``risk_pct`` of ``balance`` over ``stop_distance``.

    stop_distance is in price units (for XAUUSD, 3.5 means 3.50 USD).
    The size is rounded down to volume_step. When even volume_min would risk
    more than planned, the trade is refused instead of quietly oversized.
    """
    if balance <= 0 or risk_pct <= 0 or stop_distance <= 0:
        raise ValueError("balance, risk_pct and stop_distance must be positive")
    loss_per_lot = stop_distance * spec.contract_size * spec.profit_to_account
    risk_money = balance * risk_pct / 100.0
    raw = risk_money / loss_per_lot
    steps = math.floor(raw / spec.volume_step + 1e-9)
    lots = round(steps * spec.volume_step, 8)
    lots = min(lots, spec.volume_max)
    min_risk_pct = loss_per_lot * spec.volume_min / balance * 100.0
    if lots < spec.volume_min:
        return SizeResult(0.0, False, min_risk_pct,
                          f"minimum lot {spec.volume_min} would risk {min_risk_pct:.2f}% "
                          f"against a plan of {risk_pct:.2f}%")
    return SizeResult(lots, True, min_risk_pct)
