"""Single source of truth for fill arithmetic.

Compliance simulates a batch with `apply_batch` before approving it and the
execution agent uses the *same function* to commit it, so what was checked is
exactly what is executed (also used by the audit-log replay test).
"""
from __future__ import annotations


def apply_batch(universe_by_sym: dict, cash: float, qty: dict, prices: dict, orders, cashflow: float):
    """Return (cash, qty, cost_usd, actual_cashflow). Pure: inputs are not mutated.

    Sells are applied before buys. `cashflow` < 0 is a requested withdrawal and is
    capped at the cash available after fills; > 0 is a deposit.
    """
    q = dict(qty)
    cost = 0.0
    for o in sorted(orders, key=lambda o: o.qty):
        inst = universe_by_sym[o.symbol]
        px = prices[o.symbol]
        c = inst.cost_bps / 1e4
        notional = abs(o.qty) * px
        if o.qty >= 0:
            cash -= notional * (1 + c)
        else:
            cash += notional * (1 - c)
        cost += notional * c
        nq = q.get(o.symbol, 0.0) + o.qty
        q[o.symbol] = 0.0 if abs(nq) < 1e-9 else nq
    if cashflow < 0:
        actual = -min(-cashflow, max(cash, 0.0))
    else:
        actual = cashflow
    cash += actual
    q = {s: v for s, v in q.items() if v != 0.0}
    return cash, q, cost, actual
