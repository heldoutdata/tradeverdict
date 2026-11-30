from datetime import datetime

import pytest

from tradeverdict import SymbolSpec, Trade, apply_costs, summarize, with_lots

# Made-up round numbers for a gold-like contract. Not any broker's real terms.
SPEC = SymbolSpec(
    symbol="DEMO", contract_size=100, point=0.01, spread_points=20,
    commission_per_lot_rt=7.0, swap_long=-50, swap_short=10,
    swap_mode="points", swap_triple_day=3,
)


def trade(side="buy", lots=0.5, pnl=100.0, open_day=2, close_day=3, price=None):
    return Trade(datetime(2026, 11, open_day, 10), datetime(2026, 11, close_day, 10),
                 side, lots, pnl, price)


def test_spread_and_commission():
    (c,) = apply_costs([trade(open_day=2, close_day=2)], SPEC)
    assert c.spread == pytest.approx(20 * 0.01 * 100 * 0.5)  # 10.0
    assert c.commission == pytest.approx(3.5)
    assert c.swap == 0
    assert c.net_pnl == pytest.approx(100 - 10 - 3.5)


def test_points_swap_long_triple():
    (c,) = apply_costs([trade(open_day=4, close_day=5)], SPEC)  # Wed night
    assert c.swap_nights == 3
    assert c.swap == pytest.approx(3 * -50 * 0.01 * 100 * 0.5)  # -75


def test_short_swap_credit_not_stressed():
    (c,) = apply_costs([trade(side="sell")], SPEC, cost_multiplier=2.0)
    assert c.swap == pytest.approx(10 * 0.01 * 100 * 0.5)  # +5, unchanged
    assert c.commission == pytest.approx(7.0)


def test_swap_charge_is_stressed():
    (c,) = apply_costs([trade()], SPEC, cost_multiplier=1.5)
    assert c.swap == pytest.approx(-25 * 1.5)


def test_spread_included_skips_spread():
    (c,) = apply_costs([trade()], SPEC, spread_included=True)
    assert c.spread == 0


def test_spread_included_charges_only_the_extra_under_stress():
    (c,) = apply_costs([trade()], SPEC, spread_included=True, cost_multiplier=1.5)
    assert c.spread == pytest.approx(0.5 * 10.0)


def test_profit_currency_conversion():
    spec = SymbolSpec.from_dict({**SPEC.__dict__, "profit_to_account": 0.9})
    (c,) = apply_costs([trade(open_day=2, close_day=2)], spec)
    assert c.spread == pytest.approx(9.0)
    assert c.commission == pytest.approx(3.5)  # already in account currency


def test_money_mode():
    spec = SymbolSpec(symbol="X", contract_size=1, point=0.01, swap_long=-4.0,
                      swap_mode="money")
    (c,) = apply_costs([trade(lots=2)], spec)
    assert c.swap == pytest.approx(-8.0)


def test_interest_mode():
    spec = SymbolSpec(symbol="IDX", contract_size=1, point=0.1, swap_long=-3.6,
                      swap_mode="interest")
    (c,) = apply_costs([trade(lots=1, price=20000.0)], spec)
    # 20,000 notional * 3.6% / 360 = 2.0 per night
    assert c.swap == pytest.approx(-2.0)


def test_interest_mode_needs_price():
    spec = SymbolSpec(symbol="IDX", contract_size=1, point=0.1, swap_mode="interest")
    with pytest.raises(ValueError):
        apply_costs([trade()], spec)


def test_summary_and_cost_share():
    trades = [trade(pnl=100, open_day=2, close_day=2), trade(pnl=-40, open_day=3, close_day=3)]
    s = summarize(apply_costs(trades, SPEC))
    assert s.trades == 2
    assert s.gross == pytest.approx(60)
    assert s.net == pytest.approx(60 - 2 * 13.5)
    assert s.profit_factor == pytest.approx(86.5 / 53.5)
    assert s.costs_share_of_gross == pytest.approx(27 / 60)


def test_with_lots_scales_pnl():
    t = with_lots(trade(lots=0.5, pnl=100), 0.1)
    assert t.lots == 0.1 and t.gross_pnl == pytest.approx(20)


def test_bad_inputs():
    with pytest.raises(ValueError):
        trade(side="long")
    with pytest.raises(ValueError):
        Trade(datetime(2026, 11, 3), datetime(2026, 11, 2), "buy", 1, 0)
    with pytest.raises(ValueError):
        SymbolSpec(symbol="X", contract_size=1, point=0.01, swap_mode="weird")
    with pytest.raises(ValueError):
        SymbolSpec.from_dict({"symbol": "X", "contract_size": 1, "point": 0.01, "typo": 1})
