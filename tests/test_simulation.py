"""End-to-end invariants over full simulations, verified by the independent oracle."""
import pytest

import oracle
from apms import ledger
from apms.audit import verify_chain
from apms.engine import Engine
from apms.models import Order, Portfolio
from apms.report import naive_baseline


def run(seed, clients=12, days=252, events=(2, 5), **kw):
    e = Engine(clients, days, seed, record=True, keep_audit=True, events_per_client=events, **kw)
    return e, e.run()


@pytest.mark.parametrize("seed", [1, 2, 3, 7])
def test_zero_breaches_every_day_every_client_per_oracle(seed):
    e, res = run(seed)
    assert res.counters["breaches"] == 0
    bad = []
    for (cid, t, cash, qty, rt, excl, esg, restr) in res.snapshots:
        b = oracle.breaches(rt, excl, esg, restr, res.universe, cash, qty, res.market.prices[t])
        if b:
            bad.append((cid, t, b))
    assert bad == []
    assert len(res.snapshots) == 12 * 252          # every client-day was attested


def test_two_year_fifty_client_headline_run():
    e, res = run(42, clients=50, days=504)
    assert res.counters["breaches"] == 0
    assert all(oracle.breaches(rt, ex, es, rs, res.universe, c, q, res.market.prices[t]) == []
               for (_, t, c, q, rt, ex, es, rs) in res.snapshots)


def test_adversarial_event_storm_and_double_stress():
    """Many KYC downgrades/restrictions/withdrawals + two crash days: still zero breaches."""
    e = Engine(15, 252, 11, record=True, events_per_client=(10, 16))
    e.market = type(e.market)(e.universe, 252, 11, stress_days=(60, 61, 150))
    res = e.run()
    assert res.counters["breaches"] == 0
    assert all(oracle.breaches(rt, ex, es, rs, res.universe, c, q, res.market.prices[t]) == []
               for (_, t, c, q, rt, ex, es, rs) in res.snapshots)


def test_audit_chain_valid_and_tamper_evident():
    e, res = run(5, clients=5, days=120)
    assert verify_chain(e.audit.entries)
    e.audit.entries[10]["payload"] = {"nav": 1}
    assert not verify_chain(e.audit.entries)


def test_every_fill_is_gated_and_ledger_replay_matches_exactly():
    """Replaying only the audited fills reproduces final cash/holdings to the cent
    (no unlogged / unapproved trade path exists)."""
    e, res = run(9, clients=8, days=200)
    by = {i.symbol: i for i in res.universe}
    pf = {cid: Portfolio(st.profile.capital) for cid, st in res.states.items()}
    cap = {cid: st.profile.capital for cid, st in res.states.items()}
    for en in e.audit.entries:
        cid, t = en["client"], en["day"]
        if en["kind"] == "event" and en["payload"]["kind"] == "deposit":
            pass
    # replay: interest accrual + deposits + fills in chronological order
    events = e.events
    for t in range(200):
        for cid, p in pf.items():
            if t > 0:
                p.cash *= 1 + res.market.rf_daily
            nav = p.nav(res.market.prices[t])
            for ev in events.get((t, cid), []):
                if ev.kind == "deposit":
                    p.cash += ev.value * nav
        for en in (x for x in e.audit.entries if x["day"] == t and x["kind"] == "fill"):
            p = pf[en["client"]]
            orders = [Order(en["client"], s, q, r) for s, q, r in en["payload"]["orders"]]
            c, q, _, _ = ledger.apply_batch(by, p.cash, p.qty, res.market.prices[t], orders, en["payload"]["cashflow"])
            p.cash, p.qty = c, q
    for cid, st in res.states.items():
        assert abs(pf[cid].cash - st.pf.cash) < 1e-6, cid
        assert {s: round(v, 6) for s, v in pf[cid].qty.items()} == {s: round(v, 6) for s, v in st.pf.qty.items()}


def test_determinism_same_seed_same_audit_head_different_seed_differs():
    a = Engine(6, 100, 3, key=b"k" * 32).run()
    b = Engine(6, 100, 3, key=b"k" * 32).run()
    c = Engine(6, 100, 4, key=b"k" * 32).run()
    assert a.audit_head == b.audit_head
    assert a.audit_head != c.audit_head


def test_oracle_is_not_vacuous_naive_baseline_breaches_heavily():
    e = Engine(6, 60, 1)
    out = naive_baseline(e)
    assert out["breach_client_days"] > 0.9 * out["total_client_days"]


def test_risk_agent_reduces_drawdown_in_stress():
    from apms.report import summarise
    on = summarise(Engine(20, 252, 21).run())["aggregate"]["max_dd"]
    off = summarise(Engine(20, 252, 21, risk_agent=False).run())["aggregate"]["max_dd"]
    assert on <= off + 1e-9
