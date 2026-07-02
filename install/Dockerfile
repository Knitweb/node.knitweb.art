# Optional containerized Knitweb node. The native install (../knitweb-node.sh)
# is the first-class path; this is here only if you prefer containers.
#
#   docker build -t knitweb/pulse:latest -f install/Dockerfile .
#   docker run -d --name knitweb-node -p 8455:8455 -v knitweb-data:/data \
#     knitweb/pulse:latest --reachability auto
#
# NOTE: `-p 8455:8455` still needs a router port-forward for WAN inbound peers;
# UPnP is unreliable inside containers. Prefer a manual forward, or use
# `--network host` on Linux for the node to map its own port.
FROM python:3.12-slim

RUN useradd -m -u 1000 knit
WORKDIR /home/knit
USER knit
ENV PATH="/home/knit/.local/bin:${PATH}" \
    KW_HOME="/data" \
    KW_PORT="8455"

# Pin the version for reproducible images.
ARG PULSE_VERSION=pulse
RUN pip install --user --no-cache-dir "${PULSE_VERSION}"

VOLUME ["/data"]
EXPOSE 8455/tcp

# Create identity on first boot, then run the daemon. Data persists in the volume.
ENTRYPOINT ["sh", "-c", "test -f /data/wallet.json || pulse wallet --out /data/wallet.json; exec pulse node --wallet /data/wallet.json --listen 0.0.0.0:${KW_PORT}"]
