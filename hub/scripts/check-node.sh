#!/usr/bin/env bash
# From the hub: verify a node is reachable over the tailnet and actually
# streaming. Used at the bench (runbook step 6) and any time a site looks off.
#
#   check-node.sh SITE_ID
set -euo pipefail

if [ "$#" -ne 1 ]; then
    echo "usage: $(basename "$0") SITE_ID" >&2
    exit 64
fi

LIB="${ADSB_FLEET_LIB:-/usr/local/lib/adsb-fleet-lib.sh}"
# shellcheck source=/dev/null
source "$LIB"
load_site_env "$1"
[ -n "$NODE_HOST" ] || die "site $SITE_ID has no NODE_HOST"

tcp_check() { # tcp_check <port> <label>
    if timeout 5 bash -c "exec 3</dev/tcp/$NODE_HOST/$1" 2>/dev/null; then
        echo "  $NODE_HOST:$1 ($2): open"
    else
        echo "  $NODE_HOST:$1 ($2): CLOSED"
        FAILED=1
    fi
}

msg_count() {
    curl -fsS --max-time 5 "http://$NODE_HOST:8080/data/aircraft.json" 2>/dev/null |
        sed -n 's/.*"messages"[[:space:]]*:[[:space:]]*\([0-9][0-9]*\).*/\1/p' | head -n 1
}

FAILED=0
echo "site $SITE_ID ($SITE_NAME) — node $NODE_HOST"
echo "ports:"
tcp_check 30005 "1090 BEAST"
[ "$SITE_DUAL_BAND" = "true" ] && tcp_check 30978 "978 raw"
tcp_check 8080 "tar1090"

echo "message rate (5s sample):"
m1="$(msg_count || true)"
if [ -z "$m1" ]; then
    echo "  aircraft.json not fetchable"
    FAILED=1
else
    sleep 5
    m2="$(msg_count || true)"
    aircraft="$(curl -fsS --max-time 5 "http://$NODE_HOST:8080/data/aircraft.json" 2>/dev/null | grep -c '"hex"' || true)"
    # Both of these used to fall through to the arithmetic below and print a large
    # negative rate while still exiting RESULT: OK, which is the one outcome a health
    # check must never produce.
    if [ -z "$m2" ]; then
        echo "  second sample not fetchable - the node stopped responding mid-check"
        FAILED=1
    elif [ "$m2" -lt "$m1" ]; then
        echo "  message counter went backwards ($m1 -> $m2) - the decoder restarted"
        FAILED=1
    else
        echo "  messages total: $m2   rate: $(((m2 - m1) / 5))/s   aircraft now: ${aircraft:-?}"
    fi
fi

if [ "$FAILED" -ne 0 ]; then
    echo "RESULT: FAIL"
    exit 1
fi
echo "RESULT: OK"
