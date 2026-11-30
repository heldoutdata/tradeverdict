"""The fixture copies the layout of an MT5 tester report. All deals are made up."""

from datetime import datetime

import pytest

from tradeverdict import read_trades_csv
from tradeverdict.cli import main
from tradeverdict.mt5_report import Deal, pair_deals, read_deals, read_mt5_report

HEADER = ["Time", "Deal", "Symbol", "Type", "Direction", "Volume", "Price", "Order",
          "Commission", "Swap", "Profit", "Balance", "Comment"]

# time, symbol, type, direction, volume, price, commission, swap, profit
DEALS = [
    ("2024.03.04 10:00:00", "DEMO", "buy", "in", "0.30", "2 050.10", "-0.60", "0.00", "0.00"),
    ("2024.03.04 15:00:00", "DEMO", "sell", "out", "0.10", "2 055.10", "-0.20", "0.00", "50.00"),
    ("2024.03.06 09:00:00", "DEMO", "sell", "out", "0.20", "2 040.10", "-0.40", "-12.00", "-200.00"),
    ("2024.03.07 11:00:00", "DEMO", "sell", "in", "0.10", "2 060.00", "-0.20", "0.00", "0.00"),
    ("2024.03.07 12:00:00", "DEMO", "buy", "in/out", "0.30", "2 058.00", "-0.60", "0.00", "20.00"),
    ("2024.03.08 16:00:00", "DEMO", "sell", "out", "0.20", "2 070.00", "-0.40", "-3.00", "240.00"),
    ("2024.03.08 17:00:00", "OTHER", "buy", "in", "1.00", "1.10000", "-7.00", "0.00", "0.00"),
    ("2024.03.08 18:00:00", "OTHER", "sell", "out", "1.00", "1.10100", "0.00", "0.00", "100.00"),
]


def _report(tmp_path, deals=DEALS, encoding="utf-16"):
    rows = ['<tr><td>2024.03.01 00:00:00</td><td>1</td><td></td><td>balance</td><td></td>'
            '<td></td><td></td><td></td><td>0.00</td><td>0.00</td><td>10 000.00</td>'
            '<td>10 000.00</td><td></td></tr>']
    for n, (t, sym, typ, dirn, vol, price, comm, swap, profit) in enumerate(deals, start=2):
        cells = [t, str(n), sym, typ, dirn, vol, price, str(n), comm, swap, profit, "0.00", ""]
        rows.append("<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
    html = (
        "<html><body><table>"
        "<tr><th colspan=13>Orders</th></tr><tr><td>ignored</td></tr>"
        '<tr align="center"><th colspan="13"><div><b>Deals</b></div></th></tr>'
        "<tr>" + "".join(f"<td nowrap><b>{h}</b></td>" for h in HEADER) + "</tr>"
        + "".join(rows)
        + "<tr><td></td></tr></table></body></html>"
    )
    path = tmp_path / "report.htm"
    path.write_bytes(html.encode(encoding))
    return path


def test_reads_deals_and_skips_balance(tmp_path):
    deals = read_deals(_report(tmp_path))
    assert len(deals) == len(DEALS)
    assert deals[0].price == pytest.approx(2050.10)
    assert deals[0].time == datetime(2024, 3, 4, 10)


def test_utf8_report_also_works(tmp_path):
    assert len(read_deals(_report(tmp_path, encoding="utf-8"))) == len(DEALS)


def test_partial_close_splits_the_entry(tmp_path):
    trades = read_mt5_report(_report(tmp_path), symbol="DEMO")
    first, second = trades[0], trades[1]
    assert first.trade.lots == pytest.approx(0.10)
    assert first.trade.gross_pnl == pytest.approx(50.0)
    assert first.commission == pytest.approx(-0.40)  # a third of entry + all of exit
    assert second.trade.lots == pytest.approx(0.20)
    assert second.trade.gross_pnl == pytest.approx(-200.0)
    assert second.swap == pytest.approx(-12.0)
    assert second.trade.open_price == pytest.approx(2050.10)


def test_in_out_reverses_the_position(tmp_path):
    trades = read_mt5_report(_report(tmp_path), symbol="DEMO")
    short, long_ = trades[2], trades[3]
    assert short.trade.side == "sell" and short.trade.lots == pytest.approx(0.10)
    assert short.trade.gross_pnl == pytest.approx(20.0)
    assert long_.trade.side == "buy" and long_.trade.lots == pytest.approx(0.20)
    assert long_.trade.open_price == pytest.approx(2058.0)
    assert long_.trade.gross_pnl == pytest.approx(240.0)


def test_totals_match_the_deals(tmp_path):
    path = _report(tmp_path)
    deals = read_deals(path)
    trades = read_mt5_report(path)
    assert sum(t.trade.gross_pnl for t in trades) == pytest.approx(sum(d.profit for d in deals))
    assert sum(t.commission for t in trades) == pytest.approx(sum(d.commission for d in deals))
    assert sum(t.swap for t in trades) == pytest.approx(sum(d.swap for d in deals))


def test_exit_without_entry_is_an_error():
    d = Deal(datetime(2024, 1, 1), "X", "sell", "out", 1.0, 1.0, 0, 0, 0)
    with pytest.raises(ValueError):
        pair_deals([d])


def test_open_position_at_end_is_left_out():
    d = Deal(datetime(2024, 1, 1), "X", "buy", "in", 1.0, 1.0, 0, 0, 0)
    assert pair_deals([d]) == []


def test_no_deals_table(tmp_path):
    p = tmp_path / "x.htm"
    p.write_text("<html><table><tr><td>Orders</td></tr></table></html>")
    with pytest.raises(ValueError):
        read_deals(p)


def test_cli_round_trip(tmp_path, capsys):
    out = tmp_path / "trades.csv"
    assert main(["import-mt5", str(_report(tmp_path)), "-o", str(out)]) == 2  # two symbols
    assert main(["import-mt5", str(_report(tmp_path)), "-o", str(out), "--symbol", "DEMO"]) == 0
    trades = read_trades_csv(out)
    assert len(trades) == 4
    assert sum(t.gross_pnl for t in trades) == pytest.approx(110.0)
    assert "4 closed trades" in capsys.readouterr().out
