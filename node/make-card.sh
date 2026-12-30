#!/usr/bin/env bash
# Customise a Raspberry Pi OS Lite (cloud-init) image so a node installs itself
# on first boot: user, SSH keys, this repo, site.env, then node/install.sh.
#
#   sudo make-card.sh IMAGE.img SITE_ENV AUTHORIZED_KEYS
#
# Edits only the image's boot partition, in place. The image then holds the
# site's Tailscale key, so use a one-off key and keep the file private.
set -euo pipefail
[ "$#" -eq 3 ] || { echo "usage: $(basename "$0") IMAGE SITE_ENV AUTHORIZED_KEYS" >&2; exit 64; }
[ "$(id -u)" -eq 0 ] || { echo "must run as root" >&2; exit 1; }
IMAGE="$1" SITE_ENV="$2" KEYS="$3"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
NODE_USER="${NODE_USER:-${SUDO_USER:-adsb}}"
# shellcheck source=/dev/null
SITE_ID="$(source "$SITE_ENV" && echo "$SITE_ID")"
[ -n "$SITE_ID" ]

mnt="$(mktemp -d)"
loop="$(losetup -Pf --show "$IMAGE")"
trap 'umount "$mnt" 2>/dev/null || true; losetup -d "$loop"; rmdir "$mnt"' EXIT
udevadm settle
mount "${loop}p1" "$mnt"
[ -f "$mnt/user-data" ] || { echo "no user-data: not a cloud-init image" >&2; exit 1; }

b64() { base64 -w0; }
tarball="$(tar -C "$REPO_DIR" --exclude='*.env' --exclude=__pycache__ --exclude=docs/images --owner=0 --group=0 \
    -cz README.md node docs | b64)"
{
    cat <<EOF
#cloud-config
hostname: adsb-$SITE_ID
manage_etc_hosts: true
ssh_pwauth: false
users:
  - name: $NODE_USER
    groups: [adm, sudo, plugdev, systemd-journal]
    shell: /bin/bash
    lock_passwd: true
    sudo: "ALL=(ALL) NOPASSWD:ALL"
    ssh_authorized_keys:
EOF
    grep -E '^(ssh|ecdsa)-' "$KEYS" | sed 's/.*/      - "&"/'
    cat <<EOF
write_files:
  - path: /opt/adsb-node.tar.gz
    encoding: b64
    permissions: "0644"
    content: $tarball
  - path: /etc/adsb-node/site.env
    encoding: b64
    permissions: "0600"
    content: $(b64 <"$SITE_ENV")
  - path: /usr/local/sbin/adsb-firstboot
    encoding: b64
    permissions: "0755"
    content: $(b64 <"$REPO_DIR/node/firstboot/adsb-firstboot")
  - path: /etc/systemd/system/adsb-firstboot.service
    encoding: b64
    permissions: "0644"
    content: $(b64 <"$REPO_DIR/node/firstboot/adsb-firstboot.service")
runcmd:
  - [systemctl, daemon-reload]
  - [systemctl, enable, --now, ssh]
  - [systemctl, enable, adsb-firstboot.service]
  - [systemctl, start, --no-block, adsb-firstboot.service]
EOF
} >"$mnt/user-data"
sed -i "s/^instance_id:.*/instance_id: adsb-$SITE_ID-$(date +%s)/" "$mnt/meta-data"
cat >"$mnt/network-config" <<'EOF'
network:
  version: 2
  ethernets:
    eth0:
      dhcp4: true
      optional: true
EOF
# WiFi from site.env (WIFI_SSID / WIFI_PSK, and a second network or another
# spelling of the first in WIFI_SSID_2 / WIFI_PSK_2); json.dumps output is valid YAML.
(
    # shellcheck source=/dev/null
    source "$SITE_ENV"
    [ -n "${WIFI_SSID:-}" ] || exit 0
    : "${WIFI_PSK:?WIFI_SSID set without WIFI_PSK}" "${WIFI_SSID_2:=}" "${WIFI_PSK_2:=$WIFI_PSK}" "${WIFI_COUNTRY:=US}"
    export WIFI_SSID WIFI_PSK WIFI_SSID_2 WIFI_PSK_2 WIFI_COUNTRY
    python3 -c '
import json, os
e = os.environ
print("  wifis:\n    wlan0:\n      dhcp4: true\n      optional: true")
print("      regulatory-domain: " + json.dumps(e["WIFI_COUNTRY"]))
print("      access-points:")
for n in ("", "_2"):
    if e["WIFI_SSID" + n]:
        print("        %s:\n          password: %s"
              % (json.dumps(e["WIFI_SSID" + n]), json.dumps(e["WIFI_PSK" + n])))' \
        >>"$mnt/network-config"
)
grep -q '^gpu_mem=' "$mnt/config.txt" || printf '\n[all]\ngpu_mem=16\n' >>"$mnt/config.txt"
sync
echo "image ready: adsb-$SITE_ID"
