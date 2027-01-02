# Metrics

Two scripts produce Prometheus text. Each runs from cron once a minute.

| Script | Runs on | Writes | Read by |
|---|---|---|---|
| `node/scripts/node-metrics.py` (installed as `adsb-node-metrics`) | every node | `/run/readsb/node.prom`, served by tar1090 at `:8504/data/node.prom` | the hub |
| `hub/scripts/fleet-metrics.py` (installed as `adsb-fleet-metrics`) | the hub | `/var/lib/prometheus/node-exporter/adsb_fleet.prom` | node-exporter's textfile collector |

The hub job is installed only if `/var/lib/prometheus/node-exporter` exists when `hub/install.sh` runs. This repository has no dashboard or alert rules.

The hub's job takes its list of sites from the status service, so a new site in `sites.d/` shows up by itself. All series are gauges. The site label is `adsb_site`, not `site`, because a metrics server may set a `site` label of its own.

## Fleet

| Metric | Meaning |
|---|---|
| `adsb_fleet_last_run_seconds` | Unix time of the last run. Alert if it stops moving |
| `adsb_fleet_sites` | Number of sites |
| `adsb_hub_readsb_info` | Always 1; the label `version` is the readsb running on the hub |

## Per site: `adsb_site_*`

Every series has the label `adsb_site`.

| Metric | Meaning |
|---|---|
| `adsb_site_info` | Always 1; also carries the label `name` |
| `adsb_site_status` | 0 red, 1 amber, 2 green, as on the status page |
| `adsb_site_up` | The node's data ports answer |
| `adsb_site_ingest_ok` | 0 if the hub's JSON for this site is old, or the node hears messages that do not reach the hub. A node that is down shows in `adsb_site_up` |
| `adsb_site_tunnel_ok` | The tunnel is up and this site's stream has an open connection through it |
| `adsb_site_messages_per_second` | 1090 MHz message rate, when two samples are available |
| `adsb_site_ping_loss_ratio` | Loss over 20 pings from the hub, 0 to 1 |
| `adsb_site_ping_avg_ms`, `adsb_site_ping_max_ms` | Round trip time. Missing if no ping came back |
| `adsb_site_direct_connection` | 1 if Tailscale has a direct path, 0 if relayed. `NODE_HOST` must be the full tailnet name |
| `adsb_site_stats_ok` | The node's readsb stats could be fetched |
| `adsb_site_aircraft_with_position` | readsb `readsb_aircraft_with_position` |
| `adsb_site_range_meters` | readsb `readsb_distance_max` |
| `adsb_site_messages_valid_per_minute` | readsb `readsb_messages_valid` |
| `adsb_site_gain_db` | readsb `readsb_sdr_gain` |
| `adsb_site_noise_dbfs` | readsb `readsb_signal_noise` |
| `adsb_site_samples_dropped` | readsb `readsb_demod_samples_dropped` |

The radio values come from readsb, so they describe the 1090 MHz stick only. There are no 978 MHz radio metrics.

`adsb_site_aircraft_today` counts the different airframes seen since local midnight.

## Per feed: `adsb_feed_*`

Labels `adsb_site` and `feed`. A value that does not apply is left out.

| Metric | Meaning |
|---|---|
| `adsb_feed_up` | 1 if the hub has a connection to that network |
| `adsb_feed_aircraft` | Aircraft in the stream sent to it |
| `adsb_feed_kilobytes_per_second` | Send rate |
| `adsb_feed_mlat_up`, `adsb_feed_mlat_peers` | MLAT client connected, and how many receivers it is synchronised with |

## Per node: `adsb_node_*`

The node writes these without labels. The hub copies them and adds `adsb_site`. A value that cannot be read is left out.

| Metric | Meaning |
|---|---|
| `adsb_node_temperature_celsius` | SoC temperature |
| `adsb_node_uptime_seconds` | Time since boot |
| `adsb_node_load1` | One-minute load average |
| `adsb_node_memory_available_bytes` | Available memory |
| `adsb_node_disk_free_ratio` | Free space on `/`, 0 to 1 |
| `adsb_node_disk_read_only` | 1 if `/` is mounted read-only |
| `adsb_node_wifi_signal_dbm` | Signal level of the first interface in `/proc/net/wireless` |
| `adsb_node_undervoltage_events` | Count of low-voltage messages in the kernel log. Only on hardware with the `rpi_volt` sensor |
| `adsb_node_speed_down_mbps`, `adsb_node_speed_up_mbps`, `adsb_node_internet_ping_ms` | Last nightly test of the host's internet connection (`node-speedtest.py`, 14 MB a night) |
| `adsb_node_speed_tested_seconds` | Unix time of that test |
| `adsb_node_clock_synced` | 1 once systemd has synchronised the clock |
| `adsb_node_reboot_required` | 1 if an update is waiting for a reboot |
| `adsb_node_readsb_restarts` | systemd's restart count for readsb |

Nodes sit in other people's houses, so the hub does not copy their text through. Only the names above, and the readsb names in the table before, are accepted, each with a plain number.

## The home node's raw stats

Separately, `hub/scripts/node-stats.sh` copies the home node's `stats.prom` and `stats.json` to `/node-home/` on the hub's web server every minute. A file is removed when the node does not answer.
