#!/usr/bin/env python3
"""Fleet dashboard for the ADS-B hub: every site, its Pi, and every network fed.

Serves a single server-rendered HTML page (auto-refresh) plus /api/status
JSON on 127.0.0.1:8090 (bind/port via ADSB_STATUS_BIND / ADSB_STATUS_PORT).
A background thread polls every site from sites.d/ on a 15s interval; the
request handlers only read the latest snapshot, so a slow or dead node can
never hang a page load.

Colors: green = flowing, amber = reachable but stale (port open, message
counter not advancing), red = down. No auth by design — it binds to
localhost/tailnet only; if reverse-forwarded to the friend's server, his
firewall is the access control.

A node's answers are untrusted: bounded in size and time, checked field by
field, and a site that still breaks something loses only its own section.

Stdlib only. Runs fine on Python 3.9+.
"""

import http.client
import json
import math
import os
import pathlib
import re
import shlex
import socket
import subprocess
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CONFIG_DIR = pathlib.Path(os.environ.get("ADSB_FLEET_DIR", "/etc/adsb-fleet"))
BIND = os.environ.get("ADSB_STATUS_BIND", "127.0.0.1")
PORT = int(os.environ.get("ADSB_STATUS_PORT", "8090"))
POLL_INTERVAL = 15          # seconds between collector sweeps
STALE_AFTER = 45            # no counter progress for this long -> amber
TCP_TIMEOUT = 4
HTTP_TIMEOUT = 5
FRIEND_NAME = os.environ.get("ADSB_FRIEND_NAME", "Friend's server")
METRICS_FILE = pathlib.Path(os.environ.get(
    "ADSB_FLEET_PROM", "/var/lib/prometheus/node-exporter/adsb_fleet.prom"))
SEEN_FILE = pathlib.Path(os.environ.get("ADSB_SEEN_FILE", "/var/lib/adsb-fleet/seen.json"))
DOCKER_NAMES = pathlib.Path(os.environ.get("ADSB_DOCKER_NAMES", "/run/adsb-docker/names"))
MAX_JSON = 4_000_000        # a busy receiver's aircraft.json is well under 1 MB
MAX_TEXT = 200_000
MAX_NUMBER = 1e15
MAX_AIRCRAFT = 20_000
MAX_SEEN = 50_000
HEX = re.compile(r"~?[0-9a-f]{6}")
MLAT_EVERY = 60             # seconds between reads of the MLAT clients' logs
DNS_EVERY = 600

# ---------------------------------------------------------------- config ---


def parse_env_file(path):
    """Parse a KEY=VALUE env file (shell subset: quotes, # comments)."""
    out = {}
    for raw in pathlib.Path(path).read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        parts = shlex.split(val, comments=True)
        out[key.strip()] = parts[0] if parts else ""
    return out


def load_site(path):
    """Site dict with the same derived ports as fleet-lib.sh."""
    env = parse_env_file(path)
    idx = int(env["SITE_INDEX"])
    site = {
        "id": env["SITE_ID"],
        "index": idx,
        "name": env.get("SITE_NAME", env["SITE_ID"]),
        "dual_band": env.get("SITE_DUAL_BAND", "false") == "true",
        "direct_connect": idx != 0 and env.get("SITE_DIRECT_CONNECT", "true") == "true",
        "node_host": env.get("NODE_HOST", ""),
        "local_sink_port": int(env.get("SITE_LOCAL_SINK_PORT", 29010 + idx)),
        "feeds": env.get("SITE_FEEDS", "").split(),
    }
    site["ingest_json"] = (
        "/run/readsb/aircraft.json" if idx == 0
        else "/run/adsb-ingest/%s/aircraft.json" % site["id"]
    )
    return site


def load_sites():
    sites = []
    for path in sorted((CONFIG_DIR / "sites.d").glob("*.env")):
        try:
            sites.append(load_site(path))
        except (OSError, KeyError, ValueError) as exc:
            print("skipping %s: %s" % (path, exc), flush=True)
    return sorted(sites, key=lambda s: s["index"])


# ---------------------------------------------------------------- probes ---


def tcp_open(host, port):
    try:
        with socket.create_connection((host, port), timeout=TCP_TIMEOUT):
            return True
    except OSError:
        return False


def fetch(url, limit):
    """The body of a 200 answer, or None. HTTP_TIMEOUT covers the whole answer,
    not each read, and redirects are not followed."""
    u = urllib.parse.urlsplit(url)
    conn = None
    try:
        conn = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=HTTP_TIMEOUT)
        conn.connect()
        sock, late = conn.sock, threading.Event()

        def cut():
            late.set()
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        timer = threading.Timer(HTTP_TIMEOUT, cut)
        timer.start()
        try:
            conn.request("GET", u.path)
            resp = conn.getresponse()
            body = resp.read(limit + 1) if resp.status == 200 else None
        finally:
            timer.cancel()
        return None if body is None or late.is_set() or len(body) > limit else body
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        if conn:
            conn.close()


def parse_json(raw):
    try:
        return json.loads(raw) if raw else None
    except (ValueError, RecursionError):
        return None


def number(value):
    """A finite, sanely sized float, or None."""
    try:
        got = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return got if math.isfinite(got) and abs(got) <= MAX_NUMBER else None


def clean_aircraft(data):
    """Only what the page uses from an aircraft.json, with the types it expects."""
    if not isinstance(data, dict):
        return None
    messages, planes = data.get("messages"), data.get("aircraft")
    if type(messages) not in (int, float) or not 0 <= messages <= MAX_NUMBER:
        messages = None
    if not isinstance(planes, list):
        planes = []
    return {"messages": messages,
            "aircraft": [a for a in planes[:MAX_AIRCRAFT] if isinstance(a, dict)]}


def read_file(path):
    try:
        with open(path, "rb") as f:
            raw = f.read(MAX_JSON + 1)
    except OSError:
        return None
    return raw if len(raw) <= MAX_JSON else None


def fetch_aircraft_json(site):
    """The node's (or, for site 0, the hub's own) aircraft.json, or None."""
    if site["index"] == 0:
        raw = read_file(site["ingest_json"])
    else:
        raw = fetch("http://%s:8504/data/aircraft.json" % site["node_host"], MAX_JSON)
    return clean_aircraft(parse_json(raw))


def unit_active(unit):
    """'active' / 'inactive' / ... or 'unknown' where systemctl is absent."""
    try:
        r = subprocess.run(
            ["systemctl", "is-active", unit],
            capture_output=True, text=True, timeout=10,
        )
        return r.stdout.strip() or "unknown"
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"


def ingest_fresh(site, now=None):
    """Hub-side proof of reception: per-site json written recently."""
    try:
        age = (now or time.time()) - os.stat(site["ingest_json"]).st_mtime
        return age < 3 * POLL_INTERVAL
    except OSError:
        return False


def ingest_ok(site, node_moving, now):
    """The hub gets this site's stream. Its readsb keeps writing its json when
    nothing arrives, so the count has to move whenever the node's does."""
    if not ingest_fresh(site, now):
        return False
    if site["index"] == 0:
        return True     # the row's own count is already the hub's
    got = clean_aircraft(parse_json(read_file(site["ingest_json"])))
    messages = got["messages"] if got else None
    _, last = compute_rate(_INGEST.get(site["id"], {}), messages, now)
    _INGEST[site["id"]] = {"messages": messages, "time": now, "last_advance": last}
    return not node_moving or (last is not None and now - last <= STALE_AFTER)


def load_aggregators():
    out = []
    try:
        text = (CONFIG_DIR / "aggregators.conf").read_text()
    except OSError:
        return out
    for line in text.splitlines():
        if line and not line.startswith("#"):
            aid, name, host, port, mlat, url = line.split("|")
            out.append({"id": aid, "name": name, "host": host, "port": int(port),
                        "mlat": mlat != "-", "url": url})
    return out


def chosen(aggregators, words):
    """The networks a SITE_FEEDS value picks; same rules as site_feeds()."""
    out = []
    for a in aggregators:
        take = False
        for w in words:
            if w in ("all", a["id"]):
                take = True
            elif w == "-" + a["id"]:
                take = False
        if take:
            out.append(a)
    return out


def run(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def fetch_text(url):
    return (fetch(url, MAX_TEXT) or b"").decode("utf-8", "replace")


def parse_prom(text):
    """{name: number} for unlabelled series only."""
    out = {}
    for line in text.splitlines():
        m = re.match(r"^([a-z0-9_]+) (-?[\d.]+(?:e[+-]?\d+)?)$", line.strip())
        if m and (value := number(m.group(2))) is not None:
            out[m.group(1)] = value
    return out


def link_quality(text, site_id):
    """{ping_avg_ms: ...} for one site, from the text fleet-metrics.py wrote."""
    out = {}
    for line in text.splitlines():
        m = re.match(r'^adsb_site_(ping_\w+|direct_connection)\{adsb_site="%s"\} ([\d.]+)$'
                     % re.escape(site_id), line)
        if m and (value := number(m.group(2))) is not None:
            out[m.group(1)] = value
    return out


def parse_ss(text):
    """[{unit, ip, port, sent}] from `ss -Htni --cgroup state established`.

    By unit, not process id: seeing another user's process takes root."""
    out = []
    for line in text.splitlines():
        if not line[:1].isspace():
            cols = line.split()
            ip, _, port = cols[3].rpartition(":")
            out.append({"unit": "", "port": int(port),
                        "ip": ip.strip("[]").replace("::ffff:", ""), "sent": 0})
        if out and (m := re.search(r"cgroup:\S*/([^/\s]+\.service)", line)):
            out[-1]["unit"] = m.group(1)
        if out and (m := re.search(r"bytes_sent:(\d+)", line)):
            out[-1]["sent"] = int(m.group(1))
    return out


def parse_mlat_log(text):
    """State of an mlat-client from the tail of its log."""
    out = {"connected": False, "peers": None}
    for line in text.splitlines():
        if re.search(r"Server:\s+ready|Handshake complete", line):
            out["connected"] = True
        elif re.search(r"Server:\s+(?!ready)\S|[Dd]isconnected|Connection to .*(lost|failed|refused)", line):
            out["connected"] = False
        if m := re.search(r"peer_count:\s*(\d+)", line):
            out["peers"] = int(m.group(1))
    return out


# ------------------------------------------------------------ evaluation ---


def compute_rate(prev, messages, now):
    """(rate, last_advance) from the previous sample; pure, for tests."""
    if messages is None:
        return None, prev.get("last_advance")
    p_msgs, p_time = prev.get("messages"), prev.get("time")
    last_advance = prev.get("last_advance")
    rate = None
    if p_msgs is not None and p_time and now > p_time and messages >= p_msgs:
        rate = (messages - p_msgs) / (now - p_time)
    if p_msgs is None or messages > p_msgs:
        last_advance = now
    return rate, last_advance


def classify(row, now):
    """green / amber / red for one site row; pure, for tests."""
    if not row["node_up"] or not row["services_ok"]:
        return "red"
    stale = (row.get("last_advance") is None
             or now - row["last_advance"] > STALE_AFTER)
    if stale or not row["ingest_ok"]:
        return "amber"
    return "green"


# -------------------------------------------------------------- collector ---

STATE = {"sites": [], "tunnel": {}, "updated": 0}
_STATE_LOCK = threading.Lock()
_PREV = {}
_INGEST = {}    # the same counters, for the hub's own copy of a remote site's stream


def poll_site(site, now):
    node_host = site["node_host"] or "localhost"
    checks = {"30005": tcp_open(node_host, 30005)}
    if site["dual_band"]:
        checks["30978"] = tcp_open(node_host, 30978)
    node_up = all(checks.values())
    # The Pi's own web server: it can be fine while a receiver is not.
    pi_up = tcp_open(node_host, 8504) if node_host != "localhost" else node_up

    aircraft = fetch_aircraft_json(site) if node_up or site["index"] == 0 else None
    messages = aircraft["messages"] if aircraft else None
    ac_count = len(aircraft["aircraft"]) if aircraft else None

    prev = _PREV.get(site["id"], {})
    rate, last_advance = compute_rate(prev, messages, now)
    _PREV[site["id"]] = {
        "messages": messages, "time": now, "last_advance": last_advance,
    }

    units = {}
    if site["index"] != 0:
        units["readsb-ingest@%s" % site["id"]] = unit_active(
            "readsb-ingest@%s.service" % site["id"])
    if not site["direct_connect"]:
        units["ssh-forward@%s" % site["id"]] = unit_active(
            "ssh-forward@%s.service" % site["id"])
    services_ok = all(v in ("active", "unknown") for v in units.values())

    row = {
        "id": site["id"],
        "name": site["name"],
        "node_up": node_up,
        "pi_up": pi_up,
        "ports": checks,
        "rate_1090": None if rate is None else round(rate, 1),
        "rate_978": "n/a",   # folded into the site stream; no separate counter
        "aircraft": ac_count,
        "messages": messages,
        "last_advance": last_advance,
        "ingest_ok": ingest_ok(site, last_advance is not None and now - last_advance <= STALE_AFTER, now),
        "units": units,
        "services_ok": services_ok,
        "dual_band": site["dual_band"],
    }
    row["status"] = classify(row, now)
    row["node_host"] = node_host
    row["position"] = None
    if aircraft:
        planes = [a for a in aircraft["aircraft"] if a.get("type") != "mlat"]
        row["position"] = sum("lat" in a for a in planes)
        note_seen(site["id"], (a.get("hex") for a in planes), now)
    row["seen_today"] = len(_SEEN["sites"].get(site["id"], ()))
    row["pi"] = {}
    if pi_up and node_host != "localhost":
        node = parse_prom(fetch_text("http://%s:8504/data/node.prom" % node_host))
        # The radio's numbers are left over from before when it is not running.
        radio = parse_prom(fetch_text("http://%s:8504/data/stats.prom" % node_host)) if checks["30005"] else {}
        row["pi"] = {k: node["adsb_node_" + k] for k in NODE if "adsb_node_" + k in node}
        for short, name in RADIO.items():
            if name in radio:
                row["pi"][short] = radio[name]
    return row


RADIO = {"range_m": "readsb_distance_max", "gain_db": "readsb_sdr_gain",
         "noise_dbfs": "readsb_signal_noise",
         "dropped": "readsb_demod_samples_dropped"}
NODE = ("temperature_celsius", "uptime_seconds", "load1", "memory_available_bytes",
        "disk_free_ratio", "disk_read_only", "wifi_signal_dbm",
        "undervoltage_events", "clock_synced", "reboot_required", "readsb_restarts",
        "speed_down_mbps", "speed_up_mbps", "internet_ping_ms", "speed_tested_seconds")


def poll_or_red(site, now):
    try:
        return poll_site(site, now)
    except Exception as exc:  # one site must not take the sweep with it
        print("site %s: %r" % (site["id"], exc), flush=True)
        return {"id": site["id"], "name": site["name"], "node_up": False, "ports": {},
                "rate_1090": None, "rate_978": "n/a", "aircraft": None, "messages": None,
                "last_advance": None, "ingest_ok": False, "units": {}, "services_ok": False,
                "dual_band": site["dual_band"], "status": "red",
                "node_host": site["node_host"], "position": None, "seen_today": None, "pi": {}}

# ------------------------------------------------------- planes seen today ---

_SEEN = {"day": "", "sites": {}}
_SEEN_LOCK = threading.Lock()


def load_seen():
    try:
        got = json.loads(SEEN_FILE.read_text())
        _SEEN.update(day=got["day"], sites={k: set(v) for k, v in got["sites"].items()})
    except (OSError, ValueError, KeyError, AttributeError, TypeError, RecursionError):
        pass


def note_seen(site_id, hexes, now):
    """Count each airframe once per local day. '~' addresses are not airframes."""
    day = time.strftime("%Y-%m-%d", time.localtime(now))
    with _SEEN_LOCK:
        if _SEEN["day"] != day:
            _SEEN.update(day=day, sites={})
        seen = _SEEN["sites"].setdefault(site_id, set())
        for h in hexes:
            if (len(seen) < MAX_SEEN and isinstance(h, str) and HEX.fullmatch(h)
                    and not h.startswith("~")):
                seen.add(h)


def save_seen():
    try:
        SEEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = SEEN_FILE.with_suffix(".new")
        with _SEEN_LOCK:
            tmp.write_text(json.dumps({"day": _SEEN["day"], "sites": {
                k: sorted(v) for k, v in _SEEN["sites"].items()}}))
        tmp.replace(SEEN_FILE)
    except OSError as exc:
        print("cannot save %s: %s" % (SEEN_FILE, exc), flush=True)


# ------------------------------------------------------------------ feeds ---

_ADDR = {}      # host -> (time looked up, every address seen for it)
_MLAT = {}      # unit -> (time read, parsed)
_FEEDPREV = {}  # (site, network) -> {sent, time, since}


def addresses(host, now):
    when, known = _ADDR.get(host, (0, set()))
    if now - when > DNS_EVERY:
        try:
            known = known | {i[4][0] for i in socket.getaddrinfo(
                host, None, type=socket.SOCK_STREAM)}
        except OSError:
            pass
        _ADDR[host] = (now, known)
    return known


def mlat_state(unit, now):
    when, got = _MLAT.get(unit, (0, None))
    if got is None or now - when > MLAT_EVERY:
        got = parse_mlat_log(run("journalctl", "-u", unit, "-n", "60", "-o", "cat", "--no-pager"))
        got["connected"] = got["connected"] and unit_active(unit) == "active"
        _MLAT[unit] = (now, got)
    return got


def feed_row(site, key, name, url, up, now, sent=None, detail="", planes=None, mlat=None):
    """One network for one site, with its send rate and how long it has been up."""
    k = (site["id"], key)
    prev = _FEEDPREV.get(k, {})
    kbps = None
    if sent is not None and prev.get("sent") is not None and sent >= prev["sent"] and now > prev["time"]:
        kbps = round((sent - prev["sent"]) / (now - prev["time"]) / 1000, 1)
    since = (prev.get("since") or now) if up else None
    _FEEDPREV[k] = {"sent": sent, "time": now, "since": since}
    state = "down" if not up else "ok" if site["has_data"] else "waiting"
    return {"id": key, "name": name, "url": url, "state": state, "detail": detail,
            "planes": planes if up and site["has_data"] else None,
            "kbps": kbps if up else None, "mlat": mlat, "since": since}


def read_json(path_or_url):
    if path_or_url.startswith("http"):
        return parse_json(fetch_text(path_or_url))
    return parse_json(read_file(path_or_url))


def native_feeds(site, planes, socks, now):
    """Clients installed on the hub itself, which only ever carry home."""
    out = []
    fa = read_json("/run/piaware/status.json")
    if fa:
        mlat = fa.get("mlat", {})
        out.append(feed_row(
            site, "flightaware", "FlightAware", fa.get("site_url", ""),
            fa.get("adept", {}).get("status") == "green" and fa.get("expiry", 0) / 1000 > now,
            now, detail=fa.get("adept", {}).get("message", ""), planes=planes,
            mlat={"connected": mlat.get("status") == "green", "peers": None}))
    fr = read_json("http://127.0.0.1:8754/monitor.json")
    if fr:
        tracked = str(fr.get("feed_num_ac_tracked", ""))
        out.append(feed_row(
            site, "fr24", "Flightradar24", "https://www.flightradar24.com/account/data-sharing",
            fr.get("feed_status") == "connected", now, detail=fr.get("feed_status_message", ""),
            planes=int(tracked) if tracked.isdecimal() else None))
    if unit_active("adsbexchange-feed.service") == "active":
        mine = [c for c in socks if c["unit"] == "adsbexchange-feed.service"
                and c["port"] in (30004, 64004)]
        out.append(feed_row(
            site, "adsbx", "ADS-B Exchange", "https://globe.adsbexchange.com", bool(mine), now,
            sent=sum(c["sent"] for c in mine), planes=planes,
            mlat=mlat_state("adsbexchange-mlat.service", now)))
    return out


def docker_names():
    """Running containers, listed by root's cron job: the docker socket is root."""
    try:
        if time.time() - DOCKER_NAMES.stat().st_mtime > 300:
            return []
        return DOCKER_NAMES.read_text().split()
    except OSError:
        return []


def container_feeds(site, planes, now):
    """FlightAware and FR24 containers of a remote site, if it has any."""
    path = CONFIG_DIR / "feeds" / site["id"] / "feeds.env"
    if not path.exists():
        return []
    env = parse_env_file(path)
    names = docker_names()
    out = []
    for key, name, url, cont in (
            ("PIAWARE_FEEDER_ID", "FlightAware", "https://flightaware.com/adsb/stats", "piaware"),
            ("FR24_KEY", "Flightradar24", "https://www.flightradar24.com/account/data-sharing", "fr24")):
        if env.get(key):
            out.append(feed_row(site, cont, name, url, "feeds.%s.%s" % (site["id"], cont) in names,
                                now, detail="container running, link not checked", planes=planes))
    return out


def site_feeds(site, row, aggregators, socks, now):
    site["has_data"] = row["status"] != "red" and bool(row["aircraft"])
    planes = row["aircraft"]
    out = []
    if site["index"] == 0:
        out += native_feeds(site, planes, socks, now)
    else:
        out += container_feeds(site, planes, now)
    mine = chosen(aggregators, site["feeds"])
    if mine:
        unit = "readsb-feed@%s.service" % site["id"]
        got = clean_aircraft(read_json("/run/adsb-feed/%s/aircraft.json" % site["id"]))
        sent_planes = len(got["aircraft"]) if got else 0
        for a in mine:
            ips = addresses(a["host"], now)
            conn = [c for c in socks if c["unit"] == unit
                    and c["port"] == a["port"] and c["ip"] in ips]
            mlat = mlat_state("adsb-mlat@%s:%s.service" % (site["id"], a["id"]), now) if a["mlat"] else None
            out.append(feed_row(site, a["id"], a["name"], a["url"], bool(conn), now,
                                sent=conn[0]["sent"] if conn else None,
                                planes=sent_planes, mlat=mlat))
    out.append(feed_row(site, "friend", FRIEND_NAME, "", row["tunnel_ok"], now,
                        sent=row["sink_sent"], planes=planes))
    return out


def sink_sent(site, socks):
    """Bytes sent on the site's open connection into the tunnel, or None.

    ssh accepts on that port even when nothing listens at the far end, and then
    hangs up: only a connection that stays says the stream gets through."""
    unit = ("readsb-ingest@%s.service" if site["direct_connect"] else "ssh-forward@%s.service") % site["id"]
    mine = [c["sent"] for c in socks if c["unit"] == unit and c["port"] == site["local_sink_port"]]
    return max(mine) if mine else None


def collect():
    sites = load_sites()
    now = time.time()
    with ThreadPoolExecutor(8) as pool:
        rows = list(pool.map(lambda s: poll_or_red(s, now), sites))
    save_seen()
    socks = parse_ss(run("ss", "-Htni", "--cgroup", "state", "established"))
    for site, row in zip(sites, rows):
        row["sink_sent"] = sink_sent(site, socks)
    tunnel = {
        "ssh_master": unit_active("ssh-master.service"),
        "sinks": {r["id"]: r["sink_sent"] is not None for r in rows},
    }
    tunnel["ok"] = tunnel["ssh_master"] in ("active", "unknown")
    for row in rows:
        if tunnel["ssh_master"] == "inactive" or row["sink_sent"] is None:
            row["tunnel_ok"] = False
            if row["status"] == "green":
                row["status"] = "amber"
        else:
            row["tunnel_ok"] = True
    try:
        fresh = now - METRICS_FILE.stat().st_mtime < 300
        metrics = METRICS_FILE.read_text() if fresh else ""
    except OSError:
        metrics = ""
    for row in rows:
        row["link"] = link_quality(metrics, row["id"])
    aggregators = load_aggregators()
    for site, row in zip(sites, rows):
        try:
            row["feeds"] = site_feeds(site, row, aggregators, socks, now)
        except Exception as exc:
            print("feeds of %s: %r" % (site["id"], exc), flush=True)
            row["feeds"] = []
    with _STATE_LOCK:
        STATE.update(sites=rows, tunnel=tunnel, updated=now)


def collector_loop():
    while True:
        try:
            collect()
        except Exception as exc:  # collector must never die
            print("collector error: %r" % exc, flush=True)
        time.sleep(POLL_INTERVAL)


# ------------------------------------------------------------------- http ---

PAGE_TOP = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>ADS-B fleet</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="30">
<style>
 :root { color-scheme: light dark; --bg:#f5f6f7; --card:#fff; --ink:#1c2126;
  --dim:#5d6770; --line:#dfe3e6; --ok:#1a7f45; --warn:#9a5b00; --bad:#c02b2b; }
 @media (prefers-color-scheme: dark) { :root { --bg:#14171a; --card:#1d2125;
  --ink:#e4e7ea; --dim:#98a2ab; --line:#31373d; --ok:#5cc98a; --warn:#eab04d; --bad:#ff8078; } }
 * { box-sizing: border-box; }
 body { font: 15px/1.45 system-ui, sans-serif; margin: 0 auto; padding: 24px 16px 48px;
  max-width: 1080px; background: var(--bg); color: var(--ink); }
 h1 { font-size: 22px; margin: 0; } h2 { font-size: 18px; margin: 0; }
 header, .head { display: flex; flex-wrap: wrap; gap: 4px 16px; align-items: baseline;
  justify-content: space-between; }
 small, .dim { color: var(--dim); font-size: 13px; }
 section { background: var(--card); border: 1px solid var(--line); border-radius: 8px;
  padding: 16px; margin-top: 16px; }
 dl { display: grid; grid-template-columns: repeat(auto-fill, minmax(130px, 1fr));
  gap: 12px 16px; margin: 16px 0; }
 dt { color: var(--dim); font-size: 13px; } dd { margin: 0; font-size: 17px;
  font-variant-numeric: tabular-nums; }
 .scroll { overflow-x: auto; }
 table { border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums; }
 th, td { padding: 6px 12px 6px 0; border-top: 1px solid var(--line); text-align: left;
  white-space: nowrap; }
 th { color: var(--dim); font-weight: 500; font-size: 13px; border-top: 0; }
 .n { text-align: right; } a { color: inherit; }
 .ok { color: var(--ok); } .warn { color: var(--warn); } .bad { color: var(--bad); }
</style></head><body>
"""

# state -> (css class, symbol, words)
FEED_STATE = {"ok": ("ok", "●", "Feeding"),
              "waiting": ("warn", "◐", "Connected, no planes from site"),
              "down": ("bad", "✕", "Not connected")}
SITE_STATE = {"green": ("ok", "●", "Healthy"), "amber": ("warn", "◐", "Needs a look"),
              "red": ("bad", "✕", "Offline")}
RECEIVER_DOWN = ("bad", "✕", "Pi online, receiver down")


def esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def span(seconds):
    """1234 -> '20 min'"""
    s = int(max(seconds, 0))
    if s < 90:
        return "%d s" % s
    if s < 5400:
        return "%d min" % (s // 60)
    if s < 172800:
        return "%d h" % (s // 3600)
    return "%d days" % (s // 86400)


def badge(kind):
    return '<span class="%s">%s %s</span>' % kind


def health_facts(row, now):
    """[(label, text, css class)] for a site; only what is known."""
    pi = row.get("pi", {})
    two = row.get("dual_band")
    radio = "1090 " if two else "Radio "    # only readsb reports these, not dump978
    f = [("Planes now", row["aircraft"], ""),
         ("With position", row.get("position"), ""),
         ("Planes today", row.get("seen_today"), ""),
         ("Messages/s", row["rate_1090"], "")]
    if "range_m" in pi:
        f.append(("Farthest", "%d nm" % (pi["range_m"] / 1852), ""))
    if "temperature_celsius" in pi:
        t = pi["temperature_celsius"]
        f.append(("Pi temperature", "%.0f °C" % t, "bad" if t >= 80 else "warn" if t >= 70 else ""))
    if "undervoltage_events" in pi:
        n = int(pi["undervoltage_events"])
        f.append(("Low-voltage events", n, "warn" if n else ""))
    if "wifi_signal_dbm" in pi:
        w = pi["wifi_signal_dbm"]
        f.append(("WiFi signal", "%d dBm" % w, "warn" if w < -75 else ""))
    if "load1" in pi:
        f.append(("Pi load", "%.2f" % pi["load1"], "warn" if pi["load1"] > 4 else ""))
    if "memory_available_bytes" in pi:
        f.append(("Memory free", "%d MB" % (pi["memory_available_bytes"] / 1e6), ""))
    if "disk_free_ratio" in pi:
        d = pi["disk_free_ratio"]
        f.append(("Card free", "%d %%" % (d * 100), "warn" if d < 0.1 else ""))
    if pi.get("disk_read_only"):
        f.append(("Card", "read-only", "bad"))
    link = row.get("link", {})
    if (row["node_up"] or row.get("pi_up")) and "ping_avg_ms" in link:
        ms = link["ping_avg_ms"]
        f.append(("Latency to hub", "%.0f ms%s" % (
            ms, "" if link.get("direct_connection", 1) else " (relayed)"), "warn" if ms > 300 else ""))
    if (row["node_up"] or row.get("pi_up")) and "ping_loss_ratio" in link:
        lost = link["ping_loss_ratio"] * 100
        f.append(("Packet loss", "%.0f %%" % lost, "warn" if lost > 2 else ""))
    if "internet_ping_ms" in pi:
        f.append(("Internet latency", "%.0f ms" % pi["internet_ping_ms"], ""))
    for way in ("down", "up"):
        if "speed_%s_mbps" % way in pi:
            f.append(("Internet %s" % way, "%.0f Mbps" % pi["speed_%s_mbps" % way],
                      "warn" if pi["speed_%s_mbps" % way] < 1 else ""))
    if "speed_tested_seconds" in pi:
        f.append(("Speed tested", span(now - pi["speed_tested_seconds"]) + " ago", ""))
    if "uptime_seconds" in pi:
        f.append(("Pi up for", span(pi["uptime_seconds"]), ""))
    if "dropped" in pi:
        n = int(pi["dropped"])
        f.append(("1090 samples dropped" if two else "Samples dropped", n, "warn" if n else ""))
    if "gain_db" in pi:
        f.append((radio + "gain", "%.1f dB" % pi["gain_db"], ""))
    if "noise_dbfs" in pi:
        f.append(("1090 noise" if two else "Noise", "%.1f dBFS" % pi["noise_dbfs"], ""))
    if two and "30978" in row.get("ports", {}) and (row["node_up"] or row.get("pi_up")):
        on = row["ports"]["30978"]
        f.append(("978 receiver", "Running" if on else "Not running", "" if on else "bad"))
    return [x for x in f if x[1] is not None]


def problems(row):
    """Plain words for whatever makes a site not green."""
    out = []
    if not row["ports"]:
        return ["The hub could not read this site."]
    closed = [p for p, ok in sorted(row["ports"].items()) if not ok]
    if len(closed) == len(row["ports"]):
        out.append("The Pi is on, but its receivers do not answer." if row.get("pi_up")
                   else "The Pi does not answer.")
    elif closed:
        out.append("The %s receiver does not answer." % " and ".join(
            {"30005": "1090 MHz", "30978": "978 MHz"}.get(p, "port " + p) for p in closed))
    for unit, state in row["units"].items():
        if state not in ("active", "unknown"):
            out.append("%s is %s on the hub." % (unit, state))
    if row["node_up"] and row["status"] == "amber":
        if not row["ingest_ok"]:
            out.append("The hub is not receiving its stream.")
        elif not row.get("tunnel_ok"):
            out.append("The link to %s is down." % FRIEND_NAME)
        else:
            out.append("No new messages from the radio.")
    return out


def render_site(row, now):
    out = []
    out.append('<section><div class="head"><h2>%s</h2>%s</div>' % (
        esc(row["name"]), badge(RECEIVER_DOWN if row["status"] == "red" and row.get("pi_up")
                                else SITE_STATE[row["status"]])))
    last = row.get("last_advance")
    why = problems(row)
    if why:
        out.append("<p>%s %s</p>" % (esc(" ".join(why)), esc(
            "Last message %s ago." % span(now - last) if last
            else "No messages since this page's service started.")))
    out.append("<dl>")
    for label, text, cls in health_facts(row, now):
        out.append('<div><dt>%s</dt><dd class="%s">%s</dd></div>' % (esc(label), cls, esc(text)))
    out.append("</dl>")
    out.append('<div class="scroll"><table><tr><th>Network</th><th>Status</th>'
               '<th class="n">Planes sent</th><th class="n">kB/s</th><th>MLAT</th><th>Up for</th></tr>')
    for f in row.get("feeds", []):
        name = esc(f["name"])
        if f["url"].startswith("https://"):
            name = '<a href="%s" rel="noreferrer">%s</a>' % (esc(f["url"]), name)
        m = f["mlat"]
        if not m:
            mlat = '<span class="dim">not used</span>'
        elif not m["connected"]:
            mlat = '<span class="warn">not connected</span>'
        else:
            mlat = "synced" if m["peers"] is None else "%d peers" % m["peers"]
        out.append('<tr><td>%s</td><td title="%s">%s</td><td class="n">%s</td>'
                   '<td class="n">%s</td><td>%s</td><td>%s</td></tr>' % (
                       name, esc(f["detail"]), badge(FEED_STATE[f["state"]]),
                       "–" if f["planes"] is None else f["planes"],
                       "–" if f["kbps"] is None else f["kbps"], mlat,
                       span(now - f["since"]) if f["since"] else "–"))
    out.append("</table></div></section>")
    return "".join(out)


def render(state):
    now = state.get("updated") or time.time()
    sites = state.get("sites", [])
    feeds = [f for r in sites for f in r.get("feeds", [])]
    out = [PAGE_TOP, "<header><h1>ADS-B fleet</h1><small>Updated %s</small></header>"
           % esc(time.strftime("%b %d, %H:%M:%S", time.localtime(now)))]
    out.append("<p>%d of %d sites healthy. %d feeds sending. %d planes in view.</p>" % (
        sum(r["status"] == "green" for r in sites), len(sites),
        sum(f["state"] == "ok" for f in feeds), sum(r["aircraft"] or 0 for r in sites)))
    for row in sites:
        try:
            out.append(render_site(row, now))
        except Exception as exc:
            print("page, site %s: %r" % (row.get("id"), exc), flush=True)
            out.append('<section><div class="head"><h2>%s</h2></div><p>This site\'s data '
                       "cannot be shown.</p></section>" % esc(row.get("name")))
    out.append("<p><small>Refreshes every 30 seconds. Up for counts from the last restart of "
               "this page's service.</small></p></body></html>")
    return "".join(out)


class Handler(BaseHTTPRequestHandler):
    timeout = 30        # an idle client does not keep its thread

    def do_GET(self):
        with _STATE_LOCK:
            state = json.loads(json.dumps(STATE))  # cheap deep copy
        if self.path.startswith("/api/status"):
            body = json.dumps(state, indent=2).encode()
            ctype = "application/json"
        elif self.path == "/" or self.path.startswith("/index"):
            body = render(state).encode()
            ctype = "text/html; charset=utf-8"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass  # quiet; journald gets collector errors only


def main():
    load_seen()
    threading.Thread(target=collector_loop, daemon=True).start()
    server = ThreadingHTTPServer((BIND, PORT), Handler)
    print("adsb-status listening on %s:%s" % (BIND, PORT), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
