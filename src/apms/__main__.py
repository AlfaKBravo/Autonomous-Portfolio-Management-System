"""CLI: python -m apms  [--clients 50 --days 504 --seed 42 --no-ablation --out out]"""
from __future__ import annotations

import argparse
import os
import sys

from .engine import Engine
from .report import naive_baseline, print_report, summarise, write_json


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="apms", description="Autonomous Portfolio Management System simulation")
    ap.add_argument("--clients", type=int, default=50)
    ap.add_argument("--days", type=int, default=504, help="trading days (504 = 2 years)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="out", help="output directory (audit log + results.json)")
    ap.add_argument("--no-ablation", action="store_true", help="skip the risk-agent-off comparison run")
    a = ap.parse_args(argv)

    os.makedirs(a.out, exist_ok=True)
    eng = Engine(a.clients, a.days, a.seed, audit_path=os.path.join(a.out, "audit.jsonl"))
    res = eng.run()
    summary = summarise(res)
    baseline = naive_baseline(eng)
    ablation = None
    if not a.no_ablation:
        ab = Engine(a.clients, a.days, a.seed, risk_agent=False)
        ablation = summarise(ab.run())
    print_report(summary, baseline, ablation)
    write_json(os.path.join(a.out, "results.json"), summary, baseline, ablation)
    return 0 if summary["breaches"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
