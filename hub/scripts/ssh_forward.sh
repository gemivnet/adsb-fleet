#!/usr/bin/env bash
# Forward one site's BEAST stream into its tunnel sink:
#   site ingest port -> adsb_batcher.py (ICAO filter + batching) -> local -L port
# Run as ssh-forward@SITE_ID.service; each site gets its own instance so
# streams are never merged and per-site identity survives end to end.
set -euo pipefail

if [ "$#" -ne 1 ]; then
    echo "usage: $(basename "$0") SITE_ID" >&2
    exit 64
fi

LIB="${ADSB_FLEET_LIB:-/usr/local/lib/adsb-fleet-lib.sh}"
# shellcheck source=/dev/null
source "$LIB"
load_site_env "$1"

export SITE_IGNORE_ICAO    # read by adsb_batcher.py
SRC_HOST="127.0.0.1"
SRC_PORT="${SITE_INGEST_PORT}"
SINK_HOST="127.0.0.1"
SINK_PORT="${SITE_LOCAL_SINK_PORT}"

TMPDIR="$(mktemp -d)"
FIFO="${TMPDIR}/socat.fifo"
mkfifo "${FIFO}"

# shellcheck disable=SC2329  # invoked via the EXIT trap
cleanup() {
    rm -rf "${TMPDIR}"
}
trap 'cleanup' EXIT

/usr/bin/socat -u TCP:"${SRC_HOST}:${SRC_PORT}" - >"${FIFO}" 2>/dev/null &
SOCAT_PID=$!

setsid bash -lc "cat \"${FIFO}\" | /usr/local/bin/adsb_batcher.py 2000 50 | /usr/bin/nc ${SINK_HOST} ${SINK_PORT}" &
PIPE_PID=$!

wait "${SOCAT_PID}" || true
if kill -0 "${PIPE_PID}" >/dev/null 2>&1; then
    kill -TERM -- -"${PIPE_PID}" 2>/dev/null || kill -TERM "${PIPE_PID}" 2>/dev/null || true
fi
wait "${PIPE_PID}" || true
exit 1
