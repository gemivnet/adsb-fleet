#!/usr/bin/env bash
# Shared helpers for fleet scripts. Source this file, don't execute it.
#
# Real config lives outside git: hub.env and sites.d/*.env under CONFIG_DIR
# (hub/install.sh symlinks /etc/adsb-fleet entries into the repo checkout).
# Committed *.env.example files document the schema.

CONFIG_DIR="${ADSB_FLEET_DIR:-/etc/adsb-fleet}"
# mlat-client comes with the ADS-B Exchange feed package.
# shellcheck disable=SC2034  # consumed by the scripts that source this lib
MLAT_CLIENT="${MLAT_CLIENT:-/usr/local/share/adsbexchange/venv/bin/mlat-client}"

die() {
    echo "$(basename "$0"): $*" >&2
    exit 1
}

load_hub_env() {
    local f="$CONFIG_DIR/hub.env"
    [ -r "$f" ] || die "missing $f (copy hub.env.example and fill it in)"
    # shellcheck source=/dev/null
    source "$f"
    local v
    for v in TUNNEL_USER REMOTE_HOST REMOTE_PORT VPN_IP; do
        [ -n "${!v:-}" ] || die "$f: $v is not set"
    done
    STATUS_FORWARD="${STATUS_FORWARD:-false}"
}

site_env_files() {
    # Deterministic order; empty output (not an error) when no sites exist yet.
    find "$CONFIG_DIR/sites.d/" -maxdepth 1 -name '*.env' 2>/dev/null | sort
}

load_site_env() {
    # load_site_env <site-id | path-to-env-file>
    # Sources the site file and derives the per-site ports (see docs/ports.md).
    local f="$1"
    case "$f" in
        */* | *.env) ;;
        *) f="$CONFIG_DIR/sites.d/$f.env" ;;
    esac
    [ -r "$f" ] || die "no such site env: $f"
    # Clear everything a previous load may have set so optional per-site
    # overrides never leak from one site into the next.
    unset SITE_ID SITE_INDEX SITE_NAME SITE_LAT SITE_LON SITE_ALT_M SITE_UUID \
        SITE_DUAL_BAND NODE_HOST SITE_LOCAL_SINK_PORT SITE_REMOTE_SINK_PORT \
        SITE_DIRECT_CONNECT SITE_INGEST_PORT SITE_INGEST_IN_PORT SITE_IGNORE_ICAO \
        SITE_FEEDS SITE_RAW_PORT SITE_FEED_PORT SITE_WEB_PORT SITE_WEB_REMOTE_PORT
    # shellcheck source=/dev/null
    source "$f"
    case "${SITE_ID:-}" in
        '' | *[!a-z0-9-]*) die "$f: SITE_ID must be non-empty [a-z0-9-]" ;;
    esac
    case "${SITE_INDEX:-}" in
        '' | *[!0-9]*) die "$f: SITE_INDEX must be a non-negative integer" ;;
    esac
    SITE_DUAL_BAND="${SITE_DUAL_BAND:-false}"
    # Remote sites feed the tunnel directly, tagged with their UUID. Home goes
    # through the batcher, which drops SITE_IGNORE_ICAO (and would strip a UUID).
    if [ "$SITE_INDEX" -eq 0 ]; then
        SITE_DIRECT_CONNECT=false
    else
        SITE_DIRECT_CONNECT="${SITE_DIRECT_CONNECT:-true}"
    fi
    SITE_IGNORE_ICAO="${SITE_IGNORE_ICAO:-}"
    NODE_HOST="${NODE_HOST:-}"
    SITE_FEEDS="${SITE_FEEDS:-}"
    # Everything a site hears, and the same again after its feeder.
    # shellcheck disable=SC2034
    SITE_RAW_PORT=$((32002 + SITE_INDEX * 10))
    # shellcheck disable=SC2034
    SITE_FEED_PORT=$((32003 + SITE_INDEX * 10))
    # A remote site's own map, and the port it gets on the aggregation server.
    # shellcheck disable=SC2034
    SITE_WEB_PORT=$((8100 + SITE_INDEX))
    SITE_WEB_REMOTE_PORT="${SITE_WEB_REMOTE_PORT:-}"
    case "$SITE_WEB_REMOTE_PORT" in *[!0-9]*) die "$f: SITE_WEB_REMOTE_PORT must be a port number" ;; esac
    if [ -n "$SITE_WEB_REMOTE_PORT" ] && [ "$SITE_INDEX" -eq 0 ]; then
        die "$f: home's map is already on 8008, leave SITE_WEB_REMOTE_PORT out"
    fi
    # Deterministic port scheme; explicit per-site values win — home keeps its
    # grandfathered pre-fleet 29004/30004 assignment this way.
    SITE_LOCAL_SINK_PORT="${SITE_LOCAL_SINK_PORT:-$((29010 + SITE_INDEX))}"
    # Every site shares the one port the remote readsb listens on.
    SITE_REMOTE_SINK_PORT="${SITE_REMOTE_SINK_PORT:-30004}"
    # shellcheck disable=SC2034  # consumed by the scripts that source this lib
    if [ "$SITE_INDEX" -eq 0 ]; then
        # Home: the hub's main readsb (net-only) pulls the home node, so the
        # native feeders, maps and metrics keep reading 30005 as before.
        SITE_INGEST_PORT=30005
        SITE_INGEST_IN_PORT=""
    else
        SITE_INGEST_PORT=$((32001 + SITE_INDEX * 10))
        SITE_INGEST_IN_PORT=$((32000 + SITE_INDEX * 10))
    fi
}

site_feeds() {
    # Lines of aggregators.conf chosen by the loaded site's SITE_FEEDS.
    local f="$CONFIG_DIR/aggregators.conf" line id w take
    [ -n "$SITE_FEEDS" ] || return 0
    [ -r "$f" ] || die "missing $f"
    while IFS= read -r line; do
        case "$line" in '' | '#'*) continue ;; esac
        id="${line%%|*}"
        take=false
        for w in $SITE_FEEDS; do
            case "$w" in
                all | "$id") take=true ;;
                "-$id") take=false ;;
            esac
        done
        if [ "$take" = true ]; then printf '%s\n' "$line"; fi
    done <"$f"
}
