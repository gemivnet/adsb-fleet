# Hub

The Debian machine that every node is pulled into, the home node included. It has no radio. `install.sh` makes its main readsb network-only and points it at `NODE_HOST` from `sites.d/home.env`.

## Before you start

- Debian with readsb and tar1090 already installed (`/etc/default/readsb` must have a `RECEIVER_OPTIONS` line).
- `python3`, `curl`, `ssh`, `socat` and `nc`.
- Root on the hub can SSH to the aggregation server with a key and no prompt, with its host key already accepted.

## Install and update

From the top of the checkout:

```sh
cp hub.env.example hub.env                      # fill in; git-ignored
./fleet new                                     # once per site; the first is "home"
sudo hub/install.sh
```

`install.sh` is safe to run again. Run it after every `git pull` and every change in `sites.d/`. It:

- installs the scripts and units, and links `/etc/adsb-fleet` to this checkout's config;
- creates one unprivileged user per service and lets the `adsb-fleet` group read `sites.d/*.env` (`fleet` writes them
  owner-only, so run the installer after adding a site);
- installs Tailscale and joins as `adsb-hub` if it is not already up;
- switches the main readsb to pull the home node;
- writes the tunnel's forwards, restarting `ssh-master` only if they changed;
- enables the tunnel, and the `readsb-ingest@` and `ssh-forward@` instances to match `sites.d/`, and retires the ones for sites that are gone;
- brings up feed containers for sites that have a `feeds.env`;
- starts the status page, and the metrics job if node-exporter's textfile directory exists.

It restarts a running `readsb-ingest@`, `ssh-forward@` or network feeder only when its site file, script or unit changed. After a pull that changes the unit of the tunnel or of a site's map, restart that one yourself:

```sh
sudo systemctl restart ssh-master tar1090-site@<site>
```

`ssh-forward@` exists only for sites that go through the batcher, which by default means just `home`.

Adding a site: run `./fleet new`, then `sudo hub/install.sh`.

## How a site is carried

| Site | Path |
|---|---|
| `home` (`SITE_INDEX=0`) | main readsb pulls the node, `ssh-forward@home` runs it through `adsb_batcher.py` (which drops `SITE_IGNORE_ICAO`) into the tunnel. Native feed clients read the main readsb |
| Remote (default) | `readsb-ingest@<site>` pulls the node, adds 978 MHz if dual band, and sends `beast_reduce_plus` with `SITE_UUID` straight into the tunnel |
| Remote with `SITE_DIRECT_CONNECT=false` | as above, but through `ssh-forward@<site>` and the batcher, which strips the UUID |

The remote paths have not run on real hardware yet.

## Pieces

| Piece | Role |
|---|---|
| `ssh-master.service`, `gen-ssh-master.sh` | The SSH tunnel to the aggregation server. Its command comes from a generated drop-in: one `-L` per site, `-R 8008` for the web UI, optionally `-R 8009` for the status page |
| `readsb-ingest@<site>`, `readsb_ingest.sh` | Network-only readsb for one remote site, with its JSON in `/run/adsb-ingest/<site>` |
| `ssh-forward@<site>`, `ssh_forward.sh`, `adsb_batcher.py` | Batched BEAST forwarding with an ICAO ignore list |
| `adsb-status.service` | Status page on `127.0.0.1:8090`, JSON at `/api/status` |
| `check-node.sh <site>` | Tests a node's ports and message rate |
| `gen-feeds.sh`, `feeds.<site>.*` containers | Per-site FlightAware, FR24 and ADS-B Exchange clients. See [the feeds guide](ingest/feeds/README.md) |
| `node-hosts.py` | Every minute (`adsb-node-hosts.timer`), keeps the nodes' tailnet addresses in `/etc/hosts`; the hub does not use the tailnet's DNS |
| `node-stats.sh` | Every minute (`adsb-node-stats.timer`), copies the home node's readsb stats to `/node-home/` on the hub's web server |
| `fleet-metrics.py` | Every minute (`adsb-fleet-metrics.timer`), writes [fleet metrics](../docs/metrics.md) for node-exporter |

## Sandboxing

The units that read data from nodes or the internet run as their own users with a systemd sandbox. `/home` is hidden
from them apart from `sites.d/` and `hub/ingest/` (the `config.conf` drop-ins). Seen-today counts are in
`/var/lib/adsb-status/`, and node-exporter reads `adsb_fleet.prom` through a symlink into `/var/lib/adsb-metrics/`.
`ssh-master` and the vendor units are not covered.

## Vendor units (reference only)

`fr24feed.service`, `fr24uat-feed.service` and `adsbexchange-stats.service` in `hub/systemd/` are copies of units the vendors install. They are kept for reference and `install.sh` never installs them. They serve the home site. Remote sites feed through containers, and Docker is installed only once a site turns feeds on.

## Settings

- `hub.env`: the tunnel target (`TUNNEL_USER`, `REMOTE_HOST`, `REMOTE_PORT`, `VPN_IP`), `STATUS_FORWARD` and `TS_AUTHKEY`.
- `sites.d/<site>.env`: identity, coordinates, `SITE_INDEX` (which drives the ports, see [docs/ports.md](../docs/ports.md)), `SITE_DUAL_BAND`, `NODE_HOST`, `SITE_DIRECT_CONNECT`, `SITE_IGNORE_ICAO`.
- `ADSB_FLEET_DIR`: where the scripts and status page look for config, default `/etc/adsb-fleet`.
