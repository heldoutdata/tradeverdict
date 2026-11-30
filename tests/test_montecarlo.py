import pytest

from tradeverdict import drawdown_monte_carlo
from tradeverdict.montecarlo import _percentile

PNLS = [50, -20, 30, -60, 10, 40, -30, 25, -15, 35] * 10


def test_same_seed_same_result():
    a = drawdown_monte_carlo(PNLS, runs=500, seed=3)
    b = drawdown_monte_carlo(PNLS, runs=500, seed=3)
    assert a == b


def test_ordering_of_percentiles():
    r = drawdown_monte_carlo(PNLS, runs=1000)
    assert 0 <= r.median_drawdown <= r.p95_drawdown <= r.worst_drawdown


def test_all_winners_never_draw_down():
    r = drawdown_monte_carlo([5, 10, 1], runs=200)
    assert r.worst_drawdown == 0


def test_all_losers_draw_down_the_full_sum():
    r = drawdown_monte_carlo([-5, -10, -1], runs=200)
    assert r.median_drawdown == pytest.approx(16)


def test_shuffle_never_loses_money_when_net_is_positive():
    r = drawdown_monte_carlo(PNLS, runs=300, method="shuffle")
    assert r.share_losing_runs == 0


def test_bootstrap_can_lose_with_a_thin_edge():
    thin = [10, -9.5] * 50
    r = drawdown_monte_carlo(thin, runs=2000, method="bootstrap")
    assert 0.2 < r.share_losing_runs < 0.8


def test_balance_percentage():
    r = drawdown_monte_carlo(PNLS, runs=200, balance=1000)
    assert r.p95_drawdown_pct == pytest.approx(r.p95_drawdown / 10)


def test_percentile_interpolation():
    assert _percentile([0, 10], 50) == 5
    assert _percentile([1, 2, 3, 4, 5], 100) == 5


def test_bad_inputs():
    with pytest.raises(ValueError):
        drawdown_monte_carlo([], runs=10)
    with pytest.raises(ValueError):
        drawdown_monte_carlo([1], method="other")
    with pytest.raises(ValueError):
        drawdown_monte_carlo([1], runs=0)
