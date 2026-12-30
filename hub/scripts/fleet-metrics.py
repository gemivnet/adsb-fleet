#!/usr/bin/env python3
"""One Prometheus textfile for the whole fleet, labelled adsb_site.

(Not "site": the metrics server stamps its own site label on everything.)

Runs every minute from cron on the hub. Sites come from the status service
(sites.d/), so a new site shows up by itself. For each one: the status row,
network latency to the node, the radio's stats and the node's own health.
Nodes sit in other people's houses, so their text is never copied through:
only known names with a plain number are re-emitted.

Also the version of the readsb running on the hub.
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
import sys
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

STATUS_URL = os.environ.get("ADSB_STATUS_URL", "http://127.0.0.1:8090/api/status")
CONFIG_DIR = pathlib.Path(os.environ.get("ADSB_FLEET_DIR", "/etc/adsb-fleet"))
OUT = pathlib.Path(os.environ.get(
    "ADSB_FLEET_PROM", "/var/lib/prometheus/node-exporter/adsb_fleet.prom"))
MAX_BYTES = 200_000
MAX_STATUS_BYTES = 4_000_000
TIMEOUT = 8
RECEIVER = pathlib.Path(os.environ.get("ADSB_RECEIVER_JSON", "/run/readsb/receiver.json"))

RADIO = {
    "readsb_aircraft_with_position": "adsb_site_aircraft_with_position",
    "readsb_distance_max": "adsb_site_range_meters",
    "readsb_messages_valid": "adsb_site_messages_valid_per_minute",
    "readsb_sdr_gain": "adsb_site_gain_db",
    "readsb_signal_noise": "adsb_site_noise_dbfs",
    "readsb_demod_samples_dropped": "adsb_site_samples_dropped",
}
NODE = {"adsb_node_" + n: "adsb_node_" + n for n in (
    "temperature_celsius", "uptime_seconds", "load1", "memory_available_bytes",
    "disk_free_ratio", "disk_read_only", "wifi_signal_dbm",
    "undervoltage_events", "clock_synced", "reboot_required", "readsb_restarts",
    "speed_down_mbps", "speed_up_mbps", "internet_ping_ms", "speed_tested_seconds")}
STATUS = {"red": 0, "amber": 1, "green": 2}
LINE = re.compile(r"^([a-z0-9_]+) (-?\d+(?:\.\d+)?(?:e[+-]?\d+)?)$")


def pick(text, names):
    """{new name: number} for the known, unlabelled series in Prometheus text."""
    out = {}
    for line in text.splitlines():
        m = LINE.match(line.strip())
        if m and m.group(1) in names:
            if math.isfinite(value := float(m.group(2))):
                out[names[m.group(1)]] = value
    return out


def parse_ping(text):
    """Latency and loss from iputils ping -q output."""
    out = {}
    if m := re.search(r"([\d.]+)% packet loss", text):
        out["adsb_site_ping_loss_ratio"] = float(m.group(1)) / 100
    if m := re.search(r"= ([\d.]+)/([\d.]+)/([\d.]+)/", text):
        out["adsb_site_ping_avg_ms"] = float(m.group(2))
        out["adsb_site_ping_max_ms"] = float(m.group(3))
    return out


def run(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def fetch(url, limit=MAX_BYTES):
    """The text of a 200 answer, or "". TIMEOUT covers the whole answer, not
    each read, and redirects are not followed."""
    u = urllib.parse.urlsplit(url)
    conn = None
    try:
        conn = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=TIMEOUT)
        conn.connect()
        sock, late = conn.sock, threading.Event()

        def cut():
            late.set()
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        timer = threading.Timer(TIMEOUT, cut)
        timer.start()
        try:
            conn.request("GET", u.path)
            resp = conn.getresponse()
            body = resp.read(limit + 1) if resp.status == 200 else b""
        finally:
            timer.cancel()
        return "" if late.is_set() or len(body) > limit else body.decode("utf-8", "replace")
    except (OSError, ValueError, http.client.HTTPException):
        return ""
    finally:
        if conn:
            conn.close()


def readsb_version():
    """Version of the running main readsb, "" if it cannot be told."""
    try:
        text = str(json.loads(RECEIVER.read_text())["version"])
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    m = re.match(r"(\d+(?:\.\d+){1,3})(?:\s|$)", text)
    return m.group(1) if m else ""


def node_hosts():
    hosts = {}
    for path in (CONFIG_DIR / "sites.d").glob("*.env"):
        env = {}
        try:
            for raw in path.read_text().splitlines():
                key, sep, val = raw.strip().partition("=")
                if sep and not key.startswith("#"):
                    parts = shlex.split(val, comments=True)
                    env[key] = parts[0] if parts else ""
        except (OSError, ValueError) as exc:
            print("skipping %s: %s" % (path, exc), file=sys.stderr)
            continue
        if env.get("SITE_ID") and env.get("NODE_HOST"):
            hosts[env["SITE_ID"]] = env["NODE_HOST"]
    return hosts


def direct_paths():
    """{full tailnet name: 1 direct / 0 through a relay}"""
    try:
        peers = json.loads(run("tailscale", "status", "--json"))["Peer"] or {}
    except (ValueError, KeyError):
        return {}
    return {p["DNSName"].rstrip("."): int(bool(p.get("CurAddr"))) for p in peers.values()}


def site_metrics(row, host, direct):
    m = {
        "adsb_site_status": STATUS[row["status"]],
        "adsb_site_up": int(row["node_up"]),
        "adsb_site_ingest_ok": int(row["ingest_ok"]),
        "adsb_site_tunnel_ok": int(row["tunnel_ok"]),
    }
    if row.get("seen_today") is not None:
        m["adsb_site_aircraft_today"] = row["seen_today"]
    if row.get("rate_1090") is not None:
        m["adsb_site_messages_per_second"] = row["rate_1090"]
    if host:
        m.update(parse_ping(run("ping", "-q", "-c", "20", "-i", "0.25", "-W", "2", host)))
        radio = fetch("http://%s:8504/data/stats.prom" % host)
        m["adsb_site_stats_ok"] = int(bool(radio))
        m.update(pick(radio, RADIO))
        m.update(pick(fetch("http://%s:8504/data/node.prom" % host), NODE))
        if host in direct:
            m["adsb_site_direct_connection"] = direct[host]
    return m


def metrics_or_none(row, host, direct):
    try:
        return site_metrics(row, host, direct)
    except Exception as exc:  # one site must not take the file with it
        print("site %s: %r" % (row.get("id"), exc), file=sys.stderr)
        return {}


def feed_metrics(sites):
    out = []
    for row in sites:
        for f in row.get("feeds", []):
            m = {"adsb_feed_up": int(f["state"] != "down")}
            if f.get("planes") is not None:
                m["adsb_feed_aircraft"] = f["planes"]
            if f.get("kbps") is not None:
                m["adsb_feed_kilobytes_per_second"] = f["kbps"]
            if f.get("mlat"):
                m["adsb_feed_mlat_up"] = int(f["mlat"]["connected"])
                if f["mlat"].get("peers") is not None:
                    m["adsb_feed_mlat_peers"] = f["mlat"]["peers"]
            out.append((row["id"], f["id"], m))
    return out


def render(rows, now, feeds=(), version=""):
    """rows: [(site id, display name, {metric: value})] -> Prometheus text.

    feeds: [(site id, network id, {metric: value})]
    """
    by_name = {"adsb_fleet_last_run_seconds": [("", now)],
               "adsb_fleet_sites": [("", len(rows))]}
    if version:
        by_name["adsb_hub_readsb_info"] = [('{version="%s"}' % version, 1)]
    for sid, name, metrics in rows:
        clean = re.sub(r'["\\\n]', "", name)
        by_name.setdefault("adsb_site_info", []).append(
            ('{adsb_site="%s",name="%s"}' % (sid, clean), 1))
        for k, v in metrics.items():
            by_name.setdefault(k, []).append(('{adsb_site="%s"}' % sid, v))
    for sid, feed, metrics in feeds:
        for k, v in metrics.items():
            by_name.setdefault(k, []).append(('{adsb_site="%s",feed="%s"}' % (sid, feed), v))
    out = []
    for k in sorted(by_name):
        out.append("# TYPE %s gauge" % k)
        out += ["%s%s %s" % (k, labels, v) for labels, v in by_name[k]]
    return "\n".join(out) + "\n"


def main():
    sites = json.loads(fetch(STATUS_URL, MAX_STATUS_BYTES) or "{}").get("sites")
    if sites is None:
        sys.exit("fleet-metrics: no answer from the status service")
    hosts, direct = node_hosts(), direct_paths()
    with ThreadPoolExecutor(8) as pool:
        got = list(pool.map(
            lambda r: metrics_or_none(r, hosts.get(r["id"], ""), direct), sites))
    rows = [(r["id"], r["name"], m) for r, m in zip(sites, got)]
    tmp = OUT.with_suffix(".new")
    tmp.write_text(render(rows, int(time.time()), feed_metrics(sites), readsb_version()))
    tmp.chmod(0o644)
    tmp.replace(OUT)


if __name__ == "__main__":
    main()
