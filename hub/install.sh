#!/usr/bin/env bash
# Idempotent hub installer/updater. Safe to re-run after a git pull or after
# adding a site file under sites.d/. Run as root on the hub VM.
#
# What it does, in order:
#   1. installs scripts, the shared lib, OUR systemd units and their users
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
    ssh-master.service
    ssh-forward@.service
    adsb-fleet-metrics.service
    adsb-fleet-metrics.timer
    adsb-node-stats.service
    adsb-node-stats.timer
    adsb-node-hosts.service
    adsb-node-hosts.timer
    tar1090-site@.service
)

# Units that run as their own user and read the config in this checkout.
SANDBOXED=(
    readsb-ingest@.service
    readsb-feed@.service
    adsb-mlat@.service
    ssh-forward@.service
    adsb-status.service
    adsb-fleet-metrics.service
    adsb-node-stats.service
)

setup_users() {
    install -D -m 644 "$HUB_DIR/sysusers.conf" /etc/sysusers.d/adsb-fleet.conf
    systemd-sysusers adsb-fleet.conf
    # The site files are private: their group may read them, nobody else.
    local f u
    for f in "$REPO_DIR"/sites.d/*.env; do
        [ -e "$f" ] || continue
        chgrp adsb-fleet "$f"
        chmod 640 "$f"
    done
    # Aggregator keys: only the status page looks inside.
    for f in "$REPO_DIR"/hub/ingest/feeds/*/feeds.env; do
        [ -e "$f" ] || continue
        chgrp adsb-status "$f"
        chmod 640 "$f"
    done
    # Their sandbox hides /home: let the config through, and nothing else.
    for u in "${SANDBOXED[@]}"; do
        mkdir -p "/etc/systemd/system/$u.d"
        printf '[Service]\nBindReadOnlyPaths=%s %s\n' "$REPO_DIR/sites.d" "$REPO_DIR/hub/ingest" \
            >"/etc/systemd/system/$u.d/config.conf"
    done
}

install_files() {
    install -m 755 "$HUB_DIR/scripts/adsb_batcher.py" /usr/local/bin/adsb_batcher.py
    install -m 755 "$HUB_DIR/scripts/ssh_forward.sh" /usr/local/bin/ssh_forward.sh
    install -m 755 "$HUB_DIR/scripts/gen-ssh-master.sh" /usr/local/bin/gen-ssh-master.sh
    install -m 755 "$HUB_DIR/scripts/gen-site-web.sh" /usr/local/bin/gen-site-web.sh
    install -m 755 "$HUB_DIR/scripts/check-node.sh" /usr/local/bin/check-node.sh
    install -m 755 "$HUB_DIR/scripts/gen-feeds.sh" /usr/local/bin/gen-feeds.sh
    install -m 644 "$HUB_DIR/scripts/fleet-lib.sh" /usr/local/lib/adsb-fleet-lib.sh
    install -m 755 "$HUB_DIR/ingest/readsb_ingest.sh" /usr/local/bin/readsb_ingest.sh
    install -m 644 "$HUB_DIR/ingest/readsb-ingest@.service" /etc/systemd/system/readsb-ingest@.service
    install -m 755 "$HUB_DIR/ingest/readsb_feed.sh" /usr/local/bin/readsb_feed.sh
    install -m 755 "$HUB_DIR/ingest/mlat_feed.sh" /usr/local/bin/mlat_feed.sh
    install -m 644 "$HUB_DIR/ingest/readsb-feed@.service" /etc/systemd/system/readsb-feed@.service
    install -m 644 "$HUB_DIR/ingest/adsb-mlat@.service" /etc/systemd/system/adsb-mlat@.service
    install -m 755 "$HUB_DIR/status/adsb-status.py" /usr/local/bin/adsb-status.py
    install -m 644 "$HUB_DIR/status/adsb-status.service" /etc/systemd/system/adsb-status.service
    local u
    for u in "${OWN_UNITS[@]}"; do
        install -m 644 "$HUB_DIR/systemd/$u" "/etc/systemd/system/$u"
    done
    install -m 755 "$HUB_DIR/scripts/node-stats.sh" /usr/local/bin/adsb-node-stats.sh
    install -m 755 "$HUB_DIR/scripts/node-hosts.py" /usr/local/bin/adsb-node-hosts
    setup_users
    systemctl daemon-reload
    log "installed scripts and units"
}

setup_config() {
    mkdir -p "$CONFIG_DIR"
    # Real config (gitignored) lives in the checkout; /etc just points at it,
    # so editing the checkout is live and there is exactly one copy.
    ln -sfn "$REPO_DIR/sites.d" "$CONFIG_DIR/sites.d"
    ln -sfn "$REPO_DIR/hub/ingest/feeds" "$CONFIG_DIR/feeds"
    ln -sfn "$REPO_DIR/hub/ingest/aggregators.conf" "$CONFIG_DIR/aggregators.conf"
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
    # DNS stays with the LAN: the policy gives the hub no tailnet nameserver.
    tailscale up --authkey="$ts_authkey" --hostname=adsb-hub \
        --advertise-tags=tag:adsb-hub --ssh --accept-dns=false
    log "tailscale up as adsb-hub"
}

apply_node_hosts() {
    # Nothing else resolves the nodes' names: see setup_tailscale.
    adsb-node-hosts || log "WARNING: could not write the nodes' addresses, the timer retries"
    systemctl enable --now adsb-node-hosts.timer
}

apply_unit() { # apply_unit <unit> <input>...   (an input is a file, or any other text)
    # Enable it, and restart it when it is not running or an input changed since
    # its last start: 'enable --now' leaves a running unit on the old settings.
    local unit="$1" mark="/var/lib/adsb-fleet/$1.sha256" sum i
    shift
    sum="$(for i in "$@"; do if [ -f "$i" ]; then cat "$i"; else echo "$i"; fi; done | sha256sum)"
    systemctl enable --quiet "$unit"
    if systemctl is-active --quiet "$unit" && [ "$(cat "$mark" 2>/dev/null)" = "$sum" ]; then
        return
    fi
    systemctl restart "$unit"
    mkdir -p /var/lib/adsb-fleet
    echo "$sum" >"$mark"
    log "$unit started with the current config"
}

apply_sites() {
    # Everything derived from sites.d/ is regenerated here, so adding a site
    # is: drop the env file, re-run this script.
    export ADSB_FLEET_LIB=/usr/local/lib/adsb-fleet-lib.sh
    # shellcheck source=/dev/null
    source "$ADSB_FLEET_LIB"

    if ! ls "$CONFIG_DIR/sites.d/"*.env >/dev/null 2>&1; then
        log "WARNING: no sites defined in $CONFIG_DIR/sites.d — skipping site setup"
        return
    fi

    # Regenerate the tunnel forwards; only restart ssh-master (brief feed
    # interruption) when they actually changed.
    local dropin=/etc/systemd/system/ssh-master.service.d/forwards.conf
    local tmp
    tmp="$(mktemp)"
    /usr/local/bin/gen-ssh-master.sh "$tmp"
    if ! cmp -s "$tmp" "$dropin" 2>/dev/null; then
        mkdir -p "$(dirname "$dropin")"
        install -m 644 "$tmp" "$dropin"
        systemctl daemon-reload
        systemctl restart ssh-master
        log "forwards changed — ssh-master restarted"
    fi
    rm -f "$tmp"
    systemctl enable ssh-master

    # One-time migration off the pre-fleet single-site unit.
    if [ -f /etc/systemd/system/ssh-forward.service ]; then
        systemctl disable --now ssh-forward.service 2>/dev/null || true
        rm -f /etc/systemd/system/ssh-forward.service
        systemctl daemon-reload
        log "migrated: legacy ssh-forward.service removed (ssh-forward@ replaces it)"
    fi

    # Enable/start the per-site instances.
    local f feeds wanted_forward=" " wanted_ingest=" "
    local bin=/usr/local/bin units=/etc/systemd/system
    while IFS= read -r f; do
        [ -n "$f" ] || continue
        load_site_env "$f"
        if [ "$SITE_DIRECT_CONNECT" = "true" ]; then
            log "site $SITE_ID: direct connect — no ssh-forward@ instance"
        else
            apply_unit "ssh-forward@$SITE_ID.service" "$f" "$ADSB_FLEET_LIB" \
                "$bin/ssh_forward.sh" "$bin/adsb_batcher.py" "$units/ssh-forward@.service"
            wanted_forward+="$SITE_ID "
        fi
        if [ "$SITE_INDEX" -ne 0 ]; then
            # A first feeds.env moves the listeners from loopback to where
            # the feed containers can reach them.
            feeds="feeds off"
            [ ! -e "$CONFIG_DIR/feeds/$SITE_ID/feeds.env" ] || feeds="feeds on"
            apply_unit "readsb-ingest@$SITE_ID.service" "$f" "$ADSB_FLEET_LIB" \
                "$bin/readsb_ingest.sh" "$units/readsb-ingest@.service" "$feeds"
            rm -f "/var/lib/adsb-fleet/$SITE_ID.bind"    # replaced by the .sha256 file
            wanted_ingest+="$SITE_ID "
        fi
    done < <(site_env_files)

    # Retire instances whose site file is gone (or whose topology changed).
    local link inst
    for link in /etc/systemd/system/multi-user.target.wants/ssh-forward@*.service \
                /etc/systemd/system/multi-user.target.wants/readsb-ingest@*.service; do
        [ -e "$link" ] || continue
        inst="${link##*@}"
        inst="${inst%.service}"
        case "$link" in
            *ssh-forward@*) case "$wanted_forward" in *" $inst "*) continue ;; esac ;;
            *readsb-ingest@*) case "$wanted_ingest" in *" $inst "*) continue ;; esac ;;
        esac
        log "retiring ${link##*/} (no longer in sites.d)"
        systemctl disable --now "${link##*/}" || true
    done
}

configure_home() {
    # Home's radio lives on its own node; the hub's main readsb is net-only and
    # pulls it. Only RECEIVER_OPTIONS changes, so location, ports and JSON
    # settings already in /etc/default/readsb survive.
    [ -r "$CONFIG_DIR/sites.d/home.env" ] || return 0
    load_site_env home
    case "$NODE_HOST" in
        '' | localhost | 127.0.0.1) log "home: NODE_HOST is not a node, leaving readsb alone"; return ;;
    esac
    local f=/etc/default/readsb want
    want="RECEIVER_OPTIONS=\"--net-only --net-connector $NODE_HOST,30005,beast_in\""
    grep -q '^RECEIVER_OPTIONS=' "$f" || { log "$f has no RECEIVER_OPTIONS line"; exit 1; }
    if ! grep -qxF "$want" "$f"; then
        [ -e "$f.pre-node" ] || cp -p "$f" "$f.pre-node"
        sed -i "s|^RECEIVER_OPTIONS=.*|$want|" "$f"
        rm -f /etc/systemd/system/readsb.service.d/10-usbip-order.conf
        systemctl daemon-reload
        systemctl restart readsb
        log "home: readsb now pulls $NODE_HOST:30005 (old config: $f.pre-node)"
    fi
    # The USB/IP stack (kept in attic/usbip) has no job once home is a node.
    local u
    for u in usbip-watchdog usbip-rtlsdr; do
        [ -e "/etc/systemd/system/$u.service" ] || continue
        systemctl disable --now "$u.service" || true
        rm -f "/etc/systemd/system/$u.service"
        log "retired $u.service"
    done
    rm -f /usr/local/sbin/usbip-watchdog /usr/local/sbin/usbip-attach-rtlsdr
    # Radio metrics come from the node: http://HUB/node-home/stats.prom
    rm -f /etc/cron.d/adsb-node-stats    # was a root cron job
    systemctl enable --now adsb-node-stats.timer
    if [ -d /etc/lighttpd/conf-enabled ]; then
        echo 'alias.url += ( "/node-home/" => "/run/adsb-node-stats/" )' \
            >/etc/lighttpd/conf-available/90-adsb-node-stats.conf
        ln -sfn ../conf-available/90-adsb-node-stats.conf \
            /etc/lighttpd/conf-enabled/90-adsb-node-stats.conf
        lighttpd -tt -f /etc/lighttpd/lighttpd.conf && systemctl reload-or-restart lighttpd
    fi
    systemctl daemon-reload
}

apply_site_webs() {
    # A map of its own for every remote site with SITE_WEB_REMOTE_PORT.
    local f unit wanted=" " conf=/etc/lighttpd/conf-available/97-adsb-site-web.conf
    [ -d /etc/lighttpd/conf-enabled ] || return 0
    while IFS= read -r f; do
        [ -n "$f" ] || continue
        load_site_env "$f"
        [ -n "$SITE_WEB_REMOTE_PORT" ] || continue
        wanted+="tar1090-site@$SITE_ID.service "
        systemctl enable --now "tar1090-site@$SITE_ID.service"
        log "site $SITE_ID: map on 127.0.0.1:$SITE_WEB_PORT, port $SITE_WEB_REMOTE_PORT on the aggregation server"
    done < <(site_env_files)
    for f in /etc/systemd/system/multi-user.target.wants/tar1090-site@*.service; do
        [ -e "$f" ] || continue
        unit="${f##*/}"
        case "$wanted" in *" $unit "*) continue ;; esac
        log "retiring $unit"
        systemctl disable --now "$unit" || true
    done
    /usr/local/bin/gen-site-web.sh >"$conf.new"
    if cmp -s "$conf.new" "$conf"; then
        rm -f "$conf.new"
        return 0
    fi
    mv "$conf.new" "$conf"
    ln -sfn "../conf-available/${conf##*/}" "/etc/lighttpd/conf-enabled/${conf##*/}"
    if lighttpd -tt -f /etc/lighttpd/lighttpd.conf; then
        systemctl restart lighttpd    # a reload does not open new ports
    else
        rm -f "/etc/lighttpd/conf-enabled/${conf##*/}" "$conf"
        log "WARNING: lighttpd refused the site maps, left them out"
    fi
}

apply_open_feeds() {
    # Networks that need no account: SITE_FEEDS in the site file.
    local f id mlat unit wanted=" " sum mark
    mkdir -p /var/lib/adsb-fleet
    while IFS= read -r f; do
        [ -n "$f" ] || continue
        load_site_env "$f"
        [ -n "$SITE_FEEDS" ] || continue
        wanted+="readsb-feed@$SITE_ID.service "
        while IFS='|' read -r id _ _ _ mlat _; do
            if [ "$mlat" != - ] && [ -x "$MLAT_CLIENT" ]; then
                wanted+="adsb-mlat@$SITE_ID:$id.service "
            fi
        done < <(site_feeds)
        # Restart only when something this site's feeders read has changed.
        sum="$(cat "$f" "$CONFIG_DIR/aggregators.conf" "$ADSB_FLEET_LIB" \
            /usr/local/bin/readsb_feed.sh /usr/local/bin/mlat_feed.sh \
            /etc/systemd/system/readsb-feed@.service /etc/systemd/system/adsb-mlat@.service | sha256sum)"
        mark="/var/lib/adsb-fleet/$SITE_ID.feeds"
        for unit in $wanted; do
            case "$unit" in "readsb-feed@$SITE_ID.service" | "adsb-mlat@$SITE_ID:"*) ;; *) continue ;; esac
            systemctl enable --quiet "$unit"
            if [ "$(cat "$mark" 2>/dev/null)" = "$sum" ]; then
                systemctl start "$unit"
            else
                systemctl restart "$unit"
            fi
        done
        echo "$sum" >"$mark"
        log "site $SITE_ID: feeding $(site_feeds | wc -l) networks"
    done < <(site_env_files)
    for f in /etc/systemd/system/multi-user.target.wants/{readsb-feed,adsb-mlat}@*.service; do
        [ -e "$f" ] || continue
        unit="${f##*/}"
        case "$wanted" in *" $unit "*) continue ;; esac
        log "retiring $unit"
        systemctl disable --now "$unit" || true
    done
}

apply_feeds() {
    # Per-site aggregator feed containers. A site's feeds/<site>/feeds.env
    # turns them on; docker is only installed once some site wants feeds.
    local fdir="$CONFIG_DIR/feeds" envf site wanted=" "

    if ! ls "$fdir"/*/feeds.env >/dev/null 2>&1; then
        log "no feeds.env anywhere — no aggregator feed containers wanted"
        # Go on if docker is here: the last site's containers may still be feeding.
        command -v docker >/dev/null 2>&1 || return 0
    fi

    if ! command -v docker >/dev/null 2>&1; then
        log "installing docker (get.docker.com)"
        curl -fsSL https://get.docker.com | sh
    fi
    systemctl enable --now docker
    # The status page may not use the docker socket: list the names for it.
    echo '* * * * * root mkdir -p -m 755 /run/adsb-docker && docker ps --format "{{.Names}}" >/run/adsb-docker/names && chmod 644 /run/adsb-docker/names' \
        >/etc/cron.d/adsb-docker-names

    for envf in "$fdir"/*/feeds.env; do
        [ -e "$envf" ] || continue
        site="$(basename "$(dirname "$envf")")"
        if [ ! -r "$CONFIG_DIR/sites.d/$site.env" ]; then
            log "WARNING: $envf has no matching sites.d/$site.env — skipping"
            continue
        fi
        /usr/local/bin/gen-feeds.sh "$site"
        docker compose -f "$fdir/$site/docker-compose.yml" -p "feeds-$site" \
            up -d --remove-orphans --quiet-pull
        wanted+="$site "
        log "site $site: feed containers up"
    done

    # Retire containers for sites whose feeds.env (or site file) is gone.
    local name lsite
    while IFS=$'\t' read -r name lsite; do
        [ -n "$lsite" ] || continue
        case "$wanted" in *" $lsite "*) continue ;; esac
        log "retiring feed container $name (site $lsite no longer feeds)"
        docker rm -f "$name" >/dev/null
    done < <(docker ps -a --filter label=adsb-fleet-site \
        --format $'{{.Names}}\t{{.Label "adsb-fleet-site"}}' 2>/dev/null || true)
}

install_files
setup_config
setup_tailscale
# shellcheck source=/dev/null
source /usr/local/lib/adsb-fleet-lib.sh
apply_node_hosts
configure_home
apply_sites
apply_site_webs
apply_open_feeds
apply_feeds
# seen.json moved: the old directory also holds files that root writes.
if [ -f /var/lib/adsb-fleet/seen.json ] && [ ! -e /var/lib/adsb-status/seen.json ]; then
    install -d -m 755 -o adsb-status -g adsb-status /var/lib/adsb-status
    install -m 644 -o adsb-status -g adsb-status /var/lib/adsb-fleet/seen.json /var/lib/adsb-status/seen.json
fi
systemctl enable adsb-status.service
systemctl restart adsb-status.service
if [ -d /var/lib/prometheus/node-exporter ]; then
    # Per-site metrics for the fleet dashboard (node-exporter textfile).
    install -m 755 "$HUB_DIR/scripts/fleet-metrics.py" /usr/local/bin/adsb-fleet-metrics
    rm -f /etc/cron.d/adsb-fleet-metrics    # was a root cron job
    ln -sfn /var/lib/adsb-metrics/adsb_fleet.prom /var/lib/prometheus/node-exporter/adsb_fleet.prom
    systemctl enable --now adsb-fleet-metrics.timer
    systemctl start adsb-fleet-metrics.service || log "first metrics run failed, the timer retries"
fi
log "done"
