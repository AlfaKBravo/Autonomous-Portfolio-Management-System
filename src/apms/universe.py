"""Synthetic but realistic instrument universe (fictional tickers)."""
from __future__ import annotations

from .models import AssetClass as A
from .models import Instrument


def _i(sym, cls, sector, risk, single, scap, esg, adv, bps, mu, sig, rm, rs):
    return Instrument(sym, cls, sector, risk, single, scap, esg, adv, bps, mu, sig, rm, rs)


def build_universe() -> list[Instrument]:
    u = [
        # single-name equities: sector-capped & single-name-capped
        _i("TECH1", A.EQUITY, "Tech", 4, True, True, False, 8e7, 5, 0.11, 0.32, 0.70, 0.45),
        _i("TECH2", A.EQUITY, "Tech", 4, True, True, False, 4e7, 6, 0.12, 0.38, 0.65, 0.50),
        _i("TECH3", A.EQUITY, "Tech", 4, True, True, False, 2e7, 7, 0.10, 0.30, 0.65, 0.50),
        _i("FIN1", A.EQUITY, "Financials", 4, True, True, False, 5e7, 5, 0.09, 0.26, 0.75, 0.40),
        _i("FIN2", A.EQUITY, "Financials", 4, True, True, False, 3e7, 6, 0.08, 0.28, 0.75, 0.40),
        _i("HLTH1", A.EQUITY, "Health", 3, True, True, False, 4e7, 5, 0.08, 0.20, 0.55, 0.45),
        _i("HLTH2", A.EQUITY, "Health", 3, True, True, False, 2e7, 6, 0.08, 0.22, 0.55, 0.45),
        _i("CONS1", A.EQUITY, "Consumer", 3, True, True, False, 4e7, 5, 0.07, 0.19, 0.65, 0.40),
        _i("CONS2", A.EQUITY, "Consumer", 3, True, True, False, 2e7, 6, 0.07, 0.21, 0.65, 0.40),
        _i("UTIL1", A.EQUITY, "Utilities", 3, True, True, False, 2e7, 6, 0.06, 0.15, 0.40, 0.50),
        _i("ENRG1", A.EQUITY, "Energy", 4, True, True, True, 6e7, 6, 0.07, 0.30, 0.55, 0.55),
        _i("ENRG2", A.EQUITY, "Energy", 4, True, True, True, 3e7, 7, 0.07, 0.33, 0.55, 0.55),
        # diversified equity funds (not single-name, not sector-capped)
        _i("EQ_BRD", A.EQUITY, "Broad", 3, False, False, False, 5e8, 3, 0.08, 0.16, 0.95, 0.0),
        _i("EQ_LOWVOL", A.EQUITY, "Broad", 2, False, False, False, 2e8, 4, 0.065, 0.11, 0.80, 0.0),
        _i("EQ_EM", A.EQUITY, "Broad", 4, False, False, False, 1e8, 6, 0.09, 0.22, 0.80, 0.0),
        # fixed income
        _i("GOVT_S", A.BOND, "Govt", 1, False, False, False, 5e8, 2, 0.035, 0.015, -0.10, 0.0),
        _i("GOVT_L", A.BOND, "Govt", 2, False, False, False, 4e8, 3, 0.040, 0.09, -0.30, 0.0),
        _i("IG_CORP", A.BOND, "Credit", 2, False, False, False, 2e8, 5, 0.050, 0.06, 0.15, 0.0),
        _i("HY_CORP", A.BOND, "Credit", 4, False, False, False, 1e8, 8, 0.070, 0.10, 0.60, 0.0),
        # alternatives
        _i("GOLD", A.ALT, "Commodity", 3, False, False, False, 3e8, 4, 0.04, 0.15, -0.05, 0.0),
        _i("REIT", A.ALT, "RealEstate", 3, False, False, False, 1e8, 6, 0.07, 0.20, 0.70, 0.0),
        _i("COMMOD", A.ALT, "Commodity", 4, False, False, False, 8e7, 6, 0.03, 0.22, 0.30, 0.0),
        # crypto (highest risk bucket)
        _i("BTC", A.CRYPTO, "Crypto", 5, True, False, False, 1e9, 25, 0.35, 0.70, 0.35, 0.50),
        _i("ETH", A.CRYPTO, "Crypto", 5, True, False, False, 5e8, 25, 0.40, 0.85, 0.35, 0.50),
    ]
    assert len({x.symbol for x in u}) == len(u)
    return u
