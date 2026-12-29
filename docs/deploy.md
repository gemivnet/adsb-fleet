# Deploy a site, start to finish

One page from an empty desk to a green row on the status page. Each step links to the detail.

You need a working [hub](../hub/README.md) and the [Tailscale access rules](tailscale-acl.md) in place. That is done once, not per site.

## 1. Order and print

Order the [bill of materials](../case/README.md#bill-of-materials-per-unit). When the parts arrive, [measure them](../case/README.md#measure-first), then print the three case parts.

## 2. Ask the host

- Exact WiFi name and password, and that it works on 2.4 GHz.
- Where the antennas will be: latitude, longitude, and height above sea level in metres.

## 3. Create the site

In the hub's checkout of this repository:

```sh
./fleet new
```

It asks for the name, position, bands, WiFi and a one-off Tailscale key, and writes two private files: `nodes/<site>.env` for the Pi and `sites.d/<site>.env` for the hub. It picks the next site number and a new UUID, so the two always match.

Make the key in the Tailscale admin console: tag `tag:adsb-node`, not reusable, not ephemeral, pre-approved if you use device approval.

## 4. Make the card

On Linux, with `sudo` and about 4 GB free:

```sh
./fleet card <site>
```

This downloads Raspberry Pi OS, checks it, and builds `build/adsb-<site>.img`. Flash that with Raspberry Pi Imager and answer no when it offers its own settings. Then delete the image: it holds the WiFi password and the key.

## 5. First boot

The Pi knows only the WiFi you entered for the site. On the bench, give a 2.4 GHz phone hotspot or a guest network exactly that name and password, then boot. The Pi installs itself and joins your tailnet as `adsb-<site>`. Tailscale comes up early, so you can log in and watch:

```sh
ssh adsb-<site>
journalctl -fu adsb-firstboot
```

## 6. Sticks and case

[Give each stick its serial](../node/README.md#3-give-each-stick-a-serial), then [assemble the box](../case/README.md#assembly).

## 7. Connect it to the hub

On the hub:

```sh
sudo hub/install.sh
check-node.sh <site>
```

For the aggregators, add the site's keys as in the [feeds guide](../hub/ingest/feeds/README.md) and run `sudo hub/install.sh` again.

## 8. Prove it, then ship it

Work through the [pre-ship checklist](shipping-checklist.md). Leave the closed box running overnight, and rehearse the move: restart it on a 2.4 GHz phone hotspot with the host's exact network name and password, and see the unit rejoin the tailnet. That proves the unit works on a strange network. It cannot prove the host gave you the right password, so confirm that with them. Pack the box, supply, both antennas, and a card for the host: antennas on first, matching the marks, then power.

When it is plugged in at the other end, its row on the status page turns green.
