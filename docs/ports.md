# Port map (authoritative)

`N` = `SITE_INDEX` from that site's `sites.d/<site>.env`. Derivations live in
`hub/scripts/fleet-lib.sh` (shell) and `hub/status/adsb-status.py` (python) —
change them together or not at all.

## Nodes (every feeder Pi)

| Port | What | Reachable from |
|---|---|---|
| 30005 | readsb BEAST out (1090) | tailnet (hub) + localhost only (nftables) |
| 30978 | dump978-fa raw out | tailnet (hub) + localhost only |
| 8504 | tar1090 web UI | tailnet + localhost only |
| 22 | ssh (bench + tailscale ssh) | open; tailnet is the intended path |

readsb also listens on 30002, 30003, 30004 and 30104, and tar1090 on 80. The
node's firewall blocks all of them from outside. tar1090 on 8504 also serves
`/data/stats.prom` and `/data/node.prom` (see [metrics.md](metrics.md)).

## Hub, per site

| Port | What | Binds |
|---|---|---|
| 32000 + N*10 | ingest readsb BEAST in (`--net-bi-port`) | see note |
| 32001 + N*10 | ingest readsb beast-reduce out, used by the site's feed containers (and by ssh-forward@ when `SITE_DIRECT_CONNECT=false`) | see note |
| 32002 + N*10 | remote sites: ingest readsb full BEAST out, read by `readsb-feed@` | see note |
| 32003 + N*10 | `readsb-feed@` full BEAST out, read by the site's MLAT clients | 127.0.0.1 |
| 8100 + N | remote sites with `SITE_WEB_REMOTE_PORT`: the site's own tar1090 | 127.0.0.1 |
| 29010 + N | tunnel local sink (`-L`) → friend's server, fed by the ingest readsb | 127.0.0.1 |

Ingest ports bind `127.0.0.1` normally, but `0.0.0.0` for sites with feed
containers enabled (`feeds/<site>/feeds.env` exists) so the docker bridge
can reach them via `host.docker.internal`.

**Home (N=0):** keeps `SITE_LOCAL_SINK_PORT=29004` and has no ingest
instance. The hub's main readsb runs net-only, pulls the home node's 30005 and
re-serves it on the hub's own 30005 to the native feeders and the batcher.

## Friend's server, per site

| Port | What |
|---|---|
| 30004 | BEAST listener shared by every site |
| 8008 | reverse-forwarded hub web UI (`-R`) |
| 8009 | reverse-forwarded status page (`-R`, only when `STATUS_FORWARD=true`) |
| `SITE_WEB_REMOTE_PORT` | reverse-forwarded map of one remote site (`-R`), so that it can be a station of its own |

All sites share one listener (agreed with him 2026-11-24). Each site has its
own connection through the tunnel. Remote sites send `beast_reduce_plus` with
their `SITE_UUID`; home sends plain BEAST through the batcher, which drops
`SITE_IGNORE_ICAO`.

## Hub, global

| Port | What | Binds |
|---|---|---|
| 30005 | hub's main readsb BEAST out (home site, pulled from `adsb-home`) | as configured by readsb |
| 80 | hub tar1090 (lighttpd) | LAN/localhost; reverse-forwarded to 8008 |
| 8090 | fleet dashboard | 127.0.0.1 (set `ADSB_STATUS_BIND=0.0.0.0` in `/etc/default/adsb-status` to open it to the LAN) |
