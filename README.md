[![ci](https://github.com/gemivnet/adsb-vm-config/actions/workflows/ci.yml/badge.svg)](https://github.com/gemivnet/adsb-vm-config/actions/workflows/ci.yml)
![License](https://img.shields.io/badge/license-MIT-blue)

# ADS-B feeder fleet

**Put a Raspberry Pi receiver in someone else's house, then run everything else from one Debian machine at home.**

Each node is a Pi with one RTL-SDR stick for 1090 MHz, or two for 1090 and 978 MHz. It decodes what it hears and waits to be asked. It is reached only over [Tailscale](https://tailscale.com/) and starts no connections into your tailnet.

The hub pulls every node, feeds FlightAware, Flightradar24 and ADS-B Exchange, and forwards every site through an SSH tunnel to an aggregation server run by a friend. Each site keeps its own identity all the way through.

This repository holds the installers, systemd units, status page and metrics for both ends. Please read [Status](#status) before you build one: not every path has run on real hardware.

<p align="center">
  <a href="#quick-start-a-node">Build a node</a> ·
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

- Raspberry Pi 3B+ or Pi 4, with an SD card and a good power supply.
- One RTL-SDR stick for 1090 MHz, plus a second one for 978 MHz if you want both, with antennas.
- A network with internet access: ethernet or WiFi.
- Raspberry Pi OS Lite 64-bit.

**For the hub**

- A Debian machine or VM that already runs readsb and tar1090 (on lighttpd, port 80).
- `python3`, `curl`, `ssh`, `socat` and `nc`. The hub installer does not install these.
- A key that lets the hub's root user log in to the aggregation server over SSH without a prompt.
- The FlightAware, FR24 and ADS-B Exchange clients for the home site, if you feed them. The installer does not install these either.

**A Tailscale tailnet** with two tags, `tag:adsb-hub` and `tag:adsb-node`, and the access rules in [docs/tailscale-acl.md](docs/tailscale-acl.md).

## Quick start: a node

On a Linux machine, get the code and fill in the site's settings:

```sh
git clone https://github.com/gemivnet/adsb-vm-config.git adsb-fleet
cd adsb-fleet
cp node/site.env.example node/site.env
$EDITOR node/site.env
```

Then write an SD card that installs itself. You need an uncompressed Raspberry Pi OS Lite 64-bit image that uses cloud-init, and a file with your SSH public keys:

```sh
sudo node/make-card.sh raspios-lite.img node/site.env authorized_keys
```

Flash the image, boot the Pi on ethernet and wait for it to appear on your tailnet as `adsb-<site>`. The sticks are chosen by serial number, so set those next. The [provisioning runbook](node/README.md) covers that, the manual install and the bench tests to run before a unit leaves your desk.

## Quick start: the hub

In a clone of this repository on the hub:

```sh
cp hub.env.example hub.env                      # tunnel target, Tailscale key
cp sites.d/home.env.example sites.d/home.env    # one file per site
$EDITOR hub.env sites.d/home.env
sudo hub/install.sh
sudo systemctl enable ssh-master
check-node.sh home
```

To add a site, add `sites.d/<site>.env` with the next free `SITE_INDEX` and run `sudo hub/install.sh` again. See [hub/README.md](hub/README.md), and [hub/ingest/feeds/README.md](hub/ingest/feeds/README.md) for aggregator keys.

`hub.env`, `sites.d/*.env` and `node/site.env` are git-ignored. They hold keys, coordinates and network names, so keep them out of commits, issues and screenshots.

## Monitoring

- **Status page.** `http://127.0.0.1:8090` on the hub shows every site in green, amber or red. `/api/status` gives the same as JSON.
- **Check one node.** `check-node.sh <site>` on the hub tests the ports and the message rate.
- **On the node.** `sudo node/scripts/node-health.sh` shows services, message rate and Tailscale state. tar1090 is on port 8504.
- **Prometheus metrics.** If the hub runs node-exporter with a textfile directory, it writes radio, network and Pi health for every site. See [docs/metrics.md](docs/metrics.md).

## Enclosure

A 3D-printed PLA box for indoor use that holds the Pi, two FlightAware Pro Sticks and an 80 mm fan. Files and print notes are in [case/README.md](case/README.md).

<p align="center">
  <img src="docs/images/enclosure.png" alt="3D-printed enclosure for the receiver" width="640" />
</p>

## Status

As of 2026-12-28.

**Running on real hardware**

- One site: the home node, a Pi 3B+ receiving 1090 MHz only. The hub pulls it, feeds FlightAware, Flightradar24 and ADS-B Exchange from it and forwards it down the tunnel.

**Not yet run on real hardware**

- Two bands on one node. The load of 1090 and 978 MHz together on a Pi 3B+ is untested. The next unit will be the first.
- A remote site: the per-site ingest, the UUID-tagged tunnel connection and the feed containers.

**Known problems in the untested paths** (found by reading the code, not yet fixed):

- `node/install.sh` installs `dump978-fa` with `apt-get` but does not add FlightAware's package repository, and Debian does not ship the package. Expect a dual-band install to stop there.
- If `GAIN_978` is not set, the script passes `autogain` to `dump978-fa`, which expects a number. Set a number.
- `serialize-sdrs.sh` only counts sticks with USB ID `0bda:2832`, not `0bda:2838`.

## Repository layout

```
node/        feeder Pi: installer, self-installing card builder, helper scripts
hub/         hub installer, per-site ingest and feeds, tunnel, status page, metrics
sites.d/     one env file per site (only the examples are committed)
docs/        ports, Tailscale ACL, metrics, shipping checklist
case/        3D-printed enclosure
tests/       pytest for the BEAST batcher, status page and metrics
attic/usbip/ the retired USB/IP setup, kept for reference
```

## Tests

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
make check
```

`make check` runs pytest and shellcheck. CI runs the same on every push and pull request. The tests cover the parsing and decision logic; they do not exercise the installers or any radio.

## Contributing

Bug reports, build reports and pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first.

## Built on

readsb, tar1090 and graphs1090 by wiedehopf, dump978 by FlightAware, the feed containers from [sdr-enthusiasts](https://github.com/sdr-enthusiasts), and Tailscale. Each has its own licence. The installers download them; they are not part of this repository.

## License

[MIT](LICENSE)
