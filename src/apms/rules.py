"""Compliance policy: limit derivation, eligibility and state evaluation.

`evaluate` is a pure function of (limits, holdings, cash, prices). It is the
single definition of "a breach". tests/oracle.py re-implements it independently.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from .models import AssetClass as A
from .models import ClientProfile, Instrument

EPS = 1e-9          # weight tolerance
CASH_TOL = 1e-6     # dollar tolerance for negative cash (float noise)

# Hard mandate limits by KYC risk tolerance (1 conservative .. 5 aggressive).
POLICY = {
    1: dict(max_risk=2, equity=0.20, alt=0.05, crypto=0.00, min_def=0.60, min_cash=0.05, single=0.05, sector=0.10),
    2: dict(max_risk=3, equity=0.40, alt=0.10, crypto=0.00, min_def=0.35, min_cash=0.03, single=0.07, sector=0.15),
    3: dict(max_risk=4, equity=0.60, alt=0.15, crypto=0.00, min_def=0.20, min_cash=0.02, single=0.08, sector=0.20),
    4: dict(max_risk=4, equity=0.75, alt=0.20, crypto=0.00, min_def=0.10, min_cash=0.02, single=0.09, sector=0.25),
    5: dict(max_risk=5, equity=0.90, alt=0.25, crypto=0.10, min_def=0.00, min_cash=0.01, single=0.10, sector=0.30),
}
MAX_REBALANCE_TURNOVER = 0.35     # of NAV per day, discretionary orders only
MAX_PARTICIPATION = 0.02          # order notional / instrument ADV


@dataclass(frozen=True)
class Limits:
    max_risk: int
    max_class: dict          # AssetClass -> max weight (EQUITY, ALT, CRYPTO)
    min_defensive: float     # min (cash + bonds) weight
    min_cash: float
    max_single: float
    max_sector: float
    excluded_sectors: frozenset
    esg_exclude: bool
    restricted: frozenset
    max_rebalance_turnover: float = MAX_REBALANCE_TURNOVER
    max_participation: float = MAX_PARTICIPATION

    def scaled(self, f: float) -> "Limits":
        """Tighten every limit by factor f<1 (maxima*f, minima*(2-f)).
        Used for soft targets (f=0.85) and the amber drift trigger (f=0.95)."""
        return replace(
            self,
            max_class={c: v * f for c, v in self.max_class.items()},
            min_defensive=min(1.0, self.min_defensive * (2 - f)),
            min_cash=min(1.0, self.min_cash * (2 - f)),
            max_single=self.max_single * f,
            max_sector=self.max_sector * f,
        )


def limits_for(p: ClientProfile) -> Limits:
    c = POLICY[p.risk_tolerance]
    return Limits(
        max_risk=c["max_risk"],
        max_class={A.EQUITY: c["equity"], A.ALT: c["alt"], A.CRYPTO: c["crypto"]},
        min_defensive=c["min_def"],
        min_cash=c["min_cash"],
        max_single=c["single"],
        max_sector=c["sector"],
        excluded_sectors=frozenset(p.excluded_sectors),
        esg_exclude=p.esg_exclude,
        restricted=frozenset(p.restricted),
    )


def eligible(l: Limits, inst: Instrument) -> bool:
    """May this client hold/buy this instrument at all (suitability + restrictions)?"""
    if inst.risk_level > l.max_risk:
        return False
    if inst.symbol in l.restricted or inst.sector in l.excluded_sectors:
        return False
    if l.esg_exclude and inst.esg_flag:
        return False
    cap = l.max_class.get(inst.asset_class)
    if cap is not None and cap <= 0:
        return False
    return True


@dataclass(frozen=True)
class Violation:
    rule: str
    subject: str
    value: float
    limit: float


def evaluate(l: Limits, universe_by_sym: dict, qty: dict, cash: float, prices: dict) -> list[Violation]:
    out: list[Violation] = []
    if cash < -CASH_TOL:
        out.append(Violation("NEG_CASH", "cash", cash, 0.0))
    values = {}
    for s, q in qty.items():
        if q < -EPS:
            out.append(Violation("SHORT", s, q, 0.0))
        if q > EPS:
            values[s] = q * prices[s]
    nav = cash + sum(values.values())
    if nav <= 0:
        out.append(Violation("NAV_NONPOSITIVE", "nav", nav, 0.0))
        return out

    cls_w = {A.EQUITY: 0.0, A.ALT: 0.0, A.CRYPTO: 0.0, A.BOND: 0.0}
    sector_w: dict = {}
    for s, v in values.items():
        inst = universe_by_sym[s]
        w = v / nav
        if inst.risk_level > l.max_risk:
            out.append(Violation("UNSUITABLE", s, inst.risk_level, l.max_risk))
        if s in l.restricted or inst.sector in l.excluded_sectors or (l.esg_exclude and inst.esg_flag):
            out.append(Violation("EXCLUDED", s, w, 0.0))
        if inst.single_name and w > l.max_single + EPS:
            out.append(Violation("SINGLE", s, w, l.max_single))
        if inst.sector_capped:
            sector_w[inst.sector] = sector_w.get(inst.sector, 0.0) + w
        cls_w[inst.asset_class] += w
    for sec, w in sector_w.items():
        if w > l.max_sector + EPS:
            out.append(Violation("SECTOR", sec, w, l.max_sector))
    for c in (A.EQUITY, A.ALT, A.CRYPTO):
        if cls_w[c] > l.max_class[c] + EPS:
            out.append(Violation("CLASS_MAX", c.value, cls_w[c], l.max_class[c]))
    cash_w = cash / nav
    if cash_w + cls_w[A.BOND] < l.min_defensive - EPS:
        out.append(Violation("MIN_DEFENSIVE", "cash+bond", cash_w + cls_w[A.BOND], l.min_defensive))
    if cash_w < l.min_cash - EPS:
        out.append(Violation("MIN_CASH", "cash", cash_w, l.min_cash))
    return out
