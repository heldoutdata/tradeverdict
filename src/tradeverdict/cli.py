"""Command line: tradeverdict costs TRADES.csv --spec SPEC.yaml"""

from __future__ import annotations

import argparse
import math
import sys

from . import __version__
from .costs import apply_costs
from .ledger import DataRegister, RunLog, describe_runs, file_sha256
from .io import read_trades_csv, write_trades_csv
from .mt5_report import read_mt5_report
from .montecarlo import drawdown_monte_carlo
from .spec import SymbolSpec
from .stats import summarize


def _fmt(x: float) -> str:
    if math.isinf(x):
        return "inf"
    if math.isnan(x):
        return "n/a"
    return f"{x:,.2f}"


def _costs(args: argparse.Namespace) -> int:
    if args.holdout:
        status = DataRegister(args.register).record_open(
            args.holdout, note=args.label or "costs run", file=args.trades)
        print(status.describe())
        if status.over_limit or status.data_changed:
            print("note: the result below cannot count as out-of-sample evidence")
        print()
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
    if args.mc:
        stressed_m, _ = rows[-1]
        nets = [c.net_pnl for c in sorted(
            apply_costs(trades, spec, cost_multiplier=stressed_m,
                        spread_included=args.spread_included),
            key=lambda c: c.trade.close_time)]
        print()
        for method in ("shuffle", "bootstrap"):
            r = drawdown_monte_carlo(nets, runs=args.mc, seed=args.seed,
                                     method=method, balance=args.balance)
            pct = f" ({r.p95_drawdown_pct:.1f}% of balance)" if r.p95_drawdown_pct is not None else ""
            line = (f"Monte Carlo {method:<9} at {stressed_m:g}x costs, {r.runs} runs: "
                    f"max DD median {_fmt(r.median_drawdown)}, 95th pct {_fmt(r.p95_drawdown)}{pct}")
            if method == "bootstrap":
                line += f", runs ending below zero {r.share_losing_runs:.0%}"
            print(line)
        print(f"historical max DD at {stressed_m:g}x costs: {_fmt(rows[-1][1].max_drawdown)}")
    share = base.costs_share_of_gross
    if not math.isnan(share):
        print()
        print(f"costs took {share:.0%} of the gross result at 1x")
    verdict = "NO BAR"
    if args.min_pf is not None:
        worst = rows[-1][1].profit_factor
        verdict = "PASS" if worst > args.min_pf else "FAIL"
        print(f"PF at {rows[-1][0]:g}x costs is {_fmt(worst)} against a bar of {args.min_pf}: {verdict}")
    if args.log_runs:
        record = RunLog(args.log_runs).append(verdict, label=args.label or "", data={
            "command": "costs",
            "trades_file": str(args.trades),
            "trades_sha256": file_sha256(args.trades),
            "spec_file": str(args.spec),
            "spec_sha256": file_sha256(args.spec),
            "spread_included": args.spread_included,
            "min_pf": args.min_pf,
            "holdout": args.holdout,
            "results": [{"cost_multiplier": m, "trades": s.trades, "gross": s.gross,
                         "net": s.net, "profit_factor": s.profit_factor,
                         "max_drawdown": s.max_drawdown} for m, s in rows],
        })
        print(f"run {record.seq} logged in {args.log_runs} ({record.verdict})")
    return 1 if verdict == "FAIL" else 0


def _data(args: argparse.Namespace) -> int:
    reg = DataRegister(args.register)
    if args.data_cmd == "declare":
        limit = None if args.max_opens == 0 else args.max_opens
        reg.declare(args.name, max_opens=limit, description=args.description)
        print(f"declared {args.name}" + (f", limit {limit} opens" if limit else ", no limit"))
        return 0
    if args.data_cmd == "open":
        st = reg.record_open(args.name, note=args.note, file=args.file)
        print(st.describe())
        return 1 if st.over_limit else 0
    slices = reg.slices()
    if not slices:
        print(f"no slices in {args.register}")
    for st in slices:
        print(st.describe())
    return 1 if any(st.over_limit for st in slices) else 0


def _runs(args: argparse.Namespace) -> int:
    log = RunLog(args.folder)
    if args.runs_cmd == "verify":
        problems = log.verify()
        n = len(log.records()) if not problems else None
        for line in problems:
            print(line)
        if problems:
            print(f"{len(problems)} problem(s): the run history is not complete")
            return 1
        print(f"{n} runs, chain intact")
        return 0
    records = log.records()
    for line in describe_runs(records):
        print(line)
    counts = log.summary()
    if counts:
        print()
        print(", ".join(f"{k} {v}" for k, v in sorted(counts.items())) + f", total {len(records)}")
    else:
        print(f"no runs in {args.folder}")
    return 0


def _import_mt5(args: argparse.Namespace) -> int:
    rts = read_mt5_report(args.report, symbol=args.symbol)
    symbols = sorted({t.symbol for t in rts})
    if len(symbols) > 1:
        print(f"the report has several symbols ({', '.join(symbols)}); pick one with --symbol",
              file=sys.stderr)
        return 2
    if not rts:
        print("no closed trades found", file=sys.stderr)
        return 2
    write_trades_csv([t.trade for t in rts], args.output)
    gross = sum(t.trade.gross_pnl for t in rts)
    comm = sum(t.commission for t in rts)
    swap = sum(t.swap for t in rts)
    print(f"{symbols[0]}: {len(rts)} closed trades written to {args.output}")
    print(f"as reported: profit {_fmt(gross)}, commission {_fmt(comm)}, swap {_fmt(swap)}, "
          f"net {_fmt(gross + comm + swap)}")
    print("next: tradeverdict costs", args.output, "--spec YOUR_SPEC.yaml --spread-included")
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
    c.add_argument("--mc", type=int, default=0, metavar="RUNS",
                   help="Monte Carlo drawdown with this many runs, at the highest stress level")
    c.add_argument("--seed", type=int, default=0, help="random seed for --mc (default 0)")
    c.add_argument("--balance", type=float, default=None,
                   help="starting balance, to show drawdown as a percentage")
    c.add_argument("--holdout", default=None, metavar="NAME",
                   help="the trade file is held-back data: log this opening in the register")
    c.add_argument("--register", default="tradeverdict_data.jsonl",
                   help="data register file (default tradeverdict_data.jsonl)")
    c.add_argument("--log-runs", default=None, metavar="FOLDER",
                   help="keep a permanent record of this run, pass or fail, in FOLDER")
    c.add_argument("--label", default=None, help="short description stored with the run")
    c.set_defaults(func=_costs)

    d = sub.add_parser("data", help="register of held-back data slices and how often each was opened")
    d.add_argument("--register", default="tradeverdict_data.jsonl",
                   help="data register file (default tradeverdict_data.jsonl)")
    dsub = d.add_subparsers(dest="data_cmd", required=True)
    dd = dsub.add_parser("declare", help="declare a held-back slice and its limit")
    dd.add_argument("name")
    dd.add_argument("--max-opens", type=int, default=1,
                    help="how many opens are allowed (default 1, 0 for no limit)")
    dd.add_argument("--description", default="")
    do = dsub.add_parser("open", help="log that a slice was opened")
    do.add_argument("name")
    do.add_argument("--file", default=None, help="data file, hashed to catch changes")
    do.add_argument("--note", default="")
    dsub.add_parser("status", help="show every slice and its open count")
    d.set_defaults(func=_data)

    r = sub.add_parser("runs", help="list or check the permanent run log")
    rsub = r.add_subparsers(dest="runs_cmd", required=True)
    rl = rsub.add_parser("list", help="every logged run with its verdict")
    rl.add_argument("folder")
    rv = rsub.add_parser("verify", help="check that no run was removed or edited")
    rv.add_argument("folder")
    r.set_defaults(func=_runs)

    m = sub.add_parser("import-mt5", help="turn an MT5 tester or history report into a trade CSV")
    m.add_argument("report", help="report saved from MT5 as HTML")
    m.add_argument("-o", "--output", default="trades.csv", help="CSV to write (default trades.csv)")
    m.add_argument("--symbol", default=None, help="keep only this symbol")
    m.set_defaults(func=_import_mt5)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
