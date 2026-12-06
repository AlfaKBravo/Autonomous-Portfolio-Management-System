"""Independent compliance oracle.

Deliberately does NOT import apms.rules: the mandate is re-transcribed here from
the written policy table, with different code structure, so a bug in the
production rule engine cannot hide itself from the tests (no common-mode failure).
Only raw instrument attributes (risk level, class, sector, flags) are shared.
"""

# risk_tolerance -> (max_instr_risk, max_equity, max_alt, max_crypto, min_cash+bond, min_cash, max_single, max_sector)
TABLE = {
    1: (2, .20, .05, .00, .60, .05, .05, .10),
    2: (3, .40, .10, .00, .35, .03, .07, .15),
    3: (4, .60, .15, .00, .20, .02, .08, .20),
    4: (4, .75, .20, .00, .10, .02, .09, .25),
    5: (5, .90, .25, .10, .00, .01, .10, .30),
}
TOL = 1e-9


def breaches(rt, excl_sectors, esg, restricted, universe, cash, qty, prices):
    """Return list of human-readable breach strings (empty == compliant)."""
    mr, meq, malt, mcr, mdef, mcash, msing, msec = TABLE[rt]
    inst = {i.symbol: i for i in universe}
    out = []
    held = {s: q for s, q in qty.items() if abs(q) > 1e-9}
    nav = cash + sum(q * prices[s] for s, q in held.items())
    if cash < -1e-6:
        out.append("negative cash")
    if any(q < 0 for q in held.values()):
        out.append("short position")
    if nav <= 0:
        out.append("nav<=0")
        return out
    eq = alt = cr = bd = 0.0
    sec = {}
    for s, q in held.items():
        i = inst[s]
        w = q * prices[s] / nav
        if i.risk_level > mr:
            out.append(f"unsuitable {s}")
        if s in restricted or i.sector in excl_sectors or (esg and i.esg_flag):
            out.append(f"excluded {s}")
        if i.single_name and w > msing + TOL:
            out.append(f"single {s} {w:.4f}")
        if i.sector_capped:
            sec[i.sector] = sec.get(i.sector, 0.0) + w
        cls = i.asset_class.value
        if cls == "equity":
            eq += w
        elif cls == "alt":
            alt += w
        elif cls == "crypto":
            cr += w
        else:
            bd += w
    for k, v in sec.items():
        if v > msec + TOL:
            out.append(f"sector {k} {v:.4f}")
    if eq > meq + TOL:
        out.append(f"equity {eq:.4f}")
    if alt > malt + TOL:
        out.append(f"alt {alt:.4f}")
    if cr > mcr + TOL:
        out.append(f"crypto {cr:.4f}")
    if cash / nav + bd < mdef - TOL:
        out.append("defensive floor")
    if cash / nav < mcash - TOL:
        out.append("cash floor")
    return out
