"""Risk agent: volatility targeting + drawdown circuit breaker -> risk scale in [0.3, 1]."""
from __future__ import annotations

import math

TARGET_VOL = {1: 0.03, 2: 0.06, 3: 0.09, 4: 0.12, 5: 0.16}
MAX_DD = {1: 0.05, 2: 0.08, 3: 0.12, 4: 0.16, 5: 0.22}
MIN_SCALE = 0.3
WINDOW = 20


class RiskAgent:
    def __init__(self, enabled: bool = True):
        self.enabled = enabled

    def scale(self, risk_tolerance: int, rets: list, index: float, peak: float, current: float) -> float:
        """rets: recent daily time-weighted returns (incl. today's provisional)."""
        if not self.enabled or len(rets) < 10:
            return 1.0
        win = rets[-WINDOW:]
        mean = sum(win) / len(win)
        vol = math.sqrt(sum((r - mean) ** 2 for r in win) / (len(win) - 1)) * math.sqrt(252)
        dd = 1 - index / peak
        limit = MAX_DD[risk_tolerance]
        if dd > limit or (current <= MIN_SCALE + 1e-9 and dd > limit / 2):
            return MIN_SCALE                       # circuit breaker with hysteresis
        s = TARGET_VOL[risk_tolerance] / max(vol, 1e-9)
        s = max(MIN_SCALE, min(1.0, s))
        return round(s * 10) / 10                  # quantise to avoid churn
