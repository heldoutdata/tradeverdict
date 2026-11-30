"""Read trade lists from CSV."""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

from .costs import Trade

REQUIRED = ("open_time", "close_time", "side", "lots", "gross_pnl")


def _parse_time(text: str) -> datetime:
    text = text.strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y.%m.%d %H:%M:%S", "%Y.%m.%d %H:%M"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            pass
    return datetime.fromisoformat(text)


def write_trades_csv(trades: "list[Trade]", path: str | Path) -> None:
    """Write trades in the format read_trades_csv reads."""
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["open_time", "close_time", "side", "lots", "gross_pnl", "open_price"])
        for t in trades:
            w.writerow([t.open_time.strftime("%Y-%m-%d %H:%M:%S"),
                        t.close_time.strftime("%Y-%m-%d %H:%M:%S"),
                        t.side, f"{t.lots:g}", f"{t.gross_pnl:.2f}",
                        "" if t.open_price is None else f"{t.open_price:g}"])


def read_trades_csv(path: str | Path) -> list[Trade]:
    """Read a CSV with columns open_time, close_time, side, lots, gross_pnl
    and optionally open_price. Times are broker server time. MT5-style
    dates (2024.03.01 10:00) and ISO dates both work."""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        missing = [c for c in REQUIRED if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"{path}: missing columns {missing}")
        trades = []
        for i, row in enumerate(reader, start=2):
            try:
                price = row.get("open_price")
                trades.append(Trade(
                    open_time=_parse_time(row["open_time"]),
                    close_time=_parse_time(row["close_time"]),
                    side=row["side"].strip().lower(),
                    lots=float(row["lots"]),
                    gross_pnl=float(row["gross_pnl"]),
                    open_price=float(price) if price not in (None, "") else None,
                ))
            except (ValueError, KeyError) as exc:
                raise ValueError(f"{path}, line {i}: {exc}") from exc
    return trades
