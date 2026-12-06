"""Append-only, hash-chained audit log (tamper-evident)."""
from __future__ import annotations

import hashlib
import json

GENESIS = "0" * 64


def _digest(prev: str, body: dict) -> str:
    raw = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256((prev + raw).encode()).hexdigest()


class AuditLog:
    def __init__(self, path: str | None = None, keep: bool = False):
        self.head = GENESIS
        self.seq = 0
        self.entries: list[dict] | None = [] if keep else None
        self._fh = open(path, "w", encoding="utf-8") if path else None

    def append(self, day: int, client: str, agent: str, kind: str, payload: dict) -> str:
        body = {"seq": self.seq, "day": day, "client": client, "agent": agent, "kind": kind, "payload": payload}
        h = _digest(self.head, body)
        entry = {**body, "prev": self.head, "hash": h}
        self.head = h
        self.seq += 1
        if self.entries is not None:
            self.entries.append(entry)
        if self._fh:
            self._fh.write(json.dumps(entry, separators=(",", ":")) + "\n")
        return h

    def close(self):
        if self._fh:
            self._fh.close()
            self._fh = None


def verify_chain(entries: list[dict]) -> bool:
    prev = GENESIS
    for n, e in enumerate(entries):
        body = {k: e[k] for k in ("seq", "day", "client", "agent", "kind", "payload")}
        if e["seq"] != n or e["prev"] != prev or _digest(prev, body) != e["hash"]:
            return False
        prev = e["hash"]
    return True
