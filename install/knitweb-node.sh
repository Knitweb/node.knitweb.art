#!/bin/sh
# knitweb-node.sh — install & run a Knitweb node, Bitcoin-style.
#
#   curl -sSfL https://get.knitweb.art | sh
#
# What it does (idempotent, no root, never silently edits your rc files):
#   1. Check OS/arch + python3 >= 3.11
#   2. Create ~/.knitweb/.venv and install the pinned `pulse` package
#   3. Create a wallet/identity if absent (chmod 600)
#   4. Attempt automatic port mapping (NAT-PMP -> UPnP), else print a forward hint
#   5. Install a user service (systemd --user on Linux, launchd on macOS)
#   6. Start the node daemon, listening on TCP $KW_PORT (default 8455)
#
# The node works OUTBOUND-ONLY immediately; inbound reachability is a bonus.
# Docker is NOT required. Override anything via env: KW_PORT, KW_HOME, KW_PKG.
set -eu

KW_HOME="${KW_HOME:-$HOME/.knitweb}"
KW_PORT="${KW_PORT:-8455}"
KW_PKG="${KW_PKG:-pulse}"          # pin to e.g. pulse==0.7.0 for reproducible installs
KW_RELAY="${KW_RELAY:-5mart.ml}"
VENV="$KW_HOME/.venv"
WALLET="$KW_HOME/wallet.json"
PY="${PYTHON:-python3}"

say(){ printf '\033[36m▸\033[0m %s\n' "$1"; }
warn(){ printf '\033[33m!\033[0m %s\n' "$1"; }
die(){ printf '\033[31m✗ %s\033[0m\n' "$1" >&2; exit 1; }

# ── 1. preflight ────────────────────────────────────────────────────────────
OS="$(uname -s)"
case "$OS" in Linux|Darwin) ;; *) die "Unsupported OS: $OS (Linux/macOS only; on Windows use WSL)";; esac
command -v "$PY" >/dev/null 2>&1 || die "python3 not found — install Python 3.11+ first"
PYV="$("$PY" -c 'import sys;print("%d.%d"%sys.version_info[:2])')"
case "$PYV" in
  3.1[1-9]|3.[2-9][0-9]|[4-9].*) ;;
  *) die "Python $PYV too old — need >= 3.11";;
esac
say "python $PYV on $OS — ok"

# ── 2. venv + package ───────────────────────────────────────────────────────
mkdir -p "$KW_HOME"
[ -d "$VENV" ] || { say "creating venv at $VENV"; "$PY" -m venv "$VENV"; }
# shellcheck disable=SC1091
. "$VENV/bin/activate"
say "installing $KW_PKG (this can take ~30s on first run)"
pip install --quiet --upgrade pip
# miniupnpc/py-natpmp are optional; the node degrades to outbound-only without them.
pip install --quiet "$KW_PKG" || die "pip install $KW_PKG failed"
pip install --quiet miniupnpc py-natpmp 2>/dev/null || warn "port-mapping libs unavailable — will run outbound-only unless you forward manually"

# ── 3. wallet / identity ────────────────────────────────────────────────────
if [ ! -f "$WALLET" ]; then
  say "generating node identity"
  pulse wallet --out "$WALLET" >/dev/null
  chmod 600 "$WALLET"
else
  say "reusing identity at $WALLET"
fi
ADDR="$(pulse address --wallet "$WALLET" 2>/dev/null | head -n1 || echo '?')"

# ── 4. port mapping (non-fatal) ─────────────────────────────────────────────
map_port(){
  "$PY" - "$KW_PORT" <<'PYEOF' 2>/dev/null || return 1
import sys
port = int(sys.argv[1])
# Try NAT-PMP/PCP first, then UPnP IGD. Any success prints the mapping.
try:
    import natpmp
    natpmp.map_port(natpmp.NATPMP_PROTOCOL_TCP, port, port, 3600)
    print("natpmp"); sys.exit(0)
except Exception:
    pass
try:
    import miniupnpc
    u = miniupnpc.UPnP(); u.discoverdelay = 200
    if u.discover() > 0:
        u.selectigd()
        u.addportmapping(port, 'TCP', u.lanaddr, port, 'knitweb-node', '')
        print("upnp:" + u.externalipaddress()); sys.exit(0)
except Exception:
    pass
sys.exit(1)
PYEOF
}
REACH="outbound-only"
if MAP="$(map_port)"; then
  REACH="reachable ($MAP)"
  say "port TCP $KW_PORT mapped: $MAP"
else
  warn "could not auto-map a port. Node runs fine outbound-only."
  warn "To accept inbound peers (Bitcoin-style), forward TCP $KW_PORT -> this machine's LAN IP on your router."
fi

# ── 5. supervise (systemd --user / launchd) ─────────────────────────────────
START_CMD="$VENV/bin/pulse node --wallet $WALLET --listen 0.0.0.0:$KW_PORT"
if [ "$OS" = "Linux" ] && command -v systemctl >/dev/null 2>&1; then
  UNIT_DIR="$HOME/.config/systemd/user"; mkdir -p "$UNIT_DIR"
  cat > "$UNIT_DIR/knitweb-node.service" <<UNIT
[Unit]
Description=Knitweb node
After=network-online.target
[Service]
ExecStart=$START_CMD
Restart=on-failure
RestartSec=5
[Install]
WantedBy=default.target
UNIT
  systemctl --user daemon-reload
  systemctl --user enable --now knitweb-node.service
  say "installed systemd --user service 'knitweb-node' (auto-restart)"
  warn "run 'loginctl enable-linger $USER' to keep the node running after logout"
elif [ "$OS" = "Darwin" ]; then
  PLIST="$HOME/Library/LaunchAgents/art.knitweb.node.plist"
  mkdir -p "$HOME/Library/LaunchAgents"
  cat > "$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>art.knitweb.node</string>
  <key>ProgramArguments</key><array>
    <string>$VENV/bin/pulse</string><string>node</string>
    <string>--wallet</string><string>$WALLET</string>
    <string>--listen</string><string>0.0.0.0:$KW_PORT</string>
  </array>
  <key>RunAtLoad</key><true/><key>KeepAlive</key><true/>
</dict></plist>
PLIST
  launchctl unload "$PLIST" 2>/dev/null || true
  launchctl load "$PLIST"
  say "installed launchd agent 'art.knitweb.node' (auto-restart)"
else
  warn "no supervisor available — starting in the foreground (Ctrl-C to stop)"
  exec $START_CMD
fi

# ── 6. done ─────────────────────────────────────────────────────────────────
printf '\n\033[32m✓ Knitweb node running\033[0m\n'
printf '  identity : %s\n' "$ADDR"
printf '  listen   : 0.0.0.0:%s  (%s)\n' "$KW_PORT" "$REACH"
printf '  relay    : %s\n' "$KW_RELAY"
printf '  logs     : journalctl --user -u knitweb-node -f   (Linux)\n'
printf '           : log stream --predicate '"'"'process == "pulse"'"'"'   (macOS)\n'
printf '  stop     : pulse uninstall   (removes venv + service + port map)\n\n'
printf 'Add to PATH to use "pulse" directly (paste into your shell rc):\n'
printf '  export PATH="%s/bin:$PATH"\n\n' "$VENV"
