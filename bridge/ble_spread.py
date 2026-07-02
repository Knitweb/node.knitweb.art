#!/usr/bin/env python3
"""ble_spread.py — bitchat-style Bluetooth-LE spreading for Knitweb light nodes.

Concept + reference skeleton for offline propagation of node announcements and
content CIDs over a Bluetooth Low-Energy mesh — so knowledge crosses a crowd
with no internet, then flushes to the 5mart.ml relay when connectivity returns.

Design (mirrors bitchat's BLE mesh):
  * Packet   : a signed announcement {peer_id, cid_head, sig}, one BLE MTU (~512B).
               Larger payloads are fragmented with a manifest CID.
  * Gossip   : flood with an 8-bit TTL (<=7 hops); decrement per hop.
  * Dedup    : a Bloom filter over recently-seen packet ids kills loops.
  * Store &  : cache recent announcements and replay them to any newly-seen
    forward   peer, so a packet keeps travelling after its origin is gone.
  * Trust    : every packet is content-addressed + signed, so a relayed CID is
               trustworthy no matter who forwarded it — zero trust in hops.
  * Flush    : on regaining connectivity, push everything carried to the relay.

This module is transport-agnostic: plug in `bleak` (cross-platform BLE) or a
native iOS/Android bridge for the actual radio. The mesh logic below is pure and
unit-testable without hardware.
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field

MAX_TTL = 7
MTU = 512  # conservative BLE characteristic payload


@dataclass(frozen=True)
class Announcement:
    """A signed, content-addressed node/CID announcement."""
    peer_id: str
    cid_head: str
    sig: str
    ttl: int = MAX_TTL
    ts: int = 0  # caller-supplied timestamp (kept out of the packet id)

    @property
    def packet_id(self) -> str:
        """Stable id over the *content* (not ttl/ts), so the same announcement
        floods once regardless of hop count."""
        body = json.dumps(
            {"peer_id": self.peer_id, "cid_head": self.cid_head, "sig": self.sig},
            sort_keys=True, separators=(",", ":"),
        )
        return hashlib.sha256(body.encode()).hexdigest()[:16]

    def encode(self) -> bytes:
        blob = json.dumps({
            "p": self.peer_id, "c": self.cid_head, "s": self.sig, "t": self.ttl,
        }, separators=(",", ":")).encode()
        if len(blob) > MTU:
            raise ValueError(f"announcement exceeds one BLE MTU ({len(blob)}>{MTU}); fragment it")
        return blob

    @classmethod
    def decode(cls, blob: bytes) -> "Announcement":
        d = json.loads(blob)
        return cls(peer_id=d["p"], cid_head=d["c"], sig=d["s"], ttl=int(d.get("t", MAX_TTL)))

    def hop(self) -> "Announcement | None":
        """Return this announcement with TTL decremented, or None if exhausted."""
        if self.ttl <= 1:
            return None
        return Announcement(self.peer_id, self.cid_head, self.sig, ttl=self.ttl - 1, ts=self.ts)


class _Bloom:
    """Tiny fixed-size Bloom filter for loop suppression (no deps)."""

    def __init__(self, bits: int = 8192, k: int = 4):
        self.bits, self.k = bits, k
        self._b = bytearray(bits // 8)

    def _idxs(self, item: str):
        h = hashlib.sha256(item.encode()).digest()
        for i in range(self.k):
            yield int.from_bytes(h[i * 4:i * 4 + 4], "big") % self.bits

    def add(self, item: str) -> None:
        for i in self._idxs(item):
            self._b[i // 8] |= 1 << (i % 8)

    def __contains__(self, item: str) -> bool:
        return all(self._b[i // 8] & (1 << (i % 8)) for i in self._idxs(item))


@dataclass
class BleMesh:
    """Pure mesh state machine: feed it received packets, get packets to relay.

    Radio-agnostic. Wire `on_receive` to your BLE scan callback and forward the
    returned packets over your BLE advertise/write path.
    """
    seen: _Bloom = field(default_factory=_Bloom)
    cache: dict[str, Announcement] = field(default_factory=dict)
    cache_ttl_s: int = 3600

    def announce(self, ann: Announcement) -> list[bytes]:
        """Originate a local announcement; returns packets to broadcast."""
        self.seen.add(ann.packet_id)
        self.cache[ann.packet_id] = ann
        return [ann.encode()]

    def on_receive(self, blob: bytes) -> list[bytes]:
        """Handle a received BLE packet. Returns packets to re-broadcast (flood)."""
        try:
            ann = Announcement.decode(blob)
        except Exception:
            return []
        pid = ann.packet_id
        if pid in self.seen:
            return []              # dedup: already flooded this content
        self.seen.add(pid)
        self.cache[pid] = ann
        nxt = ann.hop()
        return [nxt.encode()] if nxt else []

    def replay_for_new_peer(self) -> list[bytes]:
        """Store-and-forward: everything we carry, for a freshly-seen peer."""
        return [a.encode() for a in self.cache.values() if a.ttl > 1]

    def drain_for_relay(self) -> list[Announcement]:
        """On regaining connectivity, hand carried announcements to the relay
        flush (e.g. knitweb_bridge.py sync -> 5mart.ml)."""
        items = list(self.cache.values())
        self.cache.clear()
        return items


if __name__ == "__main__":  # tiny self-check, no hardware needed
    a = Announcement(peer_id="pls1abc", cid_head="lcid:deadbeef", sig="sig", ts=int(time.time()))
    m1, m2 = BleMesh(), BleMesh()
    out = m1.announce(a)
    relayed = m2.on_receive(out[0])          # node 2 hears node 1, re-floods with TTL-1
    assert relayed, "expected a re-broadcast"
    assert not m2.on_receive(out[0]), "dedup should suppress the repeat"
    assert Announcement.decode(relayed[0]).ttl == MAX_TTL - 1
    print("ble_spread self-check ok — flood + dedup + ttl decrement work")
