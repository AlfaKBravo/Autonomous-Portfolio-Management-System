"""Seeded generation of client profiles and lifecycle events (KYC changes, flows, restrictions)."""
from __future__ import annotations

import random

from .models import AssetClass as A
from .models import ClientProfile, Event

STOCK_SECTORS = ["Tech", "Financials", "Health", "Consumer", "Utilities", "Energy"]


def generate_clients(n: int, seed: int, universe) -> list:
    rng = random.Random(seed * 7919 + 1)
    stocks = [i.symbol for i in universe if i.asset_class is A.EQUITY and i.single_name]
    out = []
    for k in range(n):
        rt = rng.choices([1, 2, 3, 4, 5], weights=[1, 2, 3, 2, 2])[0]
        p = ClientProfile(
            client_id=f"C{k:03d}",
            risk_tolerance=rt,
            capital=round(rng.uniform(250_000, 5_000_000), 2),
        )
        if rng.random() < 0.20:
            p.excluded_sectors.add(rng.choice(STOCK_SECTORS))
        if rng.random() < 0.15:
            p.esg_exclude = True
        if rng.random() < 0.15:
            p.restricted.add(rng.choice(stocks))
        out.append(p)
    return out


def generate_events(clients, days: int, seed: int, universe, per_client: tuple = (2, 5)) -> dict:
    """Return {(day, client_id): [Event, ...]}. Events never fire on day 0."""
    rng = random.Random(seed * 104729 + 3)
    syms = [i.symbol for i in universe if i.single_name]
    sched: dict = {}
    kinds = ["kyc_downgrade", "kyc_upgrade", "exclude_sector", "restrict_symbol",
             "esg_exclude", "withdrawal", "withdrawal", "deposit"]
    for c in clients:
        for _ in range(rng.randint(*per_client)):
            day = rng.randint(3, max(4, days - 3))
            kind = rng.choice(kinds)
            if kind == "kyc_downgrade":
                val = rng.choice([1, 2])
            elif kind == "kyc_upgrade":
                val = 1
            elif kind == "exclude_sector":
                val = rng.choice(STOCK_SECTORS)
            elif kind == "restrict_symbol":
                val = rng.choice(syms)
            elif kind == "esg_exclude":
                val = True
            elif kind == "withdrawal":
                val = rng.uniform(0.02, 0.08)     # fraction of NAV
            else:
                val = rng.uniform(0.03, 0.10)
            sched.setdefault((day, c.client_id), []).append(Event(day, c.client_id, kind, val))
    return sched


def apply_profile_event(p: ClientProfile, ev: Event) -> bool:
    """Mutate the profile for a KYC/restriction event. Returns True if limits changed."""
    if ev.kind == "kyc_downgrade":
        new = max(1, p.risk_tolerance - ev.value)
    elif ev.kind == "kyc_upgrade":
        new = min(5, p.risk_tolerance + ev.value)
    elif ev.kind == "exclude_sector":
        p.excluded_sectors.add(ev.value)
        return True
    elif ev.kind == "restrict_symbol":
        p.restricted.add(ev.value)
        return True
    elif ev.kind == "esg_exclude":
        p.esg_exclude = True
        return True
    else:
        return False
    changed = new != p.risk_tolerance
    p.risk_tolerance = new
    return changed
