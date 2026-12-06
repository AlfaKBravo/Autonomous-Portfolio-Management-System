# Development Decision Log (Problem 5 – Autonomous Portfolio Management System)

Chronological record of design decisions, alternatives considered, and why. Format: **Decision → Alternatives → Rationale → Consequence**.

## D1. Problem choice: Problem 5
- **Alternatives:** 1 (bond pricing), 2 (illiquid valuation), 3 (market making), 4 (voice-agent safety).
- **Rationale:** Problem 5 is judged on *correctness & invariants* (35%) and has a crisp, testable success criterion ("zero breaches"). It lets me demonstrate system design, safety engineering and testing rigour in a short time. Problem 3 needs a live opposing-agent harness I can't validate offline.

## D2. Language / stack: pure-stdlib Python
- **Alternatives:** Python + numpy/pandas/cvxpy, Rust, Go.
- **Rationale:** The rubric fails builds with unpinned deps and requires a <3-minute one-command run. Zero runtime dependencies = trivially reproducible (only pytest is pinned, for tests). Workload is tiny (24 instruments × 50 clients × 504 days), so numpy gives no benefit.
- **Consequence:** weight optimisation is a hand-written water-filling routine rather than a QP solver (see D6).

## D3. "Multi-agent" = deterministic agents with typed hand-offs, not LLM agents
- **Alternatives:** LLM-driven agents (tool-calling) for strategy/compliance.
- **Rationale:** The requirement is *zero* breaches. An LLM cannot be proven to respect limits; a deterministic gate can, and can be tested exhaustively and replayed. Agents: Risk, Strategy, Execution, Compliance, plus Audit/KYC event feed. LLMs could be added *upstream* (e.g. parsing KYC documents, writing client narratives) but never in the enforcement path.
- **Consequence:** reproducible runs (same seed → same audit head), auditable decisions.

## D4. Compliance as an unbypassable gate (capability token)
- **Alternatives:** (a) compliance as advisory check; (b) post-trade monitoring only; (c) gate + token.
- **Decision:** (c). `ComplianceAgent.review` returns an `ApprovedBatch` carrying an HMAC-SHA256 over (client, day, cashflow, orders). `ExecutionAgent.execute` verifies it and refuses anything else.
- **Rationale:** structural guarantee: there is no code path from "proposal" to "fill" that skips the gate, tampering invalidates the token, and tests prove forged/tampered/foreign tokens fail. Symmetric key is fine for a simulation; production would use KMS-held asymmetric signatures.

## D5. Gate checks the *post-trade portfolio*, and uses the same fill maths as execution
- **Rationale:** per-order checks miss portfolio-level rules (sector caps, floors). `ledger.apply_batch` is a single function used by both the gate (simulate) and executor (commit), so "what was approved" equals "what was executed" (no divergence bugs). Costs are included, so a trade cannot pass pre-trade and then breach after fees.

## D6. Target construction: class budgets + sqrt-inverse-vol × momentum tilt + water-filling
- **Alternatives:** mean-variance QP, risk parity solver, equal weight.
- **Rationale:** MVO is estimation-error-prone and needs a solver dependency; the objective here is constraint satisfaction, not alpha. Sqrt-inverse-vol is a robust compromise (full inverse-vol over-allocated to the ultra-low-vol short govt fund). A small momentum tilt (±25%) shows the agent is signal-driven without being over-fit. Water-filling gives exact cap satisfaction by construction and redistributes excess.
- **Consequence:** property tests show targets satisfy *hard* limits for 1,800 random mandates before the gate even sees them.

## D7. Soft vs hard vs amber limits
- **Decision:** targets at 0.85× hard limits (soft); drift trigger at 0.95× (amber); gate enforces 1.0× (hard).
- **Rationale:** passive drift (prices move between rebalances) is the main threat to "zero breaches". A buffer + early trigger, plus same-day cure, means a hard limit is never reached at end of day. The cost is slightly lower risk-budget utilisation.
- **Metric honesty:** I count a *breach* as an end-of-day post-trade violation, and separately report pre-trade excursions (all caused by KYC/profile changes in the headline run; market-drift excursions were caught by the amber trigger first).

## D8. Fallback chain (hold → defensive → liquidate-to-cash)
- **Rationale:** the system must never fail open. Cash is compliant under every mandate, which required the defensive floor to be defined as **cash + bonds** (not bonds alone). L2 is therefore provably approvable; if it were ever rejected the engine raises instead of trading.
- **Alternative rejected:** trimming individual orders until approval (non-deterministic repair, harder to prove).

## D9. Cure orders are exempt from liquidity/turnover caps
- **Rationale:** risk-reducing mandatory sells must not be blocked by a discretionary-trading control (otherwise a breach could be unfixable). Turnover cap applies only to `rebalance` orders. Documented limitation: assumes the instrument can absorb the cure at the simulated cost.

## D10. Risk agent: vol-targeting + drawdown circuit breaker
- **Rationale:** simple, explainable, tier-specific. Scale quantised to 0.1 and rebalance only on ≥0.2 change to avoid churn. Ablation (risk agent off) shows max drawdown 14.6% vs 11.4%.

## D11. Independent test oracle
- **Rationale:** testing the rule engine with itself is circular. `tests/oracle.py` transcribes the written policy table separately, with different code structure; every client-day of every simulation is re-verified against it, and it is cross-checked against `rules.evaluate` on random portfolios. The naive baseline is run through it to prove it detects breaches (non-vacuous).

## D12. Market simulator
- Factor model (market + sector + idiosyncratic), Markov regime switching, fat-tailed idiosyncratic shocks, scripted stress day. Seeded for reproducibility; out-of-sample generalisation is tested by running many seeds (no hard-coded paths, lookup tables or tuned-to-seed logic).
- **Calibration lesson:** first version had crisis drift of −0.6σ/day and equal-weight lost ~34%/yr, which is unrealistic; recalibrated (see AI audit in SUBMISSION).

## D13. Audit log: hash chain + replay test
- **Rationale:** compliance needs tamper-evidence. Each entry hashes the previous one; tampering/deleting/reordering is detected. A test replays only the logged fills and reproduces final cash/holdings, proving no unlogged trade path.

## D14. Bugs found during development (kept for the AI audit)
1. Market crisis drift too large → recalibrated.
2. Order builder ignored the turnover cap → 1,275/2,783 reviews rejected; builder now scales to 95% of the cap.
3. Gate raised `KeyError` for unknown symbols (found by test) → early return on structural rejection.
4. A test expected `NEG_CASH` but hit `TURNOVER` first (test assumption wrong, not product bug) → test order switched to a cure order.

## D15. Explicit non-goals / known limitations
- Synthetic prices; returns are not a performance claim.
- Fractional units, close-price execution, no cross-client order netting or market impact.
- Static linear mandates; no derivatives, margin, tax lots or settlement lag.
- Single-process; scale-out plan in SUBMISSION §7.

## D16. Packaging
- `Dockerfile` pins `python:3.12.8-slim` and `pytest==8.3.4` (+ transitive deps). `make run` / `python -m apms` runs end-to-end in ~3 s. `.gitignore` excludes `out/` so the 8 MB audit log isn't committed.
