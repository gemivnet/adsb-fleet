#!/usr/bin/env bash
# Idempotent hub installer/updater. Safe to re-run after a git pull or after
# adding a site file under sites.d/. Run as root on the hub VM.
#
# What it does, in order:
#   1. installs scripts, the shared lib, and OUR systemd units
#   2. points /etc/adsb-fleet at the config in this checkout (hub.env, sites.d/)
#   3. installs/starts Tailscale as adsb-hub (skipped if already running)
# Vendor units (fr24feed, fr24uat-feed, adsbexchange-stats) are reference
# copies only and are never installed by this script.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HUB_DIR="$REPO_DIR/hub"
CONFIG_DIR="${ADSB_FLEET_DIR:-/etc/adsb-fleet}"

log() { echo "install.sh: $*" >&2; }

[ "$(id -u)" -eq 0 ] || { log "must run as root"; exit 1; }

OWN_UNITS=(
    usbip-rtlsdr.service
    usbip-watchdog.service
    ssh-master.service
    ssh-forward@.service
)

install_files() {
    install -m 755 "$HUB_DIR/scripts/adsb_batcher.py" /usr/local/bin/adsb_batcher.py
    install -m 755 "$HUB_DIR/scripts/ssh_forward.sh" /usr/local/bin/ssh_forward.sh
    install -m 755 "$HUB_DIR/scripts/gen-ssh-master.sh" /usr/local/bin/gen-ssh-master.sh
    install -m 644 "$HUB_DIR/scripts/fleet-lib.sh" /usr/local/lib/adsb-fleet-lib.sh
    install -m 755 "$HUB_DIR/scripts/usbip-attach-rtlsdr" /usr/local/sbin/usbip-attach-rtlsdr
    install -m 755 "$HUB_DIR/scripts/usbip-watchdog" /usr/local/sbin/usbip-watchdog
    install -m 755 "$HUB_DIR/ingest/readsb_ingest.sh" /usr/local/bin/readsb_ingest.sh
    install -m 644 "$HUB_DIR/ingest/readsb-ingest@.service" /etc/systemd/system/readsb-ingest@.service
    local u
    for u in "${OWN_UNITS[@]}"; do
        install -m 644 "$HUB_DIR/systemd/$u" "/etc/systemd/system/$u"
    done
    systemctl daemon-reload
    log "installed scripts and units"
}

setup_config() {
    mkdir -p "$CONFIG_DIR"
    # Real config (gitignored) lives in the checkout; /etc just points at it,
    # so editing the checkout is live and there is exactly one copy.
    ln -sfn "$REPO_DIR/sites.d" "$CONFIG_DIR/sites.d"
    if [ -f "$REPO_DIR/hub.env" ]; then
        ln -sfn "$REPO_DIR/hub.env" "$CONFIG_DIR/hub.env"
    else
        log "WARNING: $REPO_DIR/hub.env missing — copy hub.env.example and fill it in"
    fi
    log "config linked at $CONFIG_DIR -> $REPO_DIR"
}

setup_tailscale() {
    if ! command -v tailscale >/dev/null 2>&1; then
        log "installing tailscale"
        curl -fsSL https://tailscale.com/install.sh | sh
    fi
    systemctl enable --now tailscaled
    if tailscale status >/dev/null 2>&1; then
        log "tailscale already up ($(tailscale status --peers=false 2>/dev/null | head -n 1))"
        return
    fi
    local ts_authkey=""
    if [ -r "$CONFIG_DIR/hub.env" ]; then
        # shellcheck source=/dev/null
        ts_authkey="$(source "$CONFIG_DIR/hub.env" && echo "${TS_AUTHKEY:-}")"
    fi
    if [ -z "$ts_authkey" ]; then
        log "WARNING: tailscale not up and TS_AUTHKEY not set in hub.env — skipping 'tailscale up'"
        return
    fi
    # No route/exit-node advertisement: the hub only pulls node streams.
    tailscale up --authkey="$ts_authkey" --hostname=adsb-hub \
        --advertise-tags=tag:adsb-hub --ssh
    log "tailscale up as adsb-hub"
}

install_files
setup_config
setup_tailscale
log "done"
