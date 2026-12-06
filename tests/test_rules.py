"""Unit + edge-case tests for the rule engine; cross-checked against the independent oracle."""
import random

import pytest

import oracle
from apms.models import ClientProfile
from apms.rules import evaluate, limits_for
from apms.universe import build_universe

U = build_universe()
BY = {i.symbol: i for i in U}
PX = {i.symbol: 100.0 for i in U}


def lim(rt=3, **kw):
    return limits_for(ClientProfile("T", rt, 1e6, **kw))


def rules(l, cash, qty):
    return {v.rule for v in evaluate(l, BY, qty, cash, PX)}


def test_empty_cash_portfolio_is_compliant():
    for rt in range(1, 6):
        assert rules(lim(rt), 1e6, {}) == set()


def test_single_name_boundary_exact_ok_epsilon_breach():
    l = lim(3)  # single cap 8%
    nav = 1_000_000
    ok = {"TECH1": 0.08 * nav / 100}
    assert "SINGLE" not in rules(l, nav - 0.08 * nav, ok)
    over = {"TECH1": 0.0801 * nav / 100}
    assert "SINGLE" in rules(l, nav - 0.0801 * nav, over)


def test_each_rule_fires():
    assert "NEG_CASH" in rules(lim(), -5.0, {})
    assert "SHORT" in rules(lim(), 1e6, {"GOLD": -1.0})
    assert "UNSUITABLE" in rules(lim(1), 5e5, {"TECH1": 1000.0})          # risk 4 > max 2
    assert "EXCLUDED" in rules(lim(3, restricted={"HLTH1"}), 9.9e5, {"HLTH1": 100.0})
    assert "EXCLUDED" in rules(lim(5, esg_exclude=True), 9.9e5, {"ENRG1": 100.0})
    assert "EXCLUDED" in rules(lim(5, excluded_sectors={"Tech"}), 9.9e5, {"TECH1": 100.0})
    assert "SECTOR" in rules(lim(3), 6e5, {"HLTH1": 1500.0, "HLTH2": 1500.0})
    assert "CLASS_MAX" in rules(lim(2), 4e5, {"EQ_BRD": 6000.0})
    assert "CLASS_MAX" in rules(lim(4), 9e5, {"BTC": 1000.0}) or "UNSUITABLE" in rules(lim(4), 9e5, {"BTC": 1000.0})
    assert "MIN_DEFENSIVE" in rules(lim(1), 0.1e6, {"EQ_LOWVOL": 9000.0})
    assert "MIN_CASH" in rules(lim(3), 0.0, {"GOVT_S": 10000.0})


def test_zero_or_negative_nav_flagged():
    assert "NAV_NONPOSITIVE" in rules(lim(), 0.0, {})


def test_scaled_limits_are_strictly_tighter():
    l = lim(3)
    s = l.scaled(0.85)
    assert s.max_single < l.max_single and s.max_sector < l.max_sector
    assert s.min_cash > l.min_cash and s.min_defensive > l.min_defensive


@pytest.mark.parametrize("seed", range(5))
def test_rule_engine_agrees_with_independent_oracle_on_random_portfolios(seed):
    rng = random.Random(seed)
    syms = list(BY)
    for _ in range(600):
        rt = rng.randint(1, 5)
        p = ClientProfile("T", rt, 1e6,
                          excluded_sectors=set(rng.sample(["Tech", "Energy", "Health"], rng.randint(0, 2))),
                          esg_exclude=rng.random() < .3,
                          restricted=set(rng.sample(syms, rng.randint(0, 2))))
        l = limits_for(p)
        qty = {s: rng.uniform(0, 400) for s in rng.sample(syms, rng.randint(0, 8))}
        prices = {s: rng.uniform(20, 300) for s in syms}
        invested = sum(q * prices[s] for s, q in qty.items())
        cash = rng.uniform(0, 3e5) if rng.random() < .8 else -rng.uniform(0, 1e5)
        mine = bool(evaluate(l, BY, qty, cash, prices))
        theirs = bool(oracle.breaches(rt, p.excluded_sectors, p.esg_exclude, p.restricted, U, cash, qty, prices))
        assert mine == theirs, (rt, qty, cash)
