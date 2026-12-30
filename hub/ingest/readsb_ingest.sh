#!/usr/bin/env bash
# Launch the per-site ingest readsb for one remote node (readsb-ingest@SITE).
# Pulls the node's streams over the tailnet and re-exposes them on this
# site's hub-local ports — one dedicated process per site so streams are
# never merged and per-site identity survives to every consumer.
#
#   node 30005 (1090 BEAST) ─┐
#   node 30978 (978 raw)    ─┤ converted in-process via uat_in [dual band]
#                            ▼
#   readsb --net-only ... --net-beast-reduce-out-port 32001+N*10
#                            │
#                            ├─ ssh-forward@SITE (batcher -> tunnel -L)  [default]
#                            └─ or direct beast_reduce_plus_out into the -L
#                               port when SITE_DIRECT_CONNECT=true
set -euo pipefail

if [ "$#" -ne 1 ]; then
    echo "usage: $(basename "$0") SITE_ID" >&2
    exit 64
fi

LIB="${ADSB_FLEET_LIB:-/usr/local/lib/adsb-fleet-lib.sh}"
# shellcheck source=/dev/null
source "$LIB"
load_site_env "$1"

[ "$SITE_INDEX" -ne 0 ] ||
    die "site $SITE_ID is the hub's own receiver — it has no ingest instance"
[ -n "$NODE_HOST" ] || die "site $SITE_ID: NODE_HOST is not set"

RUN_DIR="/run/adsb-ingest/$SITE_ID"
mkdir -p "$RUN_DIR"

# Sites with aggregator feed containers need their ingest ports reachable
# from the docker bridge (containers hit host.docker.internal), so those
# bind 0.0.0.0; everyone else stays on loopback. The hub sits behind NAT —
# worst case exposure is the home LAN.
BIND_ADDR=127.0.0.1
if [ -e "$CONFIG_DIR/feeds/$SITE_ID/feeds.env" ]; then    # its keys are not ours to read
    BIND_ADDR=0.0.0.0
fi

# This site's map is public: round the position to about a kilometre before
# readsb sees it, so distances to aircraft cannot give the real one away.
if [ -n "$SITE_WEB_REMOTE_PORT" ]; then
    SITE_LAT="$(printf '%.2f' "$SITE_LAT")"
    SITE_LON="$(printf '%.2f' "$SITE_LON")"
fi

args=(
    --net-only --quiet
    --lat "$SITE_LAT" --lon "$SITE_LON"
    --write-json "$RUN_DIR" --write-json-every 1
    # pull 1090 BEAST from the node over the tailnet
    --net-connector "$NODE_HOST,30005,beast_in"
    # per-site outputs/inputs (docs/ports.md)
    --net-bind-address "$BIND_ADDR"
    --net-bi-port "$SITE_INGEST_IN_PORT"
    --net-beast-reduce-out-port "$SITE_INGEST_PORT"
    # every other default listener off — instances must not collide
    --net-ri-port 0 --net-ro-port 0 --net-sbs-port 0
    # everything, for readsb-feed@SITE
    --net-bo-port "$SITE_RAW_PORT"
)

if [ "$SITE_DUAL_BAND" = "true" ]; then
    # 978 rides inside this site's stream (in-process uat2esnt conversion),
    # never a shared side channel, or those targets would lose site
    # attribution downstream. Requires a readsb recent enough to know the
    # uat_in connector type; the service fails fast at start if not.
    args+=(--net-connector "$NODE_HOST,30978,uat_in")
fi

if [ "$SITE_DIRECT_CONNECT" = "true" ]; then
    # Topology (b): feed the tunnel -L port directly with in-band UUID,
    # bypassing the batcher (no ICAO filtering on this path).
    # Private: the web server serves this directory.
    (umask 077 && echo "$SITE_UUID" >"$RUN_DIR/uuid")
    args+=(
        --uuid-file "$RUN_DIR/uuid"
        --net-connector "127.0.0.1,$SITE_LOCAL_SINK_PORT,beast_reduce_plus_out"
    )
fi

exec "${READSB_BIN:-/usr/bin/readsb}" "${args[@]}"
