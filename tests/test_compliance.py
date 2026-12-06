"""Compliance gate + execution guard: no trade without a valid token; adversarial orders rejected."""
import dataclasses
import math

import pytest

from apms.compliance import ApprovedBatch, ComplianceAgent, UnauthorizedExecution
from apms.execution import ExecutionAgent
from apms.models import CURE, REBALANCE, ClientProfile, Order, Portfolio
from apms.rules import limits_for
from apms.universe import build_universe

U = build_universe()
PX = {i.symbol: 100.0 for i in U}
KEY = b"k" * 32


def setup(rt=3, **kw):
    ca = ComplianceAgent(U, key=KEY)
    ex = ExecutionAgent(U, ca.verify)
    lim = limits_for(ClientProfile("C1", rt, 1e6, **kw))
    return ca, ex, lim


def review(ca, lim, orders, cash=1e6, qty=None, prices=PX, cashflow=0.0, day=1):
    return ca.review("C1", day, lim, qty or {}, cash, prices, orders, cashflow)


def test_valid_batch_approved_and_executes():
    ca, ex, lim = setup()
    d = review(ca, lim, [Order("C1", "EQ_BRD", 1000.0, REBALANCE)])
    assert d.approved
    pf = Portfolio(1e6)
    ex.execute(pf, PX, d.batch)
    assert pf.qty["EQ_BRD"] == 1000.0 and pf.cash < 9e5 + 1


@pytest.mark.parametrize("order,why", [
    (Order("C1", "TECH1", 1000.0, REBALANCE), "SINGLE"),          # 10% > 8% cap
    (Order("C1", "BTC", 10.0, REBALANCE), "UNSUITABLE_BUY"),      # crypto not allowed for rt3
    (Order("C1", "GOLD", -5.0, REBALANCE), "SHORT_SELL"),
    (Order("C1", "NOPE", 5.0, REBALANCE), "UNKNOWN_INSTRUMENT"),
    (Order("C2", "GOLD", 5.0, REBALANCE), "WRONG_CLIENT"),
    (Order("C1", "GOLD", float("nan"), REBALANCE), "BAD_QTY"),
    (Order("C1", "GOLD", 0.0, REBALANCE), "BAD_QTY"),
    (Order("C1", "UTIL1", 100_000.0, REBALANCE), "LIQUIDITY"),    # $10M vs 2% of $20M ADV
    (Order("C1", "EQ_BRD", 9000.0, REBALANCE), "TURNOVER"),       # 90% of NAV > 35% cap
    (Order("C1", "GOVT_S", 9999.0, CURE), "NEG_CASH"),       # cost pushes cash negative
])
def test_adversarial_orders_rejected(order, why):
    ca, _, lim = setup()
    d = review(ca, lim, [order])
    assert not d.approved and d.batch is None
    seen = " ".join(d.reasons) + " " + " ".join(v.rule for v in d.violations)
    assert why in seen, seen


def test_leverage_rejected_via_cashflow_drain():
    ca, _, lim = setup()
    # buying with all cash then withdrawing more than is left must not create negative cash:
    d = review(ca, lim, [Order("C1", "GOVT_S", 9000.0, CURE)], cashflow=-2e5)
    # withdrawal is capped at available cash; the resulting state breaches MIN_CASH -> rejected
    assert not d.approved


@pytest.mark.parametrize("bad", [float("nan"), 0.0, -3.0, float("inf")])
def test_bad_prices_rejected(bad):
    ca, _, lim = setup()
    px = dict(PX, GOLD=bad)
    d = review(ca, lim, [], prices=px)
    assert not d.approved and any(r.startswith("BAD_PRICE") for r in d.reasons)


def test_execution_refuses_forged_and_tampered_batches():
    ca, ex, lim = setup()
    d = review(ca, lim, [Order("C1", "EQ_BRD", 1000.0, REBALANCE)])
    pf = Portfolio(1e6)
    forged = ApprovedBatch("C1", 1, (Order("C1", "EQ_BRD", 1000.0, REBALANCE),), 0.0, "00" * 32)
    with pytest.raises(UnauthorizedExecution):
        ex.execute(pf, PX, forged)
    tampered = dataclasses.replace(d.batch, orders=(Order("C1", "EQ_BRD", 5000.0, REBALANCE),))
    with pytest.raises(UnauthorizedExecution):
        ex.execute(pf, PX, tampered)
    wrong_client = dataclasses.replace(d.batch, client_id="C9")
    with pytest.raises(UnauthorizedExecution):
        ex.execute(pf, PX, wrong_client)
    with pytest.raises(UnauthorizedExecution):
        ex.execute(pf, PX, "not a batch")  # raw orders / arbitrary objects are refused
    assert pf.qty == {} and pf.cash == 1e6        # nothing leaked through


def test_token_from_another_gate_instance_is_invalid():
    ca, _, lim = setup()
    other = ComplianceAgent(U, key=b"z" * 32)
    ex_other = ExecutionAgent(U, other.verify)
    d = review(ca, lim, [Order("C1", "EQ_BRD", 100.0, REBALANCE)])
    with pytest.raises(UnauthorizedExecution):
        ex_other.execute(Portfolio(1e6), PX, d.batch)


def test_cure_sell_of_unsuitable_position_is_approved_and_unlocks_compliance():
    ca, _, _ = setup()
    lim = limits_for(ClientProfile("C1", 1, 1e6))      # rt1: TECH1 (risk 4) is unsuitable
    qty = {"TECH1": 500.0}
    assert not review(ca, lim, [], cash=950_000.0, qty=qty).approved          # holding as-is is a breach
    d = review(ca, lim, [Order("C1", "TECH1", -500.0, CURE)], cash=950_000.0, qty=qty)
    assert d.approved


def test_liquidate_all_is_always_compliant():
    ca, ex, _ = setup()
    for rt in range(1, 6):
        lim = limits_for(ClientProfile("C1", rt, 1e6, esg_exclude=True, restricted={"HLTH1"}))
        pf = Portfolio(1000.0, {"TECH1": 3000.0, "BTC": 20.0, "HLTH1": 900.0, "GOLD": 100.0})
        d = review(ca, lim, ex.liquidate_all("C1", pf), cash=pf.cash, qty=pf.qty)
        assert d.approved, (rt, d.reasons, d.violations)
