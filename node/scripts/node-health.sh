#!/usr/bin/env bash
# Quick local health readout for a feeder node. Run on the Pi.
set -euo pipefail

ENV_FILE="${NODE_SITE_ENV:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/site.env}"
SITE_DUAL_BAND=false
if [ -e "$ENV_FILE" ] && [ ! -r "$ENV_FILE" ]; then
    echo "cannot read $ENV_FILE: run this with sudo" >&2
    exit 1
fi
if [ -r "$ENV_FILE" ]; then
    # shellcheck source=/dev/null
    source "$ENV_FILE"
fi

msg_count() {
    sed -n 's/.*"messages"[[:space:]]*:[[:space:]]*\([0-9][0-9]*\).*/\1/p' "$1" 2>/dev/null | head -n 1
}

echo "== services =="
services=(readsb tailscaled nftables)
[ "$SITE_DUAL_BAND" = "true" ] && services+=(dump978-fa)
for s in "${services[@]}"; do
    printf '%-12s %s\n' "$s" "$(systemctl is-active "$s" 2>/dev/null || true)"
done

echo "== 1090 =="
json=/run/readsb/aircraft.json
if [ -r "$json" ]; then
    m1="$(msg_count "$json")"
    sleep 5
    m2="$(msg_count "$json")"
    aircraft="$(grep -c '"hex"' "$json" 2>/dev/null || true)"
    echo "aircraft now: $aircraft   messages: $m2   rate: $(((m2 - m1) / 5))/s"
else
    echo "no $json — readsb not running or not writing json"
fi

if [ "$SITE_DUAL_BAND" = "true" ]; then
    echo "== 978 =="
    if timeout 6 bash -c 'exec 3</dev/tcp/127.0.0.1/30978' 2>/dev/null; then
        echo "raw port 30978: accepting connections"
    else
        echo "raw port 30978: NOT reachable"
    fi
fi

echo "== tailscale =="
tailscale status --peers=false 2>/dev/null || echo "tailscale not up"
