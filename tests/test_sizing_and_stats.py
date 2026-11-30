from types import SimpleNamespace

import pytest

from tradeverdict import SymbolSpec, max_drawdown, profit_factor, size_for_risk

SPEC = SymbolSpec(symbol="DEMO", contract_size=100, point=0.01,
                  volume_min=0.01, volume_step=0.01)


def test_size_rounds_down_to_step():
    # 1% of 10,000 = 100; a 3.00 stop costs 300 per lot -> 0.333 -> 0.33
    r = size_for_risk(SPEC, balance=10_000, risk_pct=1.0, stop_distance=3.0)
    assert r.accepted and r.lots == pytest.approx(0.33)


def test_min_lot_refusal():
    # 1% of 500 = 5; a 10.00 stop costs 10 at 0.01 lots -> 2% at minimum lot
    r = size_for_risk(SPEC, balance=500, risk_pct=1.0, stop_distance=10.0)
    assert not r.accepted
    assert r.lots == 0
    assert r.risk_at_min_lot_pct == pytest.approx(2.0)
    assert "minimum lot" in r.reason


def test_exact_step_is_not_lost_to_float_error():
    r = size_for_risk(SPEC, balance=10_000, risk_pct=0.3, stop_distance=1.0)
    assert r.lots == pytest.approx(0.30)


def test_profit_factor_edges():
    assert profit_factor([10, -5]) == 2
    assert profit_factor([10]) == float("inf")


def test_max_drawdown():
    assert max_drawdown([10, -4, -6, 5, -12, 20]) == pytest.approx(17)


def test_from_mt5_symbol_info():
    info = SimpleNamespace(
        name="XAUUSD", trade_contract_size=100.0, point=0.01, spread=15,
        swap_long=-55.0, swap_short=12.0, swap_mode=1, swap_rollover3days=3,
        volume_min=0.01, volume_step=0.01, volume_max=50.0,
    )
    spec = SymbolSpec.from_mt5(info, profit_to_account=0.9, commission_per_lot_rt=6.0)
    assert spec.swap_mode == "points" and spec.swap_triple_day == 3
    assert spec.commission_per_lot_rt == 6.0


def test_from_mt5_unsupported_mode():
    info = SimpleNamespace(name="X", trade_contract_size=1, point=0.01, spread=1,
                           swap_long=0, swap_short=0, swap_mode=2, swap_rollover3days=3,
                           volume_min=0.01, volume_step=0.01, volume_max=1)
    with pytest.raises(ValueError):
        SymbolSpec.from_mt5(info)


def test_weekday_name_in_spec():
    spec = SymbolSpec.from_dict({"symbol": "X", "contract_size": 1, "point": 0.01,
                                 "swap_triple_day": "Friday"})
    assert spec.swap_triple_day == 5
