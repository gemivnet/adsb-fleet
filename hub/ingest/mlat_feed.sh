#!/usr/bin/env bash
# One MLAT client for one site and one network (adsb-mlat@SITE:NETWORK).
# Results are not kept: they must never get back into a site's stream.
set -euo pipefail

[ "$#" -eq 1 ] || { echo "usage: $(basename "$0") SITE:NETWORK" >&2; exit 64; }

LIB="${ADSB_FLEET_LIB:-/usr/local/lib/adsb-fleet-lib.sh}"
# shellcheck source=/dev/null
source "$LIB"
load_site_env "${1%%:*}"

server="$(site_feeds | awk -F'|' -v id="${1#*:}" '$1 == id { print $5 }')"
case "$server" in '' | -) die "$1: no MLAT server" ;; esac

uuid="$(mktemp)"    # private to this unit (PrivateTmp)
echo "$SITE_UUID" >"$uuid"

# The number after the name keeps two fleets with a site "home" apart.
exec "$MLAT_CLIENT" --input-type dump1090 --no-udp \
    --input-connect "127.0.0.1:$SITE_FEED_PORT" \
    --server "$server" --user "$SITE_ID-${SITE_UUID:0:4}" \
    --lat "$SITE_LAT" --lon "$SITE_LON" --alt "${SITE_ALT_M}m" \
    --privacy --uuid-file "$uuid"
