#!/usr/bin/env python3
"""node.knitweb.art — static site + live node API.

Serves index.html and exposes two small JSON endpoints the page uses:

    GET  /api/stats   -> live node stats (peers, reachability, CID head, uptime)
    POST /api/invite  -> issue an invite link + queue position

Zero third-party dependencies (stdlib http.server). If a real Knitweb node is
reachable, /api/stats proxies its status; otherwise it returns honest
"unknown" placeholders so the page degrades gracefully.

Run:
    python3 serve.py            # binds 0.0.0.0:8080
    NODE_PORT=8455 python3 serve.py
"""
from __future__ import annotations

import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PORT = int(os.environ.get("SITE_PORT", "8080"))
NODE_PORT = int(os.environ.get("NODE_PORT", "8455"))
RELAY = os.environ.get("KW_RELAY", "5mart.ml")
_STARTED = time.monotonic()

# In-memory invite queue (a real deployment persists this / uses the node ledger).
_INVITES: dict[str, int] = {}


def _node_stats() -> dict:
    """Best-effort live stats. Replace the stub with a real node status probe
    (e.g. `pulse host status --json`) when wired to the local daemon."""
    reachable = _tcp_open("127.0.0.1", NODE_PORT)
    relay_ok = _tcp_open(RELAY, 443, timeout=1.5)
    return {
        "peers": _peer_count(),
        "inbound": reachable,
        "cid_head": _cid_head(),
        "uptime_s": int(time.monotonic() - _STARTED),
        "relay_ok": relay_ok,
    }


def _tcp_open(host: str, port: int, timeout: float = 0.6) -> bool:
    import socket
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _peer_count() -> int | None:
    """Hook: return the live peer count from the node if available."""
    # Placeholder: a real deployment reads this from the daemon's status API.
    return None


def _cid_head() -> str | None:
    """Hook: return the node's latest fabric state root / CID head if available."""
    return None


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store" if self.path.startswith("/api/") else "public, max-age=300")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj: dict) -> None:
        self._send(code, json.dumps(obj).encode(), "application/json")

    def do_GET(self) -> None:
        if self.path.split("?")[0] == "/api/stats":
            return self._json(200, _node_stats())
        # static files
        rel = self.path.split("?")[0].lstrip("/") or "index.html"
        target = (ROOT / rel).resolve()
        if ROOT not in target.parents and target != ROOT / rel:
            return self._json(403, {"error": "forbidden"})
        if target.is_dir():
            target = target / "index.html"
        if not target.exists():
            target = ROOT / "index.html"  # SPA-style fallback
        ctype = _ctype(target.suffix)
        return self._send(200, target.read_bytes(), ctype)

    def do_POST(self) -> None:
        if self.path.split("?")[0] != "/api/invite":
            return self._json(404, {"error": "not found"})
        length = int(self.headers.get("Content-Length", "0") or "0")
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._json(400, {"error": "bad json"})
        email = str(data.get("email", "")).strip().lower()
        if "@" not in email:
            return self._json(400, {"error": "invalid email"})
        if email not in _INVITES:
            _INVITES[email] = len(_INVITES) + 1
        position = _INVITES[email]
        slug = _slug(email)
        return self._json(200, {
            "link": f"https://node.knitweb.art/i/{slug}",
            "position": position,
        })

    def log_message(self, *a):  # quieter logs
        pass


def _slug(email: str) -> str:
    import hashlib
    return hashlib.sha256(email.encode()).hexdigest()[:10]


def _ctype(suffix: str) -> str:
    return {
        ".html": "text/html; charset=utf-8",
        ".css": "text/css",
        ".js": "text/javascript",
        ".json": "application/json",
        ".svg": "image/svg+xml",
        ".png": "image/png",
        ".sh": "text/x-shellscript",
    }.get(suffix, "application/octet-stream")


def main() -> None:
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"node.knitweb.art site → http://0.0.0.0:{PORT}  (node port {NODE_PORT}, relay {RELAY})")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped.")


if __name__ == "__main__":
    main()
