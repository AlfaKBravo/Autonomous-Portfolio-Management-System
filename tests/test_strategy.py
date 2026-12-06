"""Property tests: strategy targets must satisfy HARD limits for any mandate, before the gate."""
import random

import pytest

import oracle
from apms.models import ClientProfile
from apms.rules import limits_for
from apms.strategy import StrategyAgent, waterfill
from apms.universe import build_universe

U = build_universe()
BY = {i.symbol: i for i in U}
SECTORS = ["Tech", "Financials", "Health", "Consumer", "Utilities", "Energy"]


def check_weights(rt, p, w):
    prices = {i.symbol: 100.0 for i in U}
    cash = 1.0 - sum(w.values())
    assert cash >= -1e-9
    qty = {s: x / 100.0 for s, x in w.items()}
    return oracle.breaches(rt, p.excluded_sectors, p.esg_exclude, p.restricted, U, cash, qty, prices)


@pytest.mark.parametrize("seed", range(6))
def test_targets_always_inside_hard_limits(seed):
    rng = random.Random(seed)
    sa = StrategyAgent()
    stocks = [i.symbol for i in U if i.single_name]
    for _ in range(300):
        rt = rng.randint(1, 5)
        p = ClientProfile("T", rt, 1e6, set(rng.sample(SECTORS, rng.randint(0, 4))),
                          rng.random() < .4, set(rng.sample(stocks, rng.randint(0, 5))))
        signals = {i.symbol: rng.uniform(-2, 2) for i in U}
        scale = rng.choice([0.3, 0.5, 0.8, 1.0])
        w = sa.target_weights(limits_for(p), rt, U, signals, scale)
        assert check_weights(rt, p, w) == []
        d = sa.defensive_weights(limits_for(p), U)
        assert check_weights(rt, p, d) == []


def test_waterfill_respects_caps_and_redistributes():
    raw = {"a": 1.0, "b": 1.0, "c": 1.0}
    w = waterfill(raw, 0.9, {"a": 0.1, "b": 1.0, "c": 1.0}, {}, {})
    assert abs(w["a"] - 0.1) < 1e-9 and abs(sum(w.values()) - 0.9) < 1e-9
    w = waterfill(raw, 0.9, {k: 0.2 for k in raw}, {}, {})          # infeasible: leftover stays unallocated
    assert abs(sum(w.values()) - 0.6) < 1e-9
    w = waterfill(raw, 0.9, {k: 1.0 for k in raw}, {"a": "S", "b": "S"}, {"S": 0.3})
    assert w["a"] + w["b"] <= 0.3 + 1e-9 and abs(sum(w.values()) - 0.9) < 1e-9
