"""Strategy agent: constrained target-weight construction.

Pipeline: strategic class budgets (by risk tolerance) -> risk-agent scaling ->
within-class sqrt-inverse-vol x momentum-tilt weights -> water-filling that
enforces single-name and sector caps -> bonds/cash take the remainder.
Targets are built against *soft* limits (0.85 x hard) so market drift has room
before a hard limit is approached.
"""
from __future__ import annotations

import math

from .models import AssetClass as A
from .rules import Limits, eligible

SOFT = 0.85
TILT = 0.25

STRATEGIC = {   # risky-class budgets; remainder is bonds + cash
    1: {A.EQUITY: 0.10, A.ALT: 0.00, A.CRYPTO: 0.00, "cash": 0.08},
    2: {A.EQUITY: 0.30, A.ALT: 0.07, A.CRYPTO: 0.00, "cash": 0.08},
    3: {A.EQUITY: 0.50, A.ALT: 0.10, A.CRYPTO: 0.00, "cash": 0.10},
    4: {A.EQUITY: 0.65, A.ALT: 0.12, A.CRYPTO: 0.00, "cash": 0.06},
    5: {A.EQUITY: 0.75, A.ALT: 0.12, A.CRYPTO: 0.05, "cash": 0.03},
}


def waterfill(raw: dict, budget: float, caps: dict, groups: dict, group_caps: dict) -> dict:
    """Allocate `budget` proportionally to `raw`, honouring per-name and per-group caps.
    Excess from capped names is redistributed to the rest; anything that cannot be
    placed is left unallocated (the caller sends it to cash)."""
    w: dict = {}
    active = set(raw)
    for _ in range(200):
        remaining = budget - sum(w.values())
        if not active or remaining <= 1e-12:
            break
        tot = sum(raw[i] for i in active)
        prop = dict(w)
        for i in active:
            prop[i] = w.get(i, 0.0) + remaining * raw[i] / tot
        changed = False
        for i in list(active):
            if prop[i] > caps[i] + 1e-12:
                w[i] = caps[i]
                active.discard(i)
                changed = True
        if changed:
            continue
        for g, gcap in group_caps.items():
            members = [i for i in prop if groups.get(i) == g]
            if sum(prop[i] for i in members) > gcap + 1e-12:
                act = [i for i in members if i in active]
                frozen = sum(w.get(i, 0.0) for i in members if i not in active)
                room = max(0.0, gcap - frozen)
                tot_act = sum(prop[i] for i in act)
                for i in act:
                    w[i] = prop[i] * room / tot_act if tot_act > 0 else 0.0
                    active.discard(i)
                changed = True
        if changed:
            continue
        w = prop
        break
    return w


class StrategyAgent:
    def target_weights(self, limits: Limits, risk_tolerance: int, universe, signals: dict, risk_scale: float) -> dict:
        soft = limits.scaled(SOFT)
        strat = STRATEGIC[risk_tolerance]
        elig = [i for i in universe if eligible(limits, i)]
        by_cls: dict = {}
        for i in elig:
            by_cls.setdefault(i.asset_class, []).append(i)

        w: dict = {}
        for c in (A.EQUITY, A.ALT, A.CRYPTO):
            members = by_cls.get(c, [])
            if not members:
                continue
            budget = min(strat[c] * risk_scale, soft.max_class[c])
            raw = {i.symbol: (1.0 / math.sqrt(i.sigma)) * math.exp(TILT * signals.get(i.symbol, 0.0)) for i in members}
            caps = {i.symbol: (soft.max_single if i.single_name else 1.0) for i in members}
            groups = {i.symbol: i.sector for i in members if i.sector_capped}
            gcaps = {g: soft.max_sector for g in set(groups.values())}
            w.update(waterfill(raw, budget, caps, groups, gcaps))

        risky = sum(w.values())
        cash_w = max(strat["cash"], soft.min_cash)
        bonds = by_cls.get(A.BOND, [])
        bond_budget = max(0.0, 1.0 - risky - cash_w)
        if bonds and bond_budget > 0:
            raw = {i.symbol: 1.0 / math.sqrt(i.sigma) for i in bonds}
            tot = sum(raw.values())
            for s, r in raw.items():
                w[s] = bond_budget * r / tot
        return {s: x for s, x in w.items() if x > 1e-9}

    def defensive_weights(self, limits: Limits, universe) -> dict:
        """Fallback target: eligible bonds + cash only (no risky assets)."""
        bonds = [i for i in universe if i.asset_class is A.BOND and eligible(limits, i)]
        if not bonds:
            return {}
        cash_w = max(0.08, limits.scaled(SOFT).min_cash)
        raw = {i.symbol: 1.0 / math.sqrt(i.sigma) for i in bonds}
        tot = sum(raw.values())
        return {s: (1 - cash_w) * r / tot for s, r in raw.items()}
