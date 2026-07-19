# Pre-ship bench checklist

Condensed from the full runbook in [node/README.md](../node/README.md).
Every box ticked before the unit goes in a box. One list per unit; keep the
filled-in copy with the site's records.

Site: ________  Date: ________  Pi serial: ________

- [ ] 1. Pi OS Lite 64-bit flashed; hostname `adsb-<site>`; ssh enabled;
      strong password; **no WiFi configured in the imager**; boots on bench
      ethernet.
- [ ] 2. Repo cloned; `site.env` filled: SITE_ID, SITE_NAME, **surveyed**
      lat/lon/alt of the install location, SITE_DUAL_BAND, GAIN_978,
      fresh tagged non-ephemeral TS_AUTHKEY.
- [ ] 3. Sticks serialized one at a time (`serialize-sdrs.sh 1090` → 00001090,
      `978` → 00000978), verified after re-plug, physically labeled.
- [ ] 4. `sudo ./install.sh` clean; tar1090 on `:8080` shows traffic on both
      bands (or 1090 with test antenna); `scripts/node-health.sh` all green.
- [ ] 5. Destination WiFi pre-staged via nmcli with the host's exact SSID/PSK;
      network confirmed 2.4 GHz-visible; ethernet profile still present.
- [ ] 6. Node visible on tailnet as `adsb-<site>`; site registered in hub
      `sites.d/`; aggregator keys registered and in `feeds/<site>/feeds.env`
      (FR24 key, claimed FA feeder ID + location set on FA site, ADSBx auto);
      `sudo hub/install.sh` run; `check-node.sh <site>` passes; feed
      containers up with clean logs.
- [ ] 7. **Foreign-LAN rehearsal:** rebooted on isolated hotspot; rejoined
      tailnet unattended; `check-node.sh <site>` passes again.
- [ ] 8. Boxed with PSU, antennas, labeled sticks, host instruction card;
      status page row green; friend's per-site listener (30010+N) confirmed
      with him.
