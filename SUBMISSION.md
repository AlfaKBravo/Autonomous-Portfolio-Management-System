# Problem 5 – Autonomous Portfolio Management System

**Candidate Name:** Akshaj Kumar Bhardwaj
**Institution & Roll Identifier:** VIT-AP University | 23BCE8277
**GitHub Repository Link:** https://github.com/AlfaKBravo/Autonomous-Portfolio-Management-System
**Target Commit Hash:** cdc7fdc

## 1. Problem Definition
Manage 50 client accounts for a simulated two years (504 trading days) with cooperating agents, with **zero compliance breaches and zero unsuitable trades**, while client circumstances change (KYC downgrades, new restrictions, withdrawals, deposits) and markets crash. The problem is *guaranteeing* no trade or drift can violate a mandate.

## 2. Solution Approach with Use Case
1. A KYC risk score (1–5) maps to a hard mandate: max instrument risk, class caps, single-name/sector caps, cash/defensive floors, exclusions, ESG, restricted list.
2. Daily: mark to market, apply events, check pre-trade state against hard and amber (95%) limits.
3. Risk agent sets a risk scale; Strategy agent builds target weights; Execution agent builds orders.
4. **Compliance agent reviews the batch and the full post-trade portfolio.** Only it can mint an HMAC-signed approval; Execution refuses unsigned batches.
5. If rejected: hold → defensive (bonds/cash) → liquidate-to-cash (provably compliant).
6. End-of-day attestation and hash-chained audit entry per client-day.

*Use case (illustrative):* a client downgraded from risk 5 to 3 while holding crypto. That day the cure sells the now-unsuitable asset, the gate approves, and the day closes attested compliant.

**Trade-offs:** deterministic agents, not LLMs, in the trade path (auditable, reproducible, provable); targets built at 0.85× hard limits for drift headroom (less risk budget used); fallback to cash trades return for guaranteed compliance.

## 3. User Interface
CLI report plus `out/audit.jsonl` and `out/results.json`. No GUI needed.

## 4. System Architecture & Technical Approach
- **Formulation:** constrained allocation: w ≥ 0, Σw + cash = 1, linear caps (single, sector, class, floors) and eligibility sets. Class budget × risk scale; within class weight ∝ σ^-½·e^(0.25·z_momentum); **water-filling** redistributes cap excess; remainder to bonds/cash.
- **Risk scale** = clamp(σ_target/σ_20d, 0.3, 1); drawdown beyond tier limit forces 0.3 with hysteresis.
- **Gate:** per-order checks (suitability, short-sell, liquidity ≤2% ADV, rebalance turnover ≤35% NAV, NaN/bad prices) plus simulation of the whole batch through the *same* `ledger.apply_batch` used for execution, then `rules.evaluate`.
- Pure-stdlib Python (nothing to unpin); ~45 µs per review; SHA-256 audit chain.

## 5. Invariants, Concurrency & Edge Conditions
**Invariants:** (I1) no end-of-day state breaches a hard limit; (I2) no fill without a valid token; (I3) cash ≥ 0, no shorts/leverage; (I4) buys only of suitable, unrestricted instruments; (I5) audit chain intact and replay reproduces holdings exactly; (I6) same seed → same audit head.
**Tested (51 tests):** limit boundary ±ε; KYC downgrade with unsuitable holdings; new restrictions on held names; over-cash withdrawals; forged/tampered/foreign tokens; NaN/zero prices; unknown symbols; wrong-client, illiquid and over-turnover orders; event storms (10–16 events/client) with crash days. An **independent oracle** (`tests/oracle.py`, sharing no code with `rules.py`) rechecks every client-day. Clients share no mutable state, so processing is deterministic and race-free.

## 6. Empirical Benchmarks
Environment: Python 3.12/3.14, one core, seed 42, 50 clients × 504 days, synthetic factor market (regime switching, fat tails, one crash day), 3% risk-free, costs 2–25 bps. **Synthetic data; not a performance claim.**

| Metric | Result |
|---|---|
| End-of-day breaches | **0** (also 0 across 20 seeds) |
| Pre-trade excursions cured same day | 48 (KYC/profile changes) |
| Reviews / rejected / fallbacks | 2,081 / 8 / 4 |
| Review latency p50 / p99 | 45 / 157 µs |
| Runtime: 50 clients / 500 clients | 2.6 s / 21.7 s |
| Cost | 4.6 bps of notional |
| Return / vol / max DD vs naive equal-weight | −0.4% / 7.2% / 11.4% vs −8.4% / 18.7% / 32.2% |
| Risk agent on vs off (max DD) | 11.4% vs 14.6% |
| Naive baseline breach client-days | 25,200 / 25,200 |

## 7. Trade-Off Analysis & Scalability Limits
- Safety over upside; static linear mandates (no derivatives).
- Fractional units, close-price fills, no cross-client netting or market impact.
- At 10× scale: linear (22 s); bottleneck is the single-process loop and JSONL audit I/O. Remedy: shard clients across workers, batch audit writes via a log broker, merge shard chain heads into a Merkle root.
- In-process symmetric HMAC key; production needs KMS-held asymmetric signing.

## 8. AI Assistance Audit Log
**Tool:** Claude (Claude Code, Sonnet 5.5); all output executed and reviewed.
**Flaws found and fixed:**
1. *Market simulator:* AI's crisis drift made equal-weight lose ~34%/yr. Diagnosed by printing per-asset returns and crisis-day counts; recalibrated.
2. *Builder/gate mismatch:* order builder ignored the turnover cap, so 1,275 of 2,783 reviews were rejected. Fixed by scaling orders in the builder.
3. *Gate crash:* a test showed an unknown symbol raised `KeyError` inside the gate. Fixed by returning early on structural rejections.
