#!/usr/bin/env bash
set -euo pipefail

LOCAL_HOST="127.0.0.1"
LOCAL_PORT="30005"
LOCAL_SINK_HOST="127.0.0.1"
LOCAL_SINK_PORT="29004"

TMPDIR="$(mktemp -d)"
FIFO="${TMPDIR}/socat.fifo"
mkfifo "${FIFO}"

cleanup() {
    rm -rf "${TMPDIR}"
}
trap 'cleanup' EXIT

/usr/bin/socat -u TCP:${LOCAL_HOST}:${LOCAL_PORT} - >"${FIFO}" 2>/dev/null &
SOCAT_PID=$!

setsid bash -lc "cat \"${FIFO}\" | /usr/local/bin/adsb_batcher.py 2000 50 | /usr/bin/nc ${LOCAL_SINK_HOST} ${LOCAL_SINK_PORT}" &
PIPE_PID=$!

wait "${SOCAT_PID}" || true
if kill -0 "${PIPE_PID}" >/dev/null 2>&1; then
    kill -TERM -- -"${PIPE_PID}" 2>/dev/null || kill -TERM "${PIPE_PID}" 2>/dev/null || true
fi
wait "${PIPE_PID}" || true
exit 1
