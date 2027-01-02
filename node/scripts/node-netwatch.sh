#!/usr/bin/env bash
# Reboot a node that has lost its network, every minute from cron.
#
# The Pi's Wi-Fi chip can hang so that only a reboot brings it back (seen on a
# Pi with the same brcmfmac driver: no network for a day, everything else fine).
# The hardware watchdog does not notice. Nobody is there to pull the plug.
#
# Half an hour without an answer from the router or the internet: reboot. If
# that did not help, the fault is probably not ours: again only every 6 hours.
set -u
FIRST="${FIRST:-30}"
AGAIN="${AGAIN:-360}"
ROUTES="${NETWATCH_ROUTES:-/proc/net/route}"
RUN="${NETWATCH_RUN:-/run/adsb-netwatch}"               # minutes offline, gone after a boot
STATE="${NETWATCH_STATE:-/var/lib/adsb-node}/netwatch"  # there from a reboot until the network is back

online() {
    local gw
    # Not "ip route": with the chip hung it waits for a kernel lock that is never released.
    gw=$(awk '$2 == "00000000" {print $3; exit}' "$ROUTES")
    [ -z "$gw" ] || gw=$((16#${gw:6:2})).$((16#${gw:4:2})).$((16#${gw:2:2})).$((16#${gw:0:2}))    # the kernel writes it backwards
    # Some guest networks answer no ping at all, so ask the web as well.
    { [ -n "$gw" ] && ping -q -c 2 -W 3 "$gw"; } >/dev/null 2>&1 ||
        ping -q -c 2 -W 3 1.1.1.1 >/dev/null 2>&1 ||
        curl -s -m 10 -o /dev/null https://controlplane.tailscale.com/
}

# A command stuck in the kernel cannot be killed, so the check runs beside this
# script: no answer in time is a no.
# The answer is named after this run, so that a late one does not count for the next.
check_online() {
    rm -f "$RUN.online".*
    (online && touch "$RUN.online.$$") </dev/null >/dev/null 2>&1 &
    local probe=$!
    for _ in $(seq 40); do
        kill -0 "$probe" 2>/dev/null || break
        sleep 1
    done
    [ -e "$RUN.online.$$" ]
}

if check_online; then
    if [ -e "$STATE" ]; then
        logger -t adsb-netwatch "the network is back after a reboot"
    fi
    rm -f "$RUN" "$STATE"
    exit 0
fi
n=$(($(cat "$RUN" 2>/dev/null || echo 0) + 1))
echo "$n" >"$RUN"
limit="$FIRST"
[ ! -e "$STATE" ] || limit="$AGAIN"
if [ "$n" -ge "$limit" ]; then
    mkdir -p "$(dirname "$STATE")"
    # Without the file the long limit would never apply: a card that cannot be
    # written gets only the long one.
    touch "$STATE" || [ "$n" -ge "$AGAIN" ] || exit 1
    logger -t adsb-netwatch "no network for $n minutes: rebooting"
    sync
    systemctl reboot --force    # services hung with the chip take half an hour to stop
fi
