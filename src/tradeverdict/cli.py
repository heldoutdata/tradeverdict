"""Command line: tradeverdict costs TRADES.csv --spec SPEC.yaml"""

from __future__ import annotations

import argparse
import math
import sys

from . import __version__
from .costs import apply_costs
from .io import read_trades_csv
from .spec import SymbolSpec
from .stats import summarize


def _fmt(x: float) -> str:
    if math.isinf(x):
        return "inf"
    if math.isnan(x):
        return "n/a"
    return f"{x:,.2f}"


def _costs(args: argparse.Namespace) -> int:
    spec = SymbolSpec.from_yaml(args.spec)
    trades = read_trades_csv(args.trades)
    multipliers = [1.0] + [m for m in args.stress if m != 1.0]
    rows = []
    for m in multipliers:
        s = summarize(apply_costs(trades, spec, cost_multiplier=m,
                                  spread_included=args.spread_included))
        rows.append((m, s))

    base = rows[0][1]
    print(f"{spec.symbol}: {base.trades} trades")
    print(f"gross result      {_fmt(base.gross)}")
    print()
    header = f"{'costs':>6} {'spread':>11} {'commission':>11} {'swap':>11} {'net':>12} {'PF':>6} {'max DD':>11}"
    print(header)
    print("-" * len(header))
    for m, s in rows:
        print(f"{m:>5.2g}x {_fmt(s.spread):>11} {_fmt(s.commission):>11} {_fmt(s.swap):>11} "
              f"{_fmt(s.net):>12} {_fmt(s.profit_factor):>6} {_fmt(s.max_drawdown):>11}")
    share = base.costs_share_of_gross
    if not math.isnan(share):
        print()
        print(f"costs took {share:.0%} of the gross result at 1x")
    if args.min_pf is not None:
        worst = rows[-1][1].profit_factor
        verdict = "PASS" if worst > args.min_pf else "FAIL"
        print(f"PF at {rows[-1][0]:g}x costs is {_fmt(worst)} against a bar of {args.min_pf}: {verdict}")
        return 0 if verdict == "PASS" else 1
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="tradeverdict",
                                description="Check a trade list against real broker costs.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    c = sub.add_parser("costs", help="charge spread, commission and swap, then stress them")
    c.add_argument("trades", help="CSV: open_time, close_time, side, lots, gross_pnl[, open_price]")
    c.add_argument("--spec", required=True, help="symbol spec YAML")
    c.add_argument("--stress", type=float, nargs="*", default=[1.5, 2.0],
                   help="cost multipliers to test (default: 1.5 2)")
    c.add_argument("--spread-included", action="store_true",
                   help="gross_pnl already uses bid/ask fills, so skip the spread charge")
    c.add_argument("--min-pf", type=float, default=None,
                   help="fail (exit 1) if PF at the highest stress level is not above this")
    c.set_defaults(func=_costs)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
