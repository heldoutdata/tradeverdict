"""Read the Deals table of an MT5 Strategy Tester or account history report.

MT5 saves these reports as HTML encoded in UTF-16. The Deals table lists
every fill with a direction of "in", "out" or "in/out". This module pairs the
fills into closed trades, first in first out per symbol, so they can go
through the same cost checks as any other trade list.
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

from .costs import Trade

_VOLUME_EPS = 1e-9


@dataclass(frozen=True)
class Deal:
    time: datetime
    symbol: str
    type: str          # buy or sell
    direction: str     # in, out or in/out
    volume: float
    price: float
    commission: float
    swap: float
    profit: float


@dataclass(frozen=True)
class ReportTrade:
    """A closed trade rebuilt from the deals, with what the broker charged.

    commission and swap keep the report's sign: negative is a charge.
    trade.gross_pnl is the deal profit, which already includes the spread
    because MT5 fills at bid and ask.
    """

    symbol: str
    trade: Trade
    close_price: float
    commission: float
    swap: float


class _TableRows(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[str]] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._row is not None and self._cell is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def _decode(raw: bytes) -> str:
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")
    if raw[:3] == b"\xef\xbb\xbf":
        return raw[3:].decode("utf-8")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("utf-16-le")


def _num(text: str) -> float:
    cleaned = text.replace("\xa0", "").replace(" ", "").replace(",", "")
    return float(cleaned) if cleaned else 0.0


def _time(text: str) -> datetime:
    for fmt in ("%Y.%m.%d %H:%M:%S", "%Y.%m.%d %H:%M"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            pass
    raise ValueError(f"unrecognised time: {text!r}")


def read_deals(path: str | Path) -> list[Deal]:
    """Return the buy and sell deals from an MT5 report. Balance, credit and
    other non-trade rows are skipped."""
    parser = _TableRows()
    parser.feed(_decode(Path(path).read_bytes()))

    rows = parser.rows
    start = next((i for i, r in enumerate(rows) if r and r[0] == "Deals"), None)
    if start is None:
        raise ValueError(f"{path}: no Deals table found")
    header = next((r for r in rows[start + 1:] if "Direction" in r), None)
    if header is None:
        raise ValueError(f"{path}: Deals table has no header row")
    col = {name: i for i, name in enumerate(header)}
    needed = ["Time", "Symbol", "Type", "Direction", "Volume", "Price",
              "Commission", "Swap", "Profit"]
    missing = [c for c in needed if c not in col]
    if missing:
        raise ValueError(f"{path}: Deals table lacks columns {missing}")

    deals = []
    for r in rows[rows.index(header) + 1:]:
        if len(r) < len(header):
            if deals:
                break  # the table ended
            continue
        kind = r[col["Type"]].lower()
        if kind not in ("buy", "sell"):
            continue
        deals.append(Deal(
            time=_time(r[col["Time"]]),
            symbol=r[col["Symbol"]],
            type=kind,
            direction=r[col["Direction"]].lower(),
            volume=_num(r[col["Volume"]]),
            price=_num(r[col["Price"]]),
            commission=_num(r[col["Commission"]]),
            swap=_num(r[col["Swap"]]),
            profit=_num(r[col["Profit"]]),
        ))
    return deals


@dataclass
class _Open:
    time: datetime
    side: str
    volume: float
    price: float
    commission: float  # entry commission still attached to the open volume


def pair_deals(deals: list[Deal]) -> list[ReportTrade]:
    """Match exits to entries first in first out, per symbol.

    A partial close splits the entry. An exit that covers several entries
    splits its profit, commission and swap by volume. An "in/out" deal closes
    the open position and opens the remainder the other way.
    """
    book: dict[str, deque[_Open]] = defaultdict(deque)
    out: list[ReportTrade] = []

    for d in sorted(deals, key=lambda x: x.time):
        queue = book[d.symbol]
        remaining = d.volume
        if d.direction in ("out", "in/out"):
            closing = remaining
            if d.direction == "in/out":
                closing = sum(o.volume for o in queue)
            per_lot_profit = d.profit / closing if closing else 0.0
            per_lot_comm = d.commission / d.volume if d.volume else 0.0
            per_lot_swap = d.swap / closing if closing else 0.0
            left = closing
            while left > _VOLUME_EPS and queue:
                o = queue[0]
                take = min(o.volume, left)
                entry_comm = o.commission * take / o.volume
                trade = Trade(open_time=o.time, close_time=d.time, side=o.side,
                              lots=round(take, 8), gross_pnl=per_lot_profit * take,
                              open_price=o.price)
                out.append(ReportTrade(
                    symbol=d.symbol, trade=trade, close_price=d.price,
                    commission=entry_comm + per_lot_comm * take,
                    swap=per_lot_swap * take,
                ))
                o.commission -= entry_comm
                o.volume -= take
                left -= take
                if o.volume <= _VOLUME_EPS:
                    queue.popleft()
            if left > _VOLUME_EPS:
                raise ValueError(f"exit at {d.time} closes {left:g} lots with nothing open")
            remaining = d.volume - closing if d.direction == "in/out" else 0.0
            if d.direction == "in/out" and remaining > _VOLUME_EPS:
                queue.append(_Open(d.time, d.type, remaining, d.price,
                                   per_lot_comm * remaining))
        elif d.direction == "in":
            queue.append(_Open(d.time, d.type, d.volume, d.price, d.commission))
        else:
            raise ValueError(f"unknown deal direction {d.direction!r} at {d.time}")
    return sorted(out, key=lambda t: (t.trade.close_time, t.trade.open_time))


def read_mt5_report(path: str | Path, symbol: str | None = None) -> list[ReportTrade]:
    """Closed trades from an MT5 report, optionally for one symbol only.
    Positions still open at the end of the report are left out."""
    trades = pair_deals(read_deals(path))
    if symbol is not None:
        trades = [t for t in trades if t.symbol == symbol]
    return trades
