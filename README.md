# adsb-vm-config

Systemd services and scripts for an ADS-B receiver running on a Hyper-V virtual machine (Debian), with an RTL-SDR attached over USB/IP from the host.

## Setup

- **Hypervisor**: Hyper-V (Windows host)
- **Guest OS**: Debian
- **SDR**: RTL-SDR connected to host, shared into VM via usbip
- **Software**: readsb, tar1090, graphs1090, fr24feed, adsbexchange

## Services

### `usbip-rtlsdr.service`
Attaches the RTL-SDR from the host into the VM via usbip on boot.
Edit `ExecStart` to match your host IP and bus ID.

### `usbip-watchdog.service` + `scripts/usbip-watchdog`
Daemon that checks the usbip connection every 10 seconds. If the connection is stale or lost (e.g. after host reboot while VM was suspended), it detaches any dead ports, reattaches the device, and restarts readsb.

Edit `HOST` and `BUSID` at the top of the script to match your setup.

Deploy:
```
cp scripts/usbip-watchdog /usr/local/sbin/usbip-watchdog
chmod 755 /usr/local/sbin/usbip-watchdog
cp systemd/usbip-watchdog.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now usbip-watchdog.service
```

Logs: `journalctl -t usbip-watchdog -f`

### `ssh-master.service` + `ssh-forward.service` + `scripts/ssh_forward.sh`
Maintains a persistent SSH tunnel to a remote aggregation host, with reverse port forwards for the web UI and a local forward for BEAST data ingestion. `ssh-forward.service` pipes BEAST frames through `adsb_batcher.py` and into the tunnel.

Edit `ssh-master.service` — replace `USER`, `REMOTE_HOST`, `REMOTE_PORT`, and `VPN_IP` with your values.

### `fr24feed.service` / `fr24uat-feed.service`
Installed by the Flightradar24 package. Included here for reference.

### `adsbexchange-stats.service`
Installed by the adsbexchange package. Included here for reference.

## Scripts

### `scripts/adsb_batcher.py`
Reads a BEAST-format stream from stdin, parses frames, filters by ICAO address (populate `IGNORE` with any addresses you want dropped), and writes batched output to stdout.

### `scripts/ssh_forward.sh`
Pipes the local BEAST TCP stream through `adsb_batcher.py` and into the SSH tunnel via netcat.
