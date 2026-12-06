"""Metrics, naive baseline and console/JSON report."""
from __future__ import annotations

import json
import math
import statistics

from .engine import Engine, Results
from .market import RF_ANNUAL
from .models import Portfolio
from .rules import evaluate, limits_for


def series_stats(rets: list) -> dict:
    n = len(rets)
    if n < 2:
        return dict(ann_ret=0.0, vol=0.0, sharpe=0.0, max_dd=0.0)
    idx, peak, mdd = 1.0, 1.0, 0.0
    for r in rets:
        idx *= 1 + r
        peak = max(peak, idx)
        mdd = max(mdd, 1 - idx / peak)
    ann = idx ** (252 / n) - 1
    vol = statistics.stdev(rets) * math.sqrt(252)
    sharpe = (ann - RF_ANNUAL) / vol if vol > 1e-12 else 0.0
    return dict(ann_ret=ann, vol=vol, sharpe=sharpe, max_dd=mdd)


def summarise(res: Results) -> dict:
    per_tier: dict = {}
    for st in res.states.values():
        per_tier.setdefault(st.profile.risk_tolerance, []).append(series_stats(st.rets))
    tier = {rt: {k: statistics.mean(x[k] for x in rows) for k in rows[0]} | {"n": len(rows)} for rt, rows in sorted(per_tier.items())}
    allst = [series_stats(s.rets) for s in res.states.values()]
    agg = {k: statistics.mean(x[k] for x in allst) for k in allst[0]}
    lat = sorted(res.latencies_us)
    pct = lambda q: lat[min(len(lat) - 1, int(q * len(lat)))] if lat else 0.0
    c = res.counters
    cost = sum(s.cost for s in res.states.values())
    notional = c["notional"] or 1
    return dict(
        clients=res.n_clients, days=res.days,
        breaches=c["breaches"],
        excursions_market=sum(s.excursions_market for s in res.states.values()),
        excursions_profile=sum(s.excursions_profile for s in res.states.values()),
        reviews=c["reviews"], rejections=c["rejections"], orders=c["orders"],
        levels={k[6:]: v for k, v in sorted(c.items()) if k.startswith("level:")},
        rejection_reasons={k[4:]: v for k, v in sorted(c.items()) if k.startswith("rej:")},
        cost_usd=cost, cost_bps_of_notional=1e4 * cost / notional,
        review_latency_us=dict(p50=pct(0.50), p95=pct(0.95), p99=pct(0.99), max=lat[-1] if lat else 0.0),
        runtime_s=res.runtime_s, audit_entries=res.audit_entries, audit_head=res.audit_head,
        per_tier=tier, aggregate=agg,
    )


def naive_baseline(res_engine: Engine) -> dict:
    """Risk- and mandate-blind baseline: equal-weight everything, monthly rebalance, no gate."""
    e = res_engine
    uni = e.universe
    w = 1.0 / len(uni)
    breach_days = 0
    rets_all = []
    for p in e.profiles:
        lim = limits_for(p)
        pf = Portfolio(p.capital)
        nav_prev = p.capital
        rets = []
        for t in range(e.days):
            px = e.market.prices[t]
            if t > 0:
                pf.cash *= 1 + e.market.rf_daily
            nav = pf.nav(px)
            if t % 21 == 0:
                pf.qty = {i.symbol: nav * w / px[i.symbol] for i in uni}
                pf.cash = 0.0
            if t > 0:
                rets.append(pf.nav(px) / nav_prev - 1)
            nav_prev = pf.nav(px)
            if evaluate(lim, e.by_sym, pf.qty, pf.cash, px):
                breach_days += 1
        rets_all.append(series_stats(rets))
    agg = {k: statistics.mean(x[k] for x in rets_all) for k in rets_all[0]}
    return dict(breach_client_days=breach_days, total_client_days=e.days * len(e.profiles), aggregate=agg)


def print_report(summary: dict, baseline: dict, ablation: dict | None):
    s = summary
    print("=" * 78)
    print(f"APMS simulation: {s['clients']} clients x {s['days']} trading days (~{s['days']/252:.1f} years)")
    print("=" * 78)
    print(f"COMPLIANCE BREACHES (end-of-day, post-trade): {s['breaches']}")
    print(f"Pre-trade excursions cured same day  : market-drift={s['excursions_market']}  profile/KYC-change={s['excursions_profile']}")
    print(f"Compliance reviews: {s['reviews']}  rejected: {s['rejections']}  orders executed: {s['orders']}")
    print(f"Decision levels (L0=strategy batch, HOLD, L1=defensive, L2=liquidate): {s['levels']}")
    if s["rejection_reasons"]:
        print(f"Gate rejection reasons: {s['rejection_reasons']}")
    lt = s["review_latency_us"]
    print(f"Compliance review latency (us): p50={lt['p50']:.0f} p95={lt['p95']:.0f} p99={lt['p99']:.0f} max={lt['max']:.0f}"
          f"  | throughput ~{1e6/max(lt['p50'],1):.0f} reviews/s/core")
    print(f"Transaction cost: ${s['cost_usd']:,.0f} ({s['cost_bps_of_notional']:.1f} bps of traded notional)")
    print(f"Audit log: {s['audit_entries']} entries, head={s['audit_head'][:16]}...  runtime={s['runtime_s']:.1f}s")
    print("-" * 78)
    print(f"{'Risk tier':<10}{'clients':>8}{'ann.ret':>10}{'ann.vol':>10}{'Sharpe':>9}{'maxDD':>9}")
    for rt, m in s["per_tier"].items():
        print(f"{rt:<10}{m['n']:>8}{m['ann_ret']*100:>9.2f}%{m['vol']*100:>9.2f}%{m['sharpe']:>9.2f}{m['max_dd']*100:>8.2f}%")
    a = s["aggregate"]
    print(f"{'ALL':<10}{s['clients']:>8}{a['ann_ret']*100:>9.2f}%{a['vol']*100:>9.2f}%{a['sharpe']:>9.2f}{a['max_dd']*100:>8.2f}%")
    print("-" * 78)
    b = baseline
    ba = b["aggregate"]
    print(f"BASELINE (equal-weight, mandate-blind, no gate): breach client-days = {b['breach_client_days']}/{b['total_client_days']}"
          f"  | ret {ba['ann_ret']*100:.2f}% vol {ba['vol']*100:.2f}% Sharpe {ba['sharpe']:.2f} maxDD {ba['max_dd']*100:.2f}%")
    if ablation:
        aa = ablation["aggregate"]
        print(f"ABLATION (risk agent OFF): breaches={ablation['breaches']} | ret {aa['ann_ret']*100:.2f}% vol {aa['vol']*100:.2f}% "
              f"Sharpe {aa['sharpe']:.2f} maxDD {aa['max_dd']*100:.2f}%")
    print("=" * 78)
    print("RESULT:", "PASS - zero compliance breaches" if s["breaches"] == 0 else "FAIL - breaches detected")


def write_json(path: str, summary: dict, baseline: dict, ablation: dict | None):
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "baseline": baseline, "ablation": ablation}, f, indent=2, default=str)
