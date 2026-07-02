# node.knitweb.art

The **"run a Knitweb node"** landing page + onboarding. Bitcoin-style: open a port,
run the process. No Docker required (Docker optional). Or carry a light node in your
pocket and spread it over Bluetooth.

The subdomain `node.knitweb.art` points at a live Knitweb node (Hetzner VPS
`85.10.159.171`) — the node serves this page about itself.

## Contents

| Path | What |
|---|---|
| `index.html` | Self-contained landing page (dark, monospace, zero deps) |
| `serve.py` | Stdlib static server + `/api/stats` + `/api/invite` |
| `install/knitweb-node.sh` | One-line native installer (venv → pinned `pulse` → port map → user service) |
| `install/Dockerfile` | Optional containerized node |
| `bridge/ble_spread.py` | bitchat-style BLE mesh spreading (pure, unit-testable skeleton) |
| `CNAME` | Custom-domain marker |

## Run the site locally

```sh
python3 serve.py                 # http://0.0.0.0:8080
NODE_PORT=8455 python3 serve.py  # point /api/stats at a local node
```

## Run a node (what the page installs)

```sh
curl -sSfL https://get.knitweb.art | sh
```

Under the hood: creates `~/.knitweb/.venv`, installs the pinned `pulse` package,
generates an identity (`chmod 600`), attempts NAT-PMP/UPnP mapping on TCP 8455,
installs a `systemd --user` (Linux) or `launchd` (macOS) service, and runs
`pulse node --wallet ~/.knitweb/wallet.json --listen 0.0.0.0:8455`. Works
outbound-only immediately; inbound is a bonus.

## Deploy

This is a static site + a tiny stdlib server. On the node host:

```sh
git clone https://github.com/Knitweb/node.knitweb.art
cd node.knitweb.art
python3 serve.py        # or put behind nginx/caddy on :80/:443
```

`get.knitweb.art` should serve `install/knitweb-node.sh` (plus its `.sha256` and
`.minisig`) so `curl … | sh` works and users can verify it.

## Trust

Open source (`github.com/Knitweb/pulse`), pinned `pulse` version + pip hash,
publishable `sha256` + minisign signature for the installer. Your private key
never leaves the device; only signed announcements + CIDs you publish are shared.

## Backlog

- `get.knitweb.art` release infra: signed manifest, `sha256` + minisign, version channels.
- Real `/api/stats` wired to `pulse host status` on the local daemon.
- `pulse uninstall` (remove venv + service + port map).
- Mobile PWA: identity gen, invite-code entry, relay announce; then BLE via `bleak`/native.
- Invite backend: unique codes, queue position, milestone tiers, sybil rate-limit + vouch requirement.
- AutoNAT / hole-punch step before relay fallback; Windows/WSL path.
