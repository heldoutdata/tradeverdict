# tradeverdict

Most backtests charge a flat fee per trade and stop there. A MetaTrader 5 broker charges more than that: the spread, a commission per lot, and swap for every night the position stays open, three times over on one weekday. On a small account the broker may also refuse the order outright because the minimum lot is bigger than the risk you planned.

tradeverdict takes a list of closed trades from any source, applies a broker's symbol spec to it, and shows what is left at 1x, 1.5x and 2x costs.

Status: early (0.3). The cost model, minimum-lot check, Monte Carlo drawdown, MT5 report import, data register, run log and CLI work and are tested. A locked pass bar is next.

## Install

```
pip install git+https://github.com/heldoutdata/tradeverdict
```

Python 3.10 or newer. The only dependency is PyYAML.

## Quick look

The repo ships a synthetic trade list (random trades with a small built-in edge, no real strategy) and a spec with made-up round numbers:

```
tradeverdict costs examples/demo_trades.csv --spec examples/demo_spec.yaml --min-pf 1.2
```

```
DEMO-GOLD: 300 trades
gross result      3,265.17

 costs      spread  commission        swap          net     PF      max DD
--------------------------------------------------------------------------
    1x      600.00      210.00   -1,047.00     1,408.17   1.21      621.70
  1.5x      900.00      315.00   -1,764.00       286.17   1.04      848.05
    2x    1,200.00      420.00   -2,481.00      -835.83   0.90    1,445.22

costs took 57% of the gross result at 1x
PF at 2x costs is 0.90 against a bar of 1.2: FAIL
```

A profit factor of 1.21 looks fine until you notice that swap alone takes a third of the gross result and a modest rise in costs wipes it out. With `--min-pf` the command exits with code 1 on a fail, so it can gate a CI job.

## Monte Carlo drawdown

The historical drawdown is one path out of many the same trades could have taken. `--mc` replays them thousands of times at the highest stress level:

```
tradeverdict costs examples/demo_trades.csv --spec examples/demo_spec.yaml --stress 1.5 --mc 5000 --balance 10000
```

```
Monte Carlo shuffle   at 1.5x costs, 5000 runs: max DD median 1,060.70, 95th pct 1,647.98 (16.5% of balance)
Monte Carlo bootstrap at 1.5x costs, 5000 runs: max DD median 1,083.76, 95th pct 2,203.65 (22.0% of balance), runs ending below zero 40%
historical max DD at 1.5x costs: 848.05
```

Shuffle keeps the same trades in a new order, so it shows how lucky the historical path was. Bootstrap draws trades with replacement, so it also shows how often an edge this thin ends below zero. Here the real drawdown of 848 sits under the median of both, and four bootstrap runs in ten finish with a loss.

## Trade list format

A CSV with these columns. Times are broker server time, since that is the clock swap runs on.

| column | meaning |
| --- | --- |
| open_time, close_time | `2024-03-01 10:00` or MT5 style `2024.03.01 10:00` |
| side | `buy` or `sell` |
| lots | position size |
| gross_pnl | result in account currency before the costs this tool adds |
| open_price | optional, needed only for interest-mode swaps |

If your results already come from bid/ask fills, as MT5 Strategy Tester results do, pass `--spread-included` so the spread is not charged twice. Under stress the extra half or whole spread is still added, so 1.5x means one and a half spreads in total.

## From an MT5 report

Save a Strategy Tester report (or an account history report) from MT5 as HTML, then:

```
tradeverdict import-mt5 ReportTester.html -o trades.csv
tradeverdict costs trades.csv --spec my_spec.yaml --spread-included --mc 5000 --balance 10000
```

The importer reads the Deals table and pairs entries with exits first in first out per symbol, including partial closes and reversals. It prints what the tester charged in commission and swap, so you can compare it with your spec. If the report holds several symbols, pick one with `--symbol`.

## Held-back data register

Out-of-sample data stops being out of sample the second time you look at it. Memory is a poor record of how many times that was, so tradeverdict keeps one:

```
tradeverdict data declare oos-2025 --max-opens 1 --description "last year, held back"
tradeverdict costs oos_trades.csv --spec my_spec.yaml --holdout oos-2025
```

Every `--holdout` run appends a line to `tradeverdict_data.jsonl` with the time, a note and the SHA-256 of the trade file. The second opening of a slice declared with `--max-opens 1` prints:

```
oos-2025: opened 2 times, first ..., last ... (limit 1). OVER LIMIT: treat results on this slice as in-sample
note: the result below cannot count as out-of-sample evidence
```

A limit cannot be raised by declaring the slice again, and a file whose contents changed between opens is flagged. `tradeverdict data open NAME --file F` logs an opening from your own scripts, and `tradeverdict data status` lists every slice.

## Run log

A strategy that passed after twenty failed variants is a different result from one that passed first time, but only if the twenty failures are still on record. `--log-runs` keeps every run:

```
tradeverdict costs trades.csv --spec my_spec.yaml --min-pf 1.2 --log-runs runs --label "variant 3"
tradeverdict runs list runs
tradeverdict runs verify runs
```

```
   1  2026-12-26T01:46:50+00:00  FAIL   first look
   2  2026-12-26T01:46:50+00:00  PASS   looser bar

FAIL 1, PASS 1, total 2
```

Each run is its own numbered JSON file with the hashes of the trade and spec files, the results at every cost level and the verdict. Files are opened in exclusive-create mode, so a record is never overwritten. Each record also stores the hash of the one before it. If a run is deleted or a FAIL is edited into a PASS, `runs verify` names the file and exits with code 1.

One gap: removing the newest run leaves a valid chain behind. Commit the runs folder to git, or copy the last hash somewhere else, if that matters to you.

## Symbol spec

Write a YAML file (see `examples/demo_spec.yaml`) or build one from a running terminal:

```python
import MetaTrader5 as mt5
from tradeverdict import SymbolSpec

mt5.initialize()
spec = SymbolSpec.from_mt5(
    mt5.symbol_info("XAUUSD"),
    commission_per_lot_rt=7.0,   # MT5 does not report commission, so enter it
    profit_to_account=0.92,      # USD -> your account currency
)
```

Supported swap modes: points, account-currency money per lot, and annual interest on notional (360-day year). Other MT5 swap modes raise an error instead of guessing.

## How swap nights are counted

Swap is charged at each server midnight the position is held through. The nights that close a Saturday or a Sunday are free. The night that closes the triple day (Wednesday on most brokers, set by `swap_triple_day`) counts three times. A Monday-to-Friday hold pays 1 + 1 + 3 + 1 = 6 nights. Friday to Monday pays one.

Under stress, spread, commission and swap charges are multiplied. A positive swap is left alone, so a stress test never makes a carry trade look better.

## Minimum-lot check

```python
from tradeverdict import size_for_risk

r = size_for_risk(spec, balance=500, risk_pct=1.0, stop_distance=10.0)
r.accepted              # False
r.reason                # 'minimum lot 0.01 would risk 2.00% against a plan of 1.00%'
```

Sizes are rounded down to the volume step. If even the minimum lot breaks the plan, the trade is reported as refused rather than quietly oversized.

## Python API

```python
from tradeverdict import SymbolSpec, read_trades_csv, apply_costs, summarize

spec = SymbolSpec.from_yaml("my_spec.yaml")
trades = read_trades_csv("trades.csv")
for m in (1.0, 1.5, 2.0):
    s = summarize(apply_costs(trades, spec, cost_multiplier=m))
    print(m, round(s.net, 2), round(s.profit_factor, 2))
```

## Limits

- One symbol per run, and one fixed conversion rate from profit currency to account currency.
- Spread is a single typical value. Real spreads widen at rollover and around news.
- Swap rates are taken as constant over the whole period. Brokers change them.
- This tool checks costs. It cannot tell you whether a strategy has an edge, and a pass here is not a forecast.

## License

MIT
