"""Deterministic simulated market: factor model + regime switching + stress days.

prices[t][symbol] for t in range(days). Same (seed, days) -> identical paths.
"""
from __future__ import annotations

import math
import random

from .models import AssetClass as A

TRADING_DAYS = 252
RF_ANNUAL = 0.03


class Market:
    def __init__(self, universe, days: int = 504, seed: int = 42, stress_days=None):
        self.universe = universe
        self.days = days
        self.rf_daily = RF_ANNUAL / TRADING_DAYS
        if stress_days is None:
            stress_days = (int(days * 0.45),) if days > 60 else ()
        self.stress_days = set(stress_days)
        rng = random.Random(seed)
        sectors = sorted({i.sector for i in universe})
        price = {i.symbol: 100.0 for i in universe}
        self.prices = [dict(price)]
        self.crisis = [False]
        crisis = False
        sq = math.sqrt(TRADING_DAYS)
        for t in range(1, days):
            # Markov regime switching: calm <-> crisis
            if crisis:
                crisis = rng.random() > 0.05
            else:
                crisis = rng.random() < 0.0015
            vm = 2.2 if crisis else 1.0
            zm = rng.gauss(0, 1)
            zs = {s: rng.gauss(0, 1) for s in sectors}
            for i in universe:
                shift = -0.08 if (crisis and i.rho_m != 0) else 0.0
                idio = math.sqrt(max(0.01, 1 - i.rho_m ** 2 - i.rho_s ** 2))
                e = rng.gauss(0, 1) * (3.0 if rng.random() < 0.03 else 1.0)   # fat tails
                z = i.rho_m * (zm + shift) + i.rho_s * zs[i.sector] + idio * e
                r = i.mu / TRADING_DAYS + i.sigma / sq * vm * z
                if t in self.stress_days:
                    r += self._shock(i)
                price[i.symbol] = max(price[i.symbol] * (1 + max(r, -0.6)), 1e-6)
            self.prices.append(dict(price))
            self.crisis.append(crisis)

    @staticmethod
    def _shock(i) -> float:
        if i.asset_class is A.CRYPTO:
            return -0.20
        if i.asset_class is A.EQUITY:
            return -0.06 if i.sigma < 0.25 else -0.09
        if i.asset_class is A.BOND:
            return -0.04 if i.symbol == "HY_CORP" else 0.01
        return 0.02 if i.symbol == "GOLD" else -0.06

    def momentum_z(self, t: int, lookback: int = 60) -> dict:
        """Cross-sectional (within asset class) z-score of trailing return, clipped to +-2."""
        t0 = max(0, t - lookback)
        by_cls: dict = {}
        for i in self.universe:
            by_cls.setdefault(i.asset_class, []).append((i.symbol, self.prices[t][i.symbol] / self.prices[t0][i.symbol] - 1))
        z = {}
        for rows in by_cls.values():
            mu = sum(r for _, r in rows) / len(rows)
            sd = math.sqrt(sum((r - mu) ** 2 for _, r in rows) / len(rows))
            for s, r in rows:
                z[s] = 0.0 if sd < 1e-12 else max(-2.0, min(2.0, (r - mu) / sd))
        return z
