[![ci](https://github.com/gemivnet/adsb-fleet/actions/workflows/ci.yml/badge.svg)](https://github.com/gemivnet/adsb-fleet/actions/workflows/ci.yml)
![License](https://img.shields.io/badge/license-MIT-blue)

# ADS-B feeder fleet

**Put a Raspberry Pi receiver in someone else's house, then run everything else from one Debian machine at home.**

Each node is a Pi with one RTL-SDR stick for 1090 MHz, or two for 1090 and 978 MHz. It decodes what it hears and waits to be asked. It is reached only over [Tailscale](https://tailscale.com/) and starts no connections into your tailnet.

The hub pulls every node, feeds FlightAware, Flightradar24 and ADS-B Exchange, and forwards every site through an SSH tunnel to an aggregation server run by a friend. Each site keeps its own identity all the way through.

This repository holds the installers, systemd units, status page and metrics for both ends. Please read [Status](#status) before you build one: not every path has run on real hardware.

<p align="center">
  <img src="docs/images/enclosure.jpg" alt="Render of a finished node: closed box with two antenna jacks, power inlet and a fan in the lid" width="720" />
</p>

<p align="center">
  <a href="docs/deploy.md"><b>Deploy a site</b></a> ·
  <a href="case/README.md">Build the box</a> ·
  <a href="#quick-start-the-hub">Set up the hub</a> ·
  <a href="#monitoring">Monitoring</a> ·
  <a href="#status">Status</a>
</p>

---

## How it works

```mermaid
flowchart LR
  subgraph remote["Remote node (one per site)"]
    r1090["1090 stick → readsb :30005"]
    r978["978 stick → dump978-fa :30978"]
  end
  subgraph home["Home node"]
    h1090["1090 stick → readsb :30005"]
  end
  subgraph hub["Hub (Debian, no radio)"]
    ingest["readsb-ingest@site"]
    main["main readsb"]
    feeds["feed containers, per remote site"]
    native["native feed clients, home"]
    batch["ssh-forward@home (ICAO filter)"]
    tunnel["ssh-master tunnel"]
  end
  r1090 -- Tailscale --> ingest
  r978 -- Tailscale --> ingest
  h1090 -- Tailscale --> main
  ingest --> feeds
  ingest -- "BEAST with site UUID" --> tunnel
  main --> native
  main --> batch --> tunnel
  feeds --> agg["FlightAware, FR24, ADS-B Exchange"]
  native --> agg
  tunnel -- SSH --> friend["friend's aggregation server :30004"]
```

**A node** runs [readsb](https://github.com/wiedehopf/readsb), [tar1090](https://github.com/wiedehopf/tar1090) and [graphs1090](https://github.com/wiedehopf/graphs1090), plus [dump978-fa](https://github.com/flightaware/dump978) if it has two bands. A firewall on the Pi opens the data ports to the tailnet and localhost only.

**The home site** is an ordinary node on your own network (`SITE_INDEX=0`). The hub's main readsb pulls it, so the feed clients already on the hub carry on as before.

**A remote site** gets its own readsb on the hub. It converts 978 MHz messages into the same stream, tags the stream with the site's UUID and sends it down the tunnel. Its feed clients run in their own containers with their own keys.

**Sites are never merged.** Each one has its own ports, its own tunnel connection and its own aggregator station identities.

## What you need

**Per node**

- Raspberry Pi 3B+ (or a Pi 4, but the printed box fits only the 3B+), with an SD card and a good power supply.
- One RTL-SDR stick for 1090 MHz, plus a second one for 978 MHz if you want both, with antennas.
- 2.4 GHz WiFi with internet access. The Pi can use ethernet too, but the printed box has no opening for it.
- Raspberry Pi OS Lite 64-bit.

**For the hub**

- A Debian machine or VM that already runs readsb and tar1090 (on lighttpd, port 80).
- `python3`, `curl`, `ssh`, `socat` and `nc`. The hub installer does not install these.
- A key that lets the hub's root user log in to the aggregation server over SSH without a prompt.
- The FlightAware, FR24 and ADS-B Exchange clients for the home site, if you feed them. The installer does not install these either.

**A Tailscale tailnet** with two tags, `tag:adsb-hub` and `tag:adsb-node`, and the access rules in [docs/tailscale-acl.md](docs/tailscale-acl.md).

## Quick start: a node

```sh
git clone https://github.com/gemivnet/adsb-fleet.git
cd adsb-fleet
./fleet new             # asks about the site, writes its two config files
./fleet card <site>     # builds an SD card image that installs itself
```

Run it on Linux, best in the hub's own checkout, because one of the two files belongs there. Flash the image, boot the Pi within reach of the WiFi you gave it and wait for it to appear on your tailnet as `adsb-<site>`.

[Deploy a site](docs/deploy.md) is the whole job in order, from ordering parts to shipping. The [provisioning runbook](node/README.md) has the detail, including the manual install.

## Quick start: the hub

In a clone of this repository on the hub:

```sh
cp hub.env.example hub.env                      # tunnel target, Tailscale key
$EDITOR hub.env
./fleet new                                     # the home node: answer "home" for the short name
sudo hub/install.sh
check-node.sh home
```

To add a site, run `./fleet new` and then `sudo hub/install.sh` again. See [hub/README.md](hub/README.md), and [hub/ingest/feeds/README.md](hub/ingest/feeds/README.md) for aggregator keys.

`hub.env`, `sites.d/*.env`, `nodes/` and `node/site.env` are git-ignored. They hold keys, coordinates and network names, so keep them out of commits, issues and screenshots.

## Monitoring

- **Status page.** `http://127.0.0.1:8090` on the hub shows every site in green, amber or red. `/api/status` gives the same as JSON.
- **Check one node.** `check-node.sh <site>` on the hub tests the ports and the message rate.
- **On the node.** `sudo /opt/adsb-fleet/node/scripts/node-health.sh` shows services, message rate and Tailscale state. tar1090 is on port 8504.
- **Prometheus metrics.** If the hub runs node-exporter with a textfile directory, it writes radio, network and Pi health for every site. See [docs/metrics.md](docs/metrics.md).

## Enclosure

A 3D-printed PLA box for indoor use that holds the Pi 3B+, two USB receiver sticks and an 80 mm fan. [case/README.md](case/README.md) has the parts list, print settings and assembly steps.

<p align="center">
  <img src="docs/images/inside.jpg" alt="Render of the open box: Pi in the middle, a stick on each side" width="49%" />
  <img src="docs/images/exploded.jpg" alt="Exploded render of the box" width="33%" />
</p>

## Status

As of 2026-12-28.

**Running on real hardware**

- One site: the home node, a Pi 3B+ receiving 1090 MHz only. The hub pulls it, feeds FlightAware, Flightradar24 and ADS-B Exchange from it and forwards it down the tunnel.

**Not yet run on real hardware**

- Two bands on one node. The dual-band install has been run through in a container, without sticks. The load of 1090 and 978 MHz together on a Pi 3B+ is untested. The next unit will be the first.
- A remote site: the per-site ingest, the UUID-tagged tunnel connection and the feed containers.

- The enclosure. It is modelled and checked for clashes, but none has been printed.

## Repository layout

```
fleet        sets up a site: config files and SD card image
node/        feeder Pi: installer, self-installing card builder, helper scripts
hub/         hub installer, per-site ingest and feeds, tunnel, status page, metrics
sites.d/     one env file per site (only the examples are committed)
docs/        deployment guide, ports, Tailscale ACL, metrics, shipping checklist
case/        3D-printed enclosure
tests/       pytest for the BEAST batcher, status page and metrics
attic/usbip/ the retired USB/IP setup, kept for reference
```

## Tests

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
make check
```

`make check` runs pytest and shellcheck. CI runs the same on every push and pull request. The tests cover the parsing and decision logic; they do not exercise the node installer or any radio. `tests/test_hub_install.sh` runs the hub installer in a throwaway container.

## Contributing

Bug reports, build reports and pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first.

## Built on

readsb, tar1090 and graphs1090 by wiedehopf, dump978 by FlightAware, the feed containers from [sdr-enthusiasts](https://github.com/sdr-enthusiasts), and Tailscale. Each has its own licence. The installers download them; they are not part of this repository.

## License

[MIT](LICENSE)
