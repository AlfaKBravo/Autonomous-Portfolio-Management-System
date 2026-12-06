"""Plain data types shared by every agent. No logic beyond trivial accessors."""
from __future__ import annotations

import enum
from dataclasses import dataclass, field


class AssetClass(str, enum.Enum):
    EQUITY = "equity"
    BOND = "bond"
    ALT = "alt"
    CRYPTO = "crypto"


# Order reasons. Only REBALANCE is subject to the discretionary turnover cap;
# CURE orders (risk-reducing, mandatory) are exempt from turnover/liquidity caps.
ONBOARD = "onboard"
REBALANCE = "rebalance"
CURE = "cure"
WITHDRAWAL = "withdrawal"


@dataclass(frozen=True)
class Instrument:
    symbol: str
    asset_class: AssetClass
    sector: str
    risk_level: int          # 1 (safest) .. 5 (most speculative)
    single_name: bool        # subject to single-position cap
    sector_capped: bool      # subject to sector concentration cap
    esg_flag: bool           # excluded for ESG-restricted clients
    adv_usd: float           # average daily traded value (liquidity)
    cost_bps: float          # one-way transaction cost
    mu: float                # annual drift (market simulator)
    sigma: float             # annual vol (market simulator)
    rho_m: float             # loading on market factor
    rho_s: float             # loading on sector factor


@dataclass(frozen=True)
class Order:
    client_id: str
    symbol: str
    qty: float               # signed: + buy, - sell (units, fractional allowed)
    reason: str


@dataclass
class Portfolio:
    cash: float
    qty: dict = field(default_factory=dict)

    def value(self, prices) -> float:
        return sum(q * prices[s] for s, q in self.qty.items())

    def nav(self, prices) -> float:
        return self.cash + self.value(prices)


@dataclass
class ClientProfile:
    client_id: str
    risk_tolerance: int                      # 1..5 (KYC suitability score)
    capital: float
    excluded_sectors: set = field(default_factory=set)
    esg_exclude: bool = False
    restricted: set = field(default_factory=set)


@dataclass(frozen=True)
class Event:
    day: int
    client_id: str
    kind: str        # kyc_downgrade|kyc_upgrade|exclude_sector|restrict_symbol|esg_exclude|withdrawal|deposit
    value: object = None
