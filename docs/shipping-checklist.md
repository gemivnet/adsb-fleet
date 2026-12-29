# Pre-ship bench checklist

The short form of the [provisioning runbook](../node/README.md). Tick every box before the unit is packed. One list per unit; keep the filled-in copy with the site's records, not in this repository.

Site: ________  Date: ________  Pi serial: ________

**Build**, one of these two:

- [ ] Self-installing card: `./fleet new` and `./fleet card <site>` run, Pi booted on a hotspot or guest network with the site's WiFi name and password, `journalctl -fu adsb-firstboot` finished without errors. The image file deleted or locked away (it holds the Tailscale key).
- [ ] Manual: Pi OS Lite 64-bit flashed (hostname `adsb-<site>`, SSH on, strong password, bench WiFi in the imager), repository cloned, `site.env` filled in, `sudo node/install.sh` finished without errors.

**Check**

- [ ] `site.env` has the surveyed latitude, longitude and altitude of the install location, not the bench.
- [ ] Sticks given serials one at a time (`serialize-sdrs.sh 1090` and `978`), checked after re-plugging, and labelled. Or their existing serials set in `site.env`.
- [ ] tar1090 on `:8504` shows 1090 MHz traffic. On a dual-band node, `timeout 30 bash -c 'cat </dev/tcp/127.0.0.1/30978'` prints 978 MHz messages (tar1090 on the node does not show them).
- [ ] `sudo node/scripts/node-health.sh` (under `/opt/adsb-fleet` on a card-built node) shows every service active.
- [ ] Destination WiFi set up with the host's exact network name and password, confirmed visible on 2.4 GHz. The closed box has no ethernet to fall back on.

**Dual-band bench test** (two sticks only; not yet done on any unit)

Leave the unit running overnight with both antennas, in the case it will ship in, then check:

- [ ] Dropped samples on 1090: `curl -s http://127.0.0.1:8504/data/stats.prom | grep dropped` stays at zero.
- [ ] 978: `journalctl -u dump978-fa` shows no errors or restarts. The journal is kept in RAM, so read it before a reboot.
- [ ] Temperature: `grep temperature /run/readsb/node.prom`. Record it: ________ C.
- [ ] Low voltage: `grep undervoltage /run/readsb/node.prom` shows 0, and `dmesg | grep -i voltage` is empty (use `sudo`).
- [ ] Load: `grep load1 /run/readsb/node.prom`. Record it: ________.

**Register and rehearse**

- [ ] Node visible on the tailnet as `adsb-<site>`.
- [ ] Site added to the hub's `sites.d/`; aggregator keys registered and in `hub/ingest/feeds/<site>/feeds.env` (FR24 key, claimed FlightAware feeder ID with the location set on their site; ADS-B Exchange needs none).
- [ ] `sudo hub/install.sh` run, `check-node.sh <site>` passes, feed containers up with clean logs.
- [ ] Foreign-network rehearsal: no cable, rebooted on a 2.4 GHz phone hotspot given the host's exact network name and password, rejoined the tailnet by itself, `check-node.sh <site>` passes again.

**Ship**

- [ ] Packed with power supply, antennas, labelled sticks and the host's instruction card.
- [ ] Aggregation server owner told about the new site.
- [ ] After it is plugged in at the destination: status page row is green.
