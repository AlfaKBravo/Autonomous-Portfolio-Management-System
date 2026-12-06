"""Compliance agent: the only component able to authorise trades.

review() checks a proposed batch pre-trade (per-order rules + the full post-trade
portfolio against hard limits). Approval yields an HMAC-signed ApprovedBatch;
the execution agent refuses anything without a valid token, so there is no code
path from proposal to fill that bypasses this gate.
"""
from __future__ import annotations

import hashlib
import hmac
import math
import os
from dataclasses import dataclass

from . import ledger
from .models import CURE, REBALANCE, Order
from .rules import EPS, Limits, Violation, eligible, evaluate


class UnauthorizedExecution(Exception):
    pass


@dataclass(frozen=True)
class ApprovedBatch:
    client_id: str
    day: int
    orders: tuple
    cashflow: float
    token: str


@dataclass
class Decision:
    approved: bool
    batch: ApprovedBatch | None
    reasons: list           # per-order rejection reasons (strings)
    violations: list        # post-trade hard-limit violations (Violation)


def _canon(client_id: str, day: int, orders, cashflow: float) -> bytes:
    body = ";".join(f"{o.symbol}:{o.qty:.10f}:{o.reason}" for o in orders)
    return f"{client_id}|{day}|{cashflow:.4f}|{body}".encode()


class ComplianceAgent:
    def __init__(self, universe, key: bytes | None = None):
        self.by_sym = {i.symbol: i for i in universe}
        self._key = key or os.urandom(32)

    # -- token handling -----------------------------------------------------
    def _sign(self, client_id, day, orders, cashflow) -> str:
        return hmac.new(self._key, _canon(client_id, day, orders, cashflow), hashlib.sha256).hexdigest()

    def verify(self, batch: ApprovedBatch) -> bool:
        good = self._sign(batch.client_id, batch.day, batch.orders, batch.cashflow)
        return hmac.compare_digest(good, batch.token or "")

    # -- the gate -----------------------------------------------------------
    def review(self, client_id: str, day: int, limits: Limits, qty: dict, cash: float,
               prices: dict, orders: list, cashflow: float = 0.0) -> Decision:
        reasons: list = []
        # market-data sanity (adversarial: stale / NaN / non-positive prices)
        for s, p in prices.items():
            if not (isinstance(p, (int, float)) and math.isfinite(p) and p > 0):
                reasons.append(f"BAD_PRICE:{s}")
        if not math.isfinite(cashflow):
            reasons.append("BAD_CASHFLOW")
        if reasons:
            return Decision(False, None, reasons, [])

        nav = cash + sum(q * prices[s] for s, q in qty.items())
        turnover = 0.0
        for o in orders:
            if o.client_id != client_id:
                reasons.append(f"WRONG_CLIENT:{o.symbol}")
                continue
            inst = self.by_sym.get(o.symbol)
            if inst is None:
                reasons.append(f"UNKNOWN_INSTRUMENT:{o.symbol}")
                continue
            if not math.isfinite(o.qty) or o.qty == 0:
                reasons.append(f"BAD_QTY:{o.symbol}")
                continue
            notional = abs(o.qty) * prices[o.symbol]
            if o.qty < 0 and -o.qty > qty.get(o.symbol, 0.0) + 1e-9:
                reasons.append(f"SHORT_SELL:{o.symbol}")
            if o.qty > 0 and not eligible(limits, inst):
                reasons.append(f"UNSUITABLE_BUY:{o.symbol}")
            if o.reason != CURE and notional > limits.max_participation * inst.adv_usd + 1e-6:
                reasons.append(f"LIQUIDITY:{o.symbol}")
            if o.reason == REBALANCE:
                turnover += notional
        if nav > 0 and turnover > limits.max_rebalance_turnover * nav + 1e-6:
            reasons.append("TURNOVER")

        if reasons:   # never simulate a structurally invalid batch (unknown symbol, NaN qty, ...)
            return Decision(False, None, reasons, [])

        post_cash, post_qty, _, _ = ledger.apply_batch(self.by_sym, cash, qty, prices, orders, cashflow)
        viol = evaluate(limits, self.by_sym, post_qty, post_cash, prices)
        if reasons or viol:
            return Decision(False, None, reasons, viol)
        tup = tuple(orders)
        return Decision(True, ApprovedBatch(client_id, day, tup, cashflow, self._sign(client_id, day, tup, cashflow)), [], [])
