# Feeder node: provisioning runbook

How to build one feeder Pi on the bench, start to finish. Do not put a unit in a box until it has passed step 7. The short list to tick off is [docs/shipping-checklist.md](../docs/shipping-checklist.md).

Hardware per unit: Raspberry Pi 3B+ or Pi 4, a good SD card, a power supply, one RTL-SDR stick for 1090 MHz (two for 1090 and 978 MHz), with filters and antennas to suit.

> Dual-band nodes have not run on real hardware yet. See [the known problems](../README.md#status) before you build one.

Commands below start at the top of a clone of this repository.

## 0. A card that installs itself

This is the quickest route. It replaces steps 1, 2 and 4, and step 5 if you set the WiFi in `site.env`.

```sh
cp node/site.env.example node/site.env
$EDITOR node/site.env                # see step 2
sudo node/make-card.sh raspios-lite.img node/site.env authorized_keys
```

`make-card.sh` changes only the boot partition of the image, in place. It needs:

- a Linux machine with `losetup` (and `python3` if you set WiFi);
- an uncompressed Raspberry Pi OS Lite 64-bit image that uses cloud-init (it stops if the image has no `user-data`);
- a file of SSH public keys. Only lines starting `ssh-` or `ecdsa-` are used.

The card gets a user (`george` unless you set it, as in `sudo NODE_USER=pi node/make-card.sh ...`) with key-only login and passwordless sudo, the hostname `adsb-<site>`, this repository's node files and `site.env`.

The finished image holds the site's Tailscale key and WiFi password. Use a one-off key and keep the file private.

Flash the image and boot on ethernet. The Pi runs `install.sh` by itself and retries every minute until it succeeds. Watch it with:

```sh
journalctl -fu adsb-firstboot
```

After the first success the Tailscale key is removed from the Pi's copy of `site.env`, which lives at `/etc/adsb-node/site.env`. The code is in `/opt/adsb-vm-config`. That copy is not a git checkout.

Then do step 3.

On a dual-band node, first boot is expected to stop at `dump978-fa` (see step 4). That comes before the Tailscale step, so the node will not appear on your tailnet. Log in over the LAN with your SSH key to fix it.

## 1. Flash and boot (manual route)

Flash **Raspberry Pi OS Lite 64-bit** with Raspberry Pi Imager. Set the hostname to `adsb-<site>`, enable SSH, set a strong password and do not configure WiFi yet. Boot on bench ethernet and log in over SSH.

## 2. Clone and configure

```sh
sudo apt-get update && sudo apt-get install -y git
```

Clone this repository as shown in the [main README](../README.md#quick-start-a-node), then:

```sh
cp node/site.env.example node/site.env
$EDITOR node/site.env
```

| Setting | Notes |
|---|---|
| `SITE_ID`, `SITE_NAME` | `SITE_ID` is lower case letters, digits and hyphens, and must match the hub's `sites.d` entry |
| `SITE_LAT`, `SITE_LON`, `SITE_ALT_M` | Surveyed position of the antenna where it will be installed, not your bench. Altitude in metres |
| `SITE_TIMEZONE` | Optional, default UTC |
| `SITE_DUAL_BAND` | `true` for two sticks |
| `GAIN_978` | A number. Record the value you settle on |
| `SDR_1090_SERIAL`, `SDR_978_SERIAL` | Optional. Only if you keep a stick's existing serial |
| `WIFI_SSID`, `WIFI_PSK`, `WIFI_COUNTRY` | Used by `make-card.sh` only |
| `TS_AUTHKEY` | A tagged (`tag:adsb-node`), non-ephemeral, pre-authorised Tailscale key |

Once a tagged node has joined, it does not key-expire. The auth key itself does expire, so join the unit on the bench, soon after you make the key.

## 3. Give each stick a serial

Sticks are chosen by serial number, never by USB order. The fleet convention is `00001090` for the 1090 MHz stick and `00000978` for the 978 MHz stick.

With **only the 1090 stick** plugged in:

```sh
sudo node/scripts/serialize-sdrs.sh 1090
```

Unplug it and plug it back in, then check that `rtl_eeprom` shows `00001090`. Repeat with **only the 978 stick**: `sudo node/scripts/serialize-sdrs.sh 978`. Label both sticks.

On a card-built node the script is at `/opt/adsb-vm-config/node/scripts/serialize-sdrs.sh`.

The script stops the decoders, so start them again afterwards: `sudo systemctl restart readsb`, plus `dump978-fa` on a dual-band node.

The script only recognises USB ID `0bda:2832`. For a stick that shows as `0bda:2838` in `lsusb`, or one you would rather not rewrite, set `SDR_1090_SERIAL` or `SDR_978_SERIAL` to its current serial in `site.env` and run `install.sh` again.

## 4. Install

```sh
sudo node/install.sh
```

This installs:

- readsb, tar1090 and graphs1090 (and `dump978-fa` on a dual-band node);
- an nftables firewall: ports 30005, 30978 and 8504 are open to the tailnet and localhost only, ssh is open;
- Tailscale, joined as `adsb-<site>` with `tag:adsb-node` and Tailscale SSH;
- security-only automatic updates, with no automatic reboot;
- a journal kept in RAM, WiFi power saving off, and the [health metrics](../docs/metrics.md) cron job.

Running it again applies changes to `site.env`. It does not upgrade readsb, tar1090 or graphs1090 once they are installed.

Check that tar1090 at `http://<node-tailnet-name>:8504` shows local traffic. The firewall blocks it from the LAN. It shows 1090 MHz only. To see 978 MHz messages arrive, run this on the node:

```sh
timeout 30 bash -c 'cat </dev/tcp/127.0.0.1/30978'
```

On a dual-band node, `dump978-fa` comes from FlightAware's package repository, which `install.sh` does not add. See [FlightAware's install page](https://www.flightaware.com/adsb/piaware/install). This has not been tried.

## 5. Set up the destination WiFi

Get the exact network name and password from the host beforehand, and confirm the network is visible on 2.4 GHz. Leave ethernet configured as the fallback.

```sh
sudo nmcli connection add type wifi ifname wlan0 con-name site-wifi \
    ssid "<SSID>" wifi-sec.key-mgmt wpa-psk wifi-sec.psk "<PSK>" \
    connection.autoconnect yes
```

## 6. Register the site on the hub and with the aggregators

The node must already show in `tailscale status` as `adsb-<site>`. On the **hub**:

1. Add `sites.d/<site>.env`, starting from [an example](../sites.d/): same `SITE_ID` and coordinates, the next free `SITE_INDEX`, the node's full tailnet name in `NODE_HOST`, and a new `SITE_UUID` from `uuidgen`.
2. Register the site with each aggregator and fill in `hub/ingest/feeds/<site>/feeds.env`. See [the feeds guide](../hub/ingest/feeds/README.md).
3. Run `sudo hub/install.sh`, then:

```sh
check-node.sh <site>
docker ps    # feeds.<site>.* containers are up
```

You want every port open, a message rate above zero and feed container logs that show they are connected. You can add aggregator keys later; see the feeds guide.

## 7. Rehearse on a foreign network

Reboot the Pi on an isolated network or a phone hotspot, with no bench ethernet. It must rejoin the tailnet by itself and pass `check-node.sh <site>` again. This is what catches typos in the WiFi settings, 5 GHz-only assumptions and firewall surprises.

## 8. Ship and record

Box it with the power supply, antennas, labelled sticks and a card for the host that says to plug it in. When it comes up at its destination, run `check-node.sh <site>` once more and check that its row on the status page is green.

## Upgrades and repairs

Nodes run no custom services after install apart from the first-boot unit on card-built ones. readsb, `dump978-fa` and Tailscale are the vendors' units, configured through files in `/etc/default` that `install.sh` writes.

On a manually built node, over Tailscale SSH:

```sh
git pull && sudo node/install.sh
```

A card-built node has no git checkout. Clone the repository on it, then point the installer at the settings already there:

```sh
sudo NODE_SITE_ENV=/etc/adsb-node/site.env node/install.sh
```

The [Tailscale access rules](../docs/tailscale-acl.md) give nodes no outbound rights on the tailnet. The hub pulls from them.
