"""Write a synthetic trade list for the demo. Nothing here is a strategy.

Trades are random entries on random weekdays with a small built-in edge,
held between a few hours and several days, so swap matters.
"""

import csv
import random
import sys
from datetime import datetime, timedelta

rng = random.Random(7)
out = sys.argv[1] if len(sys.argv) > 1 else "demo_trades.csv"
start = datetime(2024, 1, 1)
rows = []
t = start
for _ in range(300):
    t += timedelta(days=rng.randint(1, 3), hours=rng.randint(0, 6))
    while t.weekday() >= 5:
        t += timedelta(days=1)
    t = t.replace(hour=rng.randint(8, 18), minute=0)
    hold = timedelta(hours=rng.choice([2, 5, 20, 26, 50, 75, 100]))
    close = t + hold
    while close.weekday() >= 5:
        close += timedelta(days=1)
    side = rng.choice(["buy", "sell"])
    lots = 0.10
    pnl = round(rng.gauss(9.0, 60.0), 2)  # per 0.10 lot, account currency
    rows.append([t.strftime("%Y-%m-%d %H:%M"), close.strftime("%Y-%m-%d %H:%M"), side, lots, pnl])
    t = close

with open(out, "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["open_time", "close_time", "side", "lots", "gross_pnl"])
    w.writerows(rows)
print(f"wrote {len(rows)} synthetic trades to {out}")
