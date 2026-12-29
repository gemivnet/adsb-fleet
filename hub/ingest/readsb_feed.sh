#!/usr/bin/env bash
# Send one site's stream to every network in its SITE_FEEDS (readsb-feed@SITE).
#
# One small net-only readsb per site with one outgoing connection per network.
# It never takes MLAT results in: networks forbid re-fed MLAT positions, and
# the hub's main readsb has them mixed into its output. So home is read from
# its node, not from the hub's 30005.
set -euo pipefail

[ "$#" -eq 1 ] || { echo "usage: $(basename "$0") SITE_ID" >&2; exit 64; }

LIB="${ADSB_FLEET_LIB:-/usr/local/lib/adsb-fleet-lib.sh}"
# shellcheck source=/dev/null
source "$LIB"
load_site_env "$1"
# shellcheck disable=SC2153  # both come from load_site_env
[ -n "${SITE_UUID:-}" ] || die "site $SITE_ID: SITE_UUID is not set"
if [ "$SITE_INDEX" -eq 0 ]; then
    [ -n "$NODE_HOST" ] || die "site $SITE_ID: NODE_HOST is not set"
    src="$NODE_HOST,30005"
else
    src="127.0.0.1,$SITE_RAW_PORT"
fi

RUN_DIR="/run/adsb-feed/$SITE_ID"
mkdir -p "$RUN_DIR"
(umask 077 && echo "$SITE_UUID" >"$RUN_DIR/uuid")

args=(
    --net-only --quiet
    --lat "$SITE_LAT" --lon "$SITE_LON" --max-range 450
    --write-json "$RUN_DIR" --write-json-every 5
    --uuid-file "$RUN_DIR/uuid"
    --net-heartbeat 60
    --net-connector "$src,beast_in"
    --net-bind-address 127.0.0.1
    # untouched copy for the MLAT clients, which need every message
    --net-bo-port "$SITE_FEED_PORT"
    --net-ri-port 0 --net-ro-port 0 --net-sbs-port 0 --net-bi-port 0
    --net-beast-reduce-out-port 0
)
n=0
while IFS='|' read -r _id _name host port _mlat _url; do
    args+=(--net-connector "$host,$port,beast_reduce_plus_out")
    n=$((n + 1))
done < <(site_feeds)
[ "$n" -gt 0 ] || die "site $SITE_ID: SITE_FEEDS matches nothing"

exec "${READSB_BIN:-/usr/bin/readsb}" "${args[@]}"
