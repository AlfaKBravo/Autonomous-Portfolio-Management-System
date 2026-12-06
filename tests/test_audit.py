from apms.audit import AuditLog, verify_chain


def make(n=20):
    a = AuditLog(keep=True)
    for k in range(n):
        a.append(k, "C1", "x", "k", {"v": k})
    return a


def test_chain_verifies():
    assert verify_chain(make().entries)


def test_tamper_payload_detected():
    e = make().entries
    e[7]["payload"]["v"] = 999
    assert not verify_chain(e)


def test_delete_and_reorder_detected():
    e = make().entries
    assert not verify_chain(e[:5] + e[6:])
    e2 = make().entries
    e2[3], e2[4] = e2[4], e2[3]
    assert not verify_chain(e2)
