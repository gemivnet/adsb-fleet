#!/usr/bin/env bash
# Copy the home node's readsb stats (Prometheus text and JSON) to the hub's web root, so the
# metrics server scrapes the machine that has the radio (gain, noise, dropped
# samples). A file is removed when the node does not answer: no stale data.
set -euo pipefail
LIB="${ADSB_FLEET_LIB:-/usr/local/lib/adsb-fleet-lib.sh}"
# shellcheck source=/dev/null
source "$LIB"
load_site_env home
dir=/run/adsb-node-stats
mkdir -p "$dir"
for f in stats.prom stats.json; do
    if curl -fsS -m 10 --max-filesize 1000000 -o "$dir/.new" "http://$NODE_HOST:8504/data/$f" 2>/dev/null && [ -s "$dir/.new" ]; then
        mv "$dir/.new" "$dir/$f"
    else
        rm -f "$dir/.new" "$dir/$f"
    fi
done
