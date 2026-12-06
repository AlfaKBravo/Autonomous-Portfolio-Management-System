"""Orchestrator: runs every client through the daily agent loop.

Per client per day:
  market data -> events/KYC -> pre-trade state check -> [risk agent -> strategy agent ->
  execution builds orders -> compliance gate -> (fallback chain) -> execution commits]
  -> post-trade hard-limit attestation (any residual violation is counted as a breach).
"""
from __future__ import annotations

import math
import time
from collections import Counter
from dataclasses import dataclass, field

from . import clients as cl
from .audit import AuditLog
from .compliance import ComplianceAgent
from .execution import ExecutionAgent
from .market import RF_ANNUAL, Market
from .models import CURE, ONBOARD, REBALANCE, WITHDRAWAL, Portfolio
from .risk import RiskAgent
from .rules import evaluate, limits_for
from .strategy import StrategyAgent
from .universe import build_universe

AMBER = 0.95
REBALANCE_EVERY = 21


@dataclass
class ClientState:
    profile: object
    pf: Portfolio
    prev_nav: float
    index: float = 1.0
    peak: float = 1.0
    rets: list = field(default_factory=list)
    applied_scale: float = 1.0
    pending: bool = False
    cost: float = 0.0
    breaches: int = 0
    excursions_market: int = 0
    excursions_profile: int = 0


@dataclass
class Results:
    days: int
    n_clients: int
    states: dict
    counters: Counter
    latencies_us: list
    runtime_s: float
    audit_head: str
    audit_entries: int
    snapshots: list | None
    breach_log: list
    universe: list
    market: Market


class Engine:
    def __init__(self, n_clients=50, days=504, seed=42, risk_agent=True, record=False,
                 audit_path=None, keep_audit=False, events_per_client=(2, 5), key=None):
        self.n_clients, self.days, self.seed = n_clients, days, seed
        self.universe = build_universe()
        self.by_sym = {i.symbol: i for i in self.universe}
        self.market = Market(self.universe, days, seed)
        self.profiles = cl.generate_clients(n_clients, seed, self.universe)
        self.events = cl.generate_events(self.profiles, days, seed, self.universe, events_per_client)
        self.audit = AuditLog(audit_path, keep=keep_audit)
        self.compliance = ComplianceAgent(self.universe, key=key)
        self.execution = ExecutionAgent(self.universe, self.compliance.verify)
        self.strategy = StrategyAgent()
        self.risk = RiskAgent(enabled=risk_agent)
        self.record = record

    # ------------------------------------------------------------------
    def run(self) -> Results:
        t_start = time.perf_counter()
        states = {p.client_id: ClientState(p, Portfolio(p.capital), p.capital) for p in self.profiles}
        counters: Counter = Counter()
        lat: list = []
        snaps: list | None = [] if self.record else None
        breach_log: list = []
        for t in range(self.days):
            prices = self.market.prices[t]
            signals = self.market.momentum_z(t)
            for p in self.profiles:
                self._step(t, prices, signals, states[p.client_id], counters, lat, snaps, breach_log)
        self.audit.close()
        return Results(self.days, self.n_clients, states, counters, lat, time.perf_counter() - t_start,
                       self.audit.head, self.audit.seq, snaps, breach_log, self.universe, self.market)

    # ------------------------------------------------------------------
    def _review(self, st, t, limits, prices, orders, cashflow, counters, lat):
        t0 = time.perf_counter()
        d = self.compliance.review(st.profile.client_id, t, limits, st.pf.qty, st.pf.cash, prices, orders, cashflow)
        lat.append((time.perf_counter() - t0) * 1e6)
        counters["reviews"] += 1
        if not d.approved:
            counters["rejections"] += 1
            for r in d.reasons:
                counters["rej:" + r.split(":")[0]] += 1
            for v in d.violations:
                counters["rej:" + v.rule] += 1
        return d

    def _step(self, t, prices, signals, st, counters, lat, snaps, breach_log):
        p, pf = st.profile, st.pf
        cid = p.client_id
        if t > 0:
            pf.cash *= 1 + self.market.rf_daily
        # ---- events -------------------------------------------------
        deposit = withdrawal = 0.0
        profile_changed = False
        nav_mark = pf.nav(prices)
        for ev in self.events.get((t, cid), []):
            if ev.kind == "deposit":
                deposit += ev.value * nav_mark
            elif ev.kind == "withdrawal":
                withdrawal += ev.value * nav_mark
            elif cl.apply_profile_event(p, ev):
                profile_changed = True
            self.audit.append(t, cid, "kyc", "event", {"kind": ev.kind, "value": ev.value if not isinstance(ev.value, float) else round(ev.value, 4)})
        pf.cash += deposit
        limits = limits_for(p)

        # ---- pre-trade state ----------------------------------------
        pre_hard = evaluate(limits, self.by_sym, pf.qty, pf.cash, prices)
        pre_amber = [] if pre_hard else evaluate(limits.scaled(AMBER), self.by_sym, pf.qty, pf.cash, prices)
        if pre_hard:
            if profile_changed:
                st.excursions_profile += 1
            else:
                st.excursions_market += 1
            self.audit.append(t, cid, "compliance", "pretrade_excursion",
                              {"rules": sorted({v.rule for v in pre_hard}), "cause": "profile" if profile_changed else "market"})

        nav_pre = pf.nav(prices)
        ret_pre = nav_pre / (st.prev_nav + deposit) - 1 if t > 0 else 0.0
        idx_pre = st.index * (1 + ret_pre)
        scale = self.risk.scale(p.risk_tolerance, st.rets + [ret_pre], idx_pre, max(st.peak, idx_pre), st.applied_scale)

        # ---- decide whether to act ----------------------------------
        reason = None
        if t == 0:
            reason = ONBOARD
        elif pre_hard or pre_amber:
            reason = CURE
        elif withdrawal > 0:
            reason = WITHDRAWAL
        elif profile_changed or deposit > 0 or abs(scale - st.applied_scale) >= 0.2 - 1e-9 or t % REBALANCE_EVERY == 0 or st.pending:
            reason = REBALANCE

        withdrawn = 0.0
        if reason:
            withdrawn = self._act(st, t, limits, prices, signals, scale, withdrawal, reason, counters, lat)
        elif withdrawal > 0:  # pragma: no cover  (withdrawal always sets reason)
            pass

        # ---- post-trade attestation ---------------------------------
        post = evaluate(limits, self.by_sym, pf.qty, pf.cash, prices)
        if post:
            st.breaches += 1
            counters["breaches"] += 1
            breach_log.append((t, cid, [(v.rule, v.subject, v.value, v.limit) for v in post]))
            self.audit.append(t, cid, "compliance", "BREACH", {"rules": sorted({v.rule for v in post})})
        else:
            self.audit.append(t, cid, "compliance", "attest", {"nav": round(pf.nav(prices), 2)})
        nav_end = pf.nav(prices)
        if t > 0:
            ret_end = (nav_end + withdrawn) / (st.prev_nav + deposit) - 1
            st.index *= 1 + ret_end
            st.rets.append(ret_end)
            st.peak = max(st.peak, st.index)
        st.prev_nav = nav_end
        if snaps is not None:
            snaps.append((cid, t, pf.cash, dict(pf.qty), p.risk_tolerance, frozenset(p.excluded_sectors),
                          p.esg_exclude, frozenset(p.restricted)))

    # ------------------------------------------------------------------
    def _act(self, st, t, limits, prices, signals, scale, withdrawal, reason, counters, lat) -> float:
        p, pf = st.profile, st.pf
        cid = p.client_id
        target = self.strategy.target_weights(limits, p.risk_tolerance, self.universe, signals, scale)
        orders = self.execution.build_orders(cid, limits, pf, prices, target, withdrawal, reason)
        pending = self.execution.clipped
        cashflow = -withdrawal
        self.audit.append(t, cid, "strategy", "proposal", {"reason": reason, "scale": scale, "n_orders": len(orders)})

        level = "L0"
        d = self._review(st, t, limits, prices, orders, cashflow, counters, lat)
        if not d.approved:
            level = "HOLD"
            d = self._review(st, t, limits, prices, [], cashflow, counters, lat)
            if not d.approved:
                level = "L1"
                target = self.strategy.defensive_weights(limits, self.universe)
                orders = self.execution.build_orders(cid, limits, pf, prices, target, withdrawal, CURE)
                d = self._review(st, t, limits, prices, orders, cashflow, counters, lat)
                if not d.approved:
                    level = "L2"
                    orders = self.execution.liquidate_all(cid, pf)
                    d = self._review(st, t, limits, prices, orders, cashflow, counters, lat)
                    if not d.approved:   # provably unreachable; fail loudly rather than trade
                        raise RuntimeError(f"fallback L2 rejected for {cid} day {t}: {d.reasons} {d.violations}")
        counters["level:" + level] += 1
        if level != "L0":
            self.audit.append(t, cid, "compliance", "fallback", {"level": level})
        cost, actual = self.execution.execute(pf, prices, d.batch)
        st.cost += cost
        counters["orders"] += len(d.batch.orders)
        counters["notional"] += int(sum(abs(o.qty) * prices[o.symbol] for o in d.batch.orders))
        self.audit.append(t, cid, "execution", "fill", {
            "level": level, "cashflow": cashflow, "actual": round(actual, 6),
            "orders": [[o.symbol, o.qty, o.reason] for o in d.batch.orders]})
        if level == "L0":
            st.applied_scale = scale
            st.pending = pending
        else:
            st.pending = True
        return -actual if actual < 0 else 0.0
