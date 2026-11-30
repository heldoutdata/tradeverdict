"""How bad could the drawdown have been with the same trades in another order?"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Sequence

from .stats import max_drawdown


@dataclass(frozen=True)
class MonteCarloResult:
    runs: int
    method: str
    historical_drawdown: float
    median_drawdown: float
    p95_drawdown: float
    worst_drawdown: float
    p95_drawdown_pct: float | None = None
    share_losing_runs: float = 0.0


def _percentile(sorted_values: Sequence[float], q: float) -> float:
    """Linear-interpolated percentile, q in [0, 100]."""
    if not sorted_values:
        raise ValueError("no values")
    pos = (len(sorted_values) - 1) * q / 100.0
    lo = int(pos)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def drawdown_monte_carlo(pnls: Sequence[float], runs: int = 5000, seed: int | None = 0,
                         method: str = "shuffle",
                         balance: float | None = None) -> MonteCarloResult:
    """Resample the trade sequence and collect the max drawdown of each run.

    method:
      "shuffle"   reorder the same trades. Net result is unchanged, only the
                  path differs. Answers: was the historical drawdown lucky?
      "bootstrap" draw trades with replacement. Net result varies too, so
                  share_losing_runs says how often the same edge ends below zero.

    Drawdowns are in money. Pass balance to also get the 95th percentile as a
    percentage of the starting balance.
    """
    if method not in ("shuffle", "bootstrap"):
        raise ValueError("method must be 'shuffle' or 'bootstrap'")
    if runs < 1:
        raise ValueError("runs must be at least 1")
    values = list(pnls)
    if not values:
        raise ValueError("need at least one trade")

    rng = random.Random(seed)
    n = len(values)
    drawdowns = []
    losing = 0
    for _ in range(runs):
        if method == "shuffle":
            path = values[:]
            rng.shuffle(path)
        else:
            path = [values[rng.randrange(n)] for _ in range(n)]
            if sum(path) < 0:
                losing += 1
        drawdowns.append(max_drawdown(path))
    drawdowns.sort()

    p95 = _percentile(drawdowns, 95)
    return MonteCarloResult(
        runs=runs,
        method=method,
        historical_drawdown=max_drawdown(values),
        median_drawdown=_percentile(drawdowns, 50),
        p95_drawdown=p95,
        worst_drawdown=drawdowns[-1],
        p95_drawdown_pct=(p95 / balance * 100.0) if balance else None,
        share_losing_runs=losing / runs,
    )
