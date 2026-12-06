# Autonomous Portfolio Management System (Yubi Challenge – Problem 5)

Multi-agent portfolio management for **50 client accounts over a simulated 2-year (504-day) horizon** with **zero compliance breaches and zero unsuitable trades**. See [SUBMISSION.md](SUBMISSION.md) for the write-up and [DECISIONS.md](DECISIONS.md) for the development decision log.

## Run (one command, ~3 seconds)

```bash
docker build -t apms . && docker run --rm apms
```

or without Docker (Python 3.10+, no dependencies):

```bash
make run          # == PYTHONPATH=src python -m apms
make test         # == pip install -r requirements.txt && pytest -q   (51 tests)
```

Windows without `make`:

```powershell
$env:PYTHONPATH="src"; python -m apms
python -m pip install -r requirements.txt; python -m pytest -q
```

Options: `python -m apms --clients 50 --days 504 --seed 42 --out out --no-ablation`.
Exit code is non-zero if any breach occurs. Outputs: console report, `out/audit.jsonl` (hash-chained), `out/results.json`.

## Architecture / execution flow

```
 KYC & client events ─┐
 Market data (prices, momentum) ─┤
                                 ▼
  per client, per day ──► pre-trade state check (hard + amber limits)
                                 │
   Risk agent (vol target + drawdown breaker) → risk scale
                                 │
   Strategy agent: class budgets × scale → sqrt-inv-vol·momentum → water-filling caps
                                 │
   Execution agent: targets → orders (no-trade band, liquidity & turnover clipping)
                                 │
   ┌──────────────── Compliance agent (the gate) ────────────────┐
   │ per-order rules + simulate whole batch (same ledger maths)   │
   │ + evaluate HARD limits on post-trade portfolio               │
   │ approved → HMAC-signed ApprovedBatch                         │
   └──────────────────────────────────────────────────────────────┘
        │ rejected → HOLD → defensive (bonds/cash) → liquidate-to-cash
        ▼
   Execution commits ONLY signed batches ──► post-trade attestation ──► hash-chained audit log
```

| Module | Role |
|---|---|
| `rules.py` | mandate policy, eligibility, `evaluate()` (single definition of a breach) |
| `compliance.py` | pre-trade gate, token signing/verification |
| `strategy.py` / `risk.py` | target weights (water-filling) / risk scale |
| `execution.py` / `ledger.py` | order building, committing signed batches / shared fill maths |
| `engine.py` | daily orchestration, fallback chain, attestation |
| `market.py`, `clients.py`, `universe.py` | seeded simulator, clients & KYC events, instruments |
| `audit.py`, `report.py` | hash chain, metrics/baseline/ablation |

## Tests (`tests/`)
- `oracle.py` – independent re-implementation of the mandate used to verify every client-day.
- `test_rules.py`, `test_compliance.py`, `test_strategy.py` – unit, boundary, adversarial and property tests.
- `test_simulation.py` – zero-breach invariants over multiple seeds, 50-client 2-year run, event storm + double crash, ledger-replay parity, determinism, risk-agent ablation.
- `test_audit.py` – tamper evidence.
