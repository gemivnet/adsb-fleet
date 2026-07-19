# Hub

The Debian VM (Hyper-V, RTL-SDR over USB/IP) that is both the **home
receiver** and the **aggregation point** for every remote feeder node.

## Install / upgrade

```sh
cp hub.env.example hub.env                      # repo root; fill in, stays gitignored
cp sites.d/home.env.example sites.d/home.env    # + one file per remote site
sudo hub/install.sh
```

`install.sh` is idempotent — run it after every `git pull` and after every
`sites.d/` change. It installs scripts/units, symlinks `/etc/adsb-fleet` at
this checkout's config, brings up Tailscale as `adsb-hub`, regenerates the
ssh-master forwards (restarting the tunnel only if they changed), and
enables/retires per-site `readsb-ingest@` + `ssh-forward@` instances to
match `sites.d/`.

Adding a site = drop `sites.d/<site>.env` + rerun `sudo hub/install.sh`.

## Pieces

| Piece | Role |
|---|---|
| `usbip-rtlsdr.service` / `usbip-watchdog.service` | attach the home SDR from the Hyper-V host; watchdog reattaches on loss **and** when the port is listed but readsb's message counter stops advancing |
| `ssh-master.service` + `gen-ssh-master.sh` | persistent tunnel to the friend's server; ExecStart comes from a generated drop-in — one `-L` per site, `-R 8008` web UI, optional `-R 8009` status page |
| `readsb-ingest@<site>` | per-site net-only readsb pulling the node's 1090 (+978 via `uat_in`) over the tailnet; outputs on that site's 3200x ports; json in `/run/adsb-ingest/<site>` |
| `ssh-forward@<site>` | that site's stream → `adsb_batcher.py` (ICAO filter) → that site's `-L` sink. Site streams are **never merged** |
| `adsb-status.service` | fleet status page on `127.0.0.1:8090` (`/api/status` for JSON) |
| `check-node.sh <site>` | bench/debug probe of a node's ports + message rate |
| `gen-feeds.sh` + `feeds.<site>.*` containers | per-site FR24/piaware/ADSBx feed clients, generated from `feeds/<site>/feeds.env` — see [hub/ingest/feeds/README.md](ingest/feeds/README.md) |

## Vendor units (reference only)

`fr24feed.service`, `fr24uat-feed.service`, `adsbexchange-stats.service` in
`hub/systemd/` are copies of vendor-installed units, kept for reference and
**never installed by install.sh**. They serve the **home** site only; remote
sites feed the aggregators through per-site Docker containers instead
([hub/ingest/feeds/README.md](ingest/feeds/README.md)). Docker itself is
installed by install.sh only once the first site enables feeds.

## Config knobs

- `hub.env` — tunnel endpoint (`TUNNEL_USER/REMOTE_HOST/REMOTE_PORT/VPN_IP`),
  `STATUS_FORWARD`, `TS_AUTHKEY`.
- `sites.d/<site>.env` — identity, coords, `SITE_INDEX` (drives all ports —
  see [docs/ports.md](../docs/ports.md)), `SITE_DUAL_BAND`,
  `SITE_DIRECT_CONNECT` (bypass the batcher, feed the `-L` port directly
  with in-band UUID).
- `ADSB_FLEET_DIR` — config root override (default `/etc/adsb-fleet`), used
  by every script and the status page; handy for testing.
