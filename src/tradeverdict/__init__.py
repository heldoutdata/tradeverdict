"""tradeverdict: check whether a trade list survives real broker costs."""

__version__ = "0.3.0"

from .costs import CostedTrade, Trade, apply_costs, swap_nights, with_lots
from .io import read_trades_csv, write_trades_csv
from .ledger import DataRegister, RunLog, RunRecord, SliceStatus
from .mt5_report import ReportTrade, read_mt5_report
from .montecarlo import MonteCarloResult, drawdown_monte_carlo
from .sizing import SizeResult, size_for_risk
from .spec import SymbolSpec
from .stats import Summary, max_drawdown, profit_factor, summarize

__all__ = [
    "DataRegister", "RunLog", "RunRecord", "SliceStatus",
    "CostedTrade", "MonteCarloResult", "SizeResult", "Summary", "SymbolSpec", "Trade",
    "apply_costs", "drawdown_monte_carlo", "max_drawdown", "profit_factor", "read_mt5_report", "read_trades_csv", "ReportTrade",
    "size_for_risk", "summarize", "swap_nights", "with_lots", "write_trades_csv",
]
