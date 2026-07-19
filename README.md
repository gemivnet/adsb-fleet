# adsb-vm-config

Systemd services and scripts for an ADS-B receiver running on a Hyper-V virtual machine (Debian), with an RTL-SDR attached over USB/IP from the host.

## Setup

- **Hypervisor**: Hyper-V (Windows host)
- **Guest OS**: Debian
- **SDR**: RTL-SDR connected to host, shared into VM via usbip
- **Software**: readsb, tar1090, graphs1090, fr24feed, adsbexchange

## Services

### `usbip-rtlsdr.service`
Attaches the RTL-SDR from the host into the VM via usbip on boot. Runs `hub/scripts/usbip-attach-rtlsdr`, which looks up the bus ID dynamically so a host reboot that re-enumerates the dongle doesn't break the attach.

### `hub/scripts/usbip-attach-rtlsdr`
Queries `usbip list -r $HOST` for the device matching VID:PID `0bda:2832` and attaches whatever bus ID it's currently exported at. Edit `HOST` and `VENDOR` at the top to match your setup. Used by both `usbip-rtlsdr.service` and `hub/scripts/usbip-watchdog`.

### `usbip-watchdog.service` + `hub/scripts/usbip-watchdog`
Daemon that checks the usbip connection every 10 seconds. If the connection is stale or lost (e.g. after host reboot while VM was suspended), it detaches any dead ports, reattaches the device via `usbip-attach-rtlsdr`, and restarts readsb.

Deploy:
```
cp hub/scripts/usbip-attach-rtlsdr /usr/local/sbin/usbip-attach-rtlsdr
cp hub/scripts/usbip-watchdog /usr/local/sbin/usbip-watchdog
chmod 755 /usr/local/sbin/usbip-attach-rtlsdr /usr/local/sbin/usbip-watchdog
cp hub/systemd/usbip-rtlsdr.service hub/systemd/usbip-watchdog.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now usbip-rtlsdr.service usbip-watchdog.service
```

Logs: `journalctl -t usbip-watchdog -f`

### `ssh-master.service` + `ssh-forward.service` + `hub/scripts/ssh_forward.sh`
Maintains a persistent SSH tunnel to a remote aggregation host, with reverse port forwards for the web UI and a local forward for BEAST data ingestion. `ssh-forward.service` pipes BEAST frames through `adsb_batcher.py` and into the tunnel.

Forwards are generated, not hand-edited: copy `hub.env.example` → `hub.env` and `sites.d/*.env.example` → real files, then run `hub/scripts/gen-ssh-master.sh` to emit the `ssh-master.service.d/forwards.conf` drop-in (one `-L` per site). `ssh-forward@.service` is a template — enable one instance per site, e.g. `ssh-forward@home`.

### `fr24feed.service` / `fr24uat-feed.service`
Installed by the Flightradar24 package. Included here for reference.

### `adsbexchange-stats.service`
Installed by the adsbexchange package. Included here for reference.

## Scripts

### `hub/scripts/adsb_batcher.py`
Reads a BEAST-format stream from stdin, parses frames, filters by ICAO address (populate `IGNORE` with any addresses you want dropped), and writes batched output to stdout.

### `hub/scripts/ssh_forward.sh`
Pipes the local BEAST TCP stream through `adsb_batcher.py` and into the SSH tunnel via netcat.
