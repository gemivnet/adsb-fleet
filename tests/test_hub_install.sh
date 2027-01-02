#!/usr/bin/env bash
# hub/install.sh in a throwaway root container, with systemctl, docker and tailscale replaced by stand-ins:
#   docker run --rm -v "$PWD:/repo:ro" debian:trixie-slim bash /repo/tests/test_hub_install.sh
set -euo pipefail
[ -f /.dockerenv ] || { echo "run this in a container: it writes to /etc and /usr/local" >&2; exit 1; }
mkdir /tmp/repo && cd /tmp/repo
# never the real config of the checkout
tar -C "$(dirname "${BASH_SOURCE[0]}")/.." --exclude=.git --exclude=.venv --exclude='*/hub.env' \
    --exclude='sites.d/*.env' --exclude=feeds.env -cf - . | tar -xf -
export CALLS=/tmp/calls
# is-active says yes for every unit that was started before
cat >/usr/local/bin/systemctl <<'S'
#!/bin/bash
echo "systemctl $*" >>"$CALLS"
u="${*: -1}"
case "$1" in
    is-active) [ -e "/tmp/active-$u" ] ;;
    restart) touch "/tmp/active-$u" ;;
    enable) [ "$2" != --now ] || touch "/tmp/active-$u" ;;
esac
S
# shellcheck disable=SC2016  # the stand-in expands them
printf '#!/bin/bash\necho "docker $*" >>"$CALLS"\n[ "$1" != ps ] || cat /tmp/containers\n' >/usr/local/bin/docker
printf '#!/bin/sh\nexit 0\n' | tee /usr/local/bin/tailscale >/usr/local/bin/systemd-sysusers
chmod +x /usr/local/bin/*
groupadd -f adsb-fleet; groupadd -f adsb-status
mkdir -p /etc/cron.d
echo 'RECEIVER_OPTIONS=""' >/etc/default/readsb
sed 's/^TS_AUTHKEY.*//' hub.env.example >hub.env
cp sites.d/home.env.example sites.d/home.env
cp sites.d/remote.env.example sites.d/hangar.env
: >/tmp/containers

fail=0
run() { : >"$CALLS"; bash hub/install.sh >/tmp/out 2>&1 || { cat /tmp/out; exit 1; }; }
want() { if grep -qF -- "$2" "$CALLS"; then echo "ok   $1"; else echo "FAIL $1"; fail=1; fi; }
deny() { if grep -qF -- "$2" "$CALLS"; then echo "FAIL $1"; fail=1; else echo "ok   $1"; fi; }

run
want "a new site's ingest is started" "restart readsb-ingest@hangar.service"
run
deny "nothing changed: the ingest stays up" "restart readsb-ingest@"
deny "and so does the forwarder" "restart ssh-forward@"
sed -i 's/^SITE_LAT=.*/SITE_LAT=39.2/' sites.d/hangar.env; run
want "a site edit restarts its ingest" "restart readsb-ingest@hangar.service"
deny "and leaves the other site alone" "restart ssh-forward@home.service"
echo "# new version" >>hub/scripts/adsb_batcher.py; run
want "a new batcher restarts the forwarder" "restart ssh-forward@home.service"
deny "and leaves the ingest alone" "restart readsb-ingest@"
mkdir -p hub/ingest/feeds/hangar; echo FR24_KEY=x >hub/ingest/feeds/hangar/feeds.env; run
want "feeds.env restarts the ingest, which must bind for the containers" "restart readsb-ingest@hangar.service"
want "and starts the containers" "docker compose"
printf 'feeds.hangar.fr24\thangar\n' >/tmp/containers; rm hub/ingest/feeds/hangar/feeds.env; run
want "removing the last feeds.env removes its containers" "docker rm -f feeds.hangar.fr24"
exit "$fail"
