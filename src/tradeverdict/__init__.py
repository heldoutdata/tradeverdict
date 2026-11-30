"""tradeverdict: check whether a trade list survives real broker costs."""

__version__ = "0.2.0.dev0"

from .costs import CostedTrade, Trade, apply_costs, swap_nights, with_lots
from .io import read_trades_csv
from .montecarlo import MonteCarloResult, drawdown_monte_carlo
from .sizing import SizeResult, size_for_risk
from .spec import SymbolSpec
from .stats import Summary, max_drawdown, profit_factor, summarize

__all__ = [
    "CostedTrade", "MonteCarloResult", "SizeResult", "Summary", "SymbolSpec", "Trade",
    "apply_costs", "drawdown_monte_carlo", "max_drawdown", "profit_factor", "read_trades_csv",
    "size_for_risk", "summarize", "swap_nights", "with_lots",
]
