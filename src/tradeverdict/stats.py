"""Summary numbers for a list of costed trades."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from .costs import CostedTrade


@dataclass(frozen=True)
class Summary:
    trades: int
    gross: float
    spread: float
    commission: float
    swap: float
    net: float
    profit_factor: float
    win_rate: float
    max_drawdown: float

    @property
    def costs_share_of_gross(self) -> float:
        """Share of the gross result eaten by costs, or nan if gross <= 0."""
        if self.gross <= 0:
            return float("nan")
        return (self.gross - self.net) / self.gross


def profit_factor(pnls: Sequence[float]) -> float:
    wins = sum(p for p in pnls if p > 0)
    losses = -sum(p for p in pnls if p < 0)
    if losses == 0:
        return float("inf") if wins > 0 else float("nan")
    return wins / losses


def max_drawdown(pnls: Sequence[float]) -> float:
    """Largest peak-to-trough fall of the cumulative result, as a positive number."""
    peak = 0.0
    equity = 0.0
    worst = 0.0
    for p in pnls:
        equity += p
        peak = max(peak, equity)
        worst = max(worst, peak - equity)
    return worst


def summarize(costed: Sequence[CostedTrade]) -> Summary:
    ordered = sorted(costed, key=lambda c: c.trade.close_time)
    nets = [c.net_pnl for c in ordered]
    n = len(nets)
    return Summary(
        trades=n,
        gross=sum(c.trade.gross_pnl for c in ordered),
        spread=sum(c.spread for c in ordered),
        commission=sum(c.commission for c in ordered),
        swap=sum(c.swap for c in ordered),
        net=sum(nets),
        profit_factor=profit_factor(nets),
        win_rate=(sum(1 for p in nets if p > 0) / n) if n else float("nan"),
        max_drawdown=max_drawdown(nets),
    )
