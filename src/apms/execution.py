"""Execution agent: converts target weights to orders and commits approved batches.

It can only commit an ApprovedBatch carrying a valid compliance token.
"""
from __future__ import annotations

from . import ledger
from .compliance import ApprovedBatch, UnauthorizedExecution
from .models import CURE, REBALANCE, Order, Portfolio
from .rules import CASH_TOL, Limits

BAND = 0.0075      # no-trade band as fraction of NAV (skip dust adjustments)
COST_BUFFER = 0.002


class ExecutionAgent:
    def __init__(self, universe, verify):
        self.by_sym = {i.symbol: i for i in universe}
        self._verify = verify
        self.clipped = False     # set when liquidity clipping left work for tomorrow

    def build_orders(self, client_id: str, limits: Limits, pf: Portfolio, prices: dict, target: dict,
                     withdrawal: float, reason: str) -> list:
        nav = pf.nav(prices)
        investable = max(nav - withdrawal, 0.0)
        self.clipped = False
        sells, buys = [], []
        for s, inst in self.by_sym.items():
            px = prices[s]
            cur_q = pf.qty.get(s, 0.0)
            tw = target.get(s, 0.0)
            if tw <= 0.0:
                if cur_q > 1e-9:
                    sells.append([s, -cur_q])
                continue
            delta_v = tw * investable * (1 - COST_BUFFER) - cur_q * px
            if abs(delta_v) < BAND * nav:
                continue
            q = delta_v / px
            if q < 0:
                q = max(q, -cur_q)
            (buys if q > 0 else sells).append([s, q])
        # liquidity clipping (cure sells are exempt in compliance, so not clipped here)
        if reason != CURE:
            for lst in (sells, buys):
                for row in lst:
                    cap = limits.max_participation * self.by_sym[row[0]].adv_usd * 0.999 / prices[row[0]]
                    if abs(row[1]) > cap:
                        row[1] = cap if row[1] > 0 else -cap
                        self.clipped = True
        if reason == REBALANCE:   # respect the discretionary turnover cap (compliance enforces it too)
            gross = sum(abs(q) * prices[s] for s, q in sells + buys)
            cap = 0.95 * limits.max_rebalance_turnover * nav
            if gross > cap > 0:
                f = cap / gross
                for row in sells + buys:
                    row[1] *= f
                self.clipped = True
        proceeds = sum(-q * prices[s] * (1 - self.by_sym[s].cost_bps / 1e4) for s, q in sells)
        budget = pf.cash + proceeds - withdrawal - limits.scaled(0.85).min_cash * investable
        want = sum(q * prices[s] * (1 + self.by_sym[s].cost_bps / 1e4) for s, q in buys)
        if want > max(budget, 0.0):
            f = max(budget, 0.0) / want if want > 0 else 0.0
            for row in buys:
                row[1] *= f
        return [Order(client_id, s, q, reason) for s, q in sells + buys if abs(q * prices[s]) > 1.0 or (q < 0 and s in pf.qty and abs(q + pf.qty[s]) < 1e-9)]

    def liquidate_all(self, client_id: str, pf: Portfolio) -> list:
        return [Order(client_id, s, -q, CURE) for s, q in pf.qty.items() if q > 1e-9]

    def execute(self, pf: Portfolio, prices: dict, batch: ApprovedBatch):
        """Commit an approved batch. Returns (cost_usd, actual_cashflow)."""
        if not isinstance(batch, ApprovedBatch) or not self._verify(batch):
            raise UnauthorizedExecution("missing or invalid compliance token")
        cash, qty, cost, actual = ledger.apply_batch(self.by_sym, pf.cash, pf.qty, prices, batch.orders, batch.cashflow)
        if cash < -CASH_TOL:
            raise UnauthorizedExecution("execution would create negative cash")
        pf.cash, pf.qty = cash, qty
        return cost, actual
