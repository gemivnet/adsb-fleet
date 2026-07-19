#!/usr/bin/env python3
"""Fleet status page for the ADS-B hub.

Serves a single server-rendered HTML page (auto-refresh) plus /api/status
JSON on 127.0.0.1:8090 (bind/port via ADSB_STATUS_BIND / ADSB_STATUS_PORT).
A background thread polls every site from sites.d/ on a 15s interval; the
request handlers only read the latest snapshot, so a slow or dead node can
never hang a page load.

Colors: green = flowing, amber = reachable but stale (port open, message
counter not advancing), red = down. No auth by design — it binds to
localhost/tailnet only; if reverse-forwarded to the friend's server, his
firewall is the access control.

Stdlib only. Runs fine on Python 3.9+.
"""

import json
import os
import pathlib
import shlex
import socket
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CONFIG_DIR = pathlib.Path(os.environ.get("ADSB_FLEET_DIR", "/etc/adsb-fleet"))
BIND = os.environ.get("ADSB_STATUS_BIND", "127.0.0.1")
PORT = int(os.environ.get("ADSB_STATUS_PORT", "8090"))
POLL_INTERVAL = 15          # seconds between collector sweeps
STALE_AFTER = 45            # no counter progress for this long -> amber
TCP_TIMEOUT = 4
HTTP_TIMEOUT = 5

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
        "direct_connect": env.get("SITE_DIRECT_CONNECT", "false") == "true",
        "node_host": env.get("NODE_HOST", ""),
        "local_sink_port": int(env.get("SITE_LOCAL_SINK_PORT", 29010 + idx)),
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
        except (KeyError, ValueError) as exc:
            print("skipping %s: %s" % (path, exc), flush=True)
    return sorted(sites, key=lambda s: s["index"])


# ---------------------------------------------------------------- probes ---


def tcp_open(host, port):
    try:
        with socket.create_connection((host, port), timeout=TCP_TIMEOUT):
            return True
    except OSError:
        return False


def fetch_aircraft_json(site):
    """The node's (or, for site 0, the hub's own) aircraft.json, or None."""
    try:
        if site["index"] == 0:
            return json.loads(pathlib.Path(site["ingest_json"]).read_text())
        url = "http://%s:8080/data/aircraft.json" % site["node_host"]
        with urllib.request.urlopen(url, timeout=HTTP_TIMEOUT) as resp:
            return json.loads(resp.read())
    except (OSError, ValueError):
        return None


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


def watchdog_events():
    """Recent usbip-watchdog reattach lines (hub self-check), newest last."""
    try:
        r = subprocess.run(
            ["journalctl", "-t", "usbip-watchdog", "-n", "5",
             "--no-pager", "--since", "-1h", "-o", "cat"],
            capture_output=True, text=True, timeout=10,
        )
        return [ln for ln in r.stdout.splitlines() if ln.strip()]
    except (OSError, subprocess.TimeoutExpired):
        return []


def ingest_fresh(site, now=None):
    """Hub-side proof of reception: per-site json written recently."""
    try:
        age = (now or time.time()) - os.stat(site["ingest_json"]).st_mtime
        return age < 3 * POLL_INTERVAL
    except OSError:
        return False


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

STATE = {"sites": [], "tunnel": {}, "hub": {}, "updated": 0}
_STATE_LOCK = threading.Lock()
_PREV = {}


def poll_site(site, now):
    node_host = site["node_host"] or "localhost"
    checks = {"30005": tcp_open(node_host, 30005)}
    if site["dual_band"]:
        checks["30978"] = tcp_open(node_host, 30978)
    node_up = all(checks.values())

    aircraft = fetch_aircraft_json(site)
    messages = aircraft.get("messages") if aircraft else None
    ac_count = len(aircraft.get("aircraft", [])) if aircraft else None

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
        "ports": checks,
        "rate_1090": None if rate is None else round(rate, 1),
        "rate_978": "n/a",   # folded into the site stream; no separate counter
        "aircraft": ac_count,
        "messages": messages,
        "last_advance": last_advance,
        "ingest_ok": ingest_fresh(site, now),
        "units": units,
        "services_ok": services_ok,
        "sink_port_open": tcp_open("127.0.0.1", site["local_sink_port"]),
        "dual_band": site["dual_band"],
    }
    row["status"] = classify(row, now)
    return row


def collect():
    sites = load_sites()
    now = time.time()
    rows = [poll_site(s, now) for s in sites]
    tunnel = {
        "ssh_master": unit_active("ssh-master.service"),
        "sinks": {r["id"]: r["sink_port_open"] for r in rows},
    }
    tunnel["ok"] = tunnel["ssh_master"] in ("active", "unknown")
    for row in rows:
        if tunnel["ssh_master"] == "inactive" or not row["sink_port_open"]:
            row["tunnel_ok"] = False
            if row["status"] == "green":
                row["status"] = "amber"
        else:
            row["tunnel_ok"] = True
    hub = {"watchdog_recent": watchdog_events()}
    with _STATE_LOCK:
        STATE.update(sites=rows, tunnel=tunnel, hub=hub, updated=now)


def collector_loop():
    while True:
        try:
            collect()
        except Exception as exc:  # collector must never die
            print("collector error: %r" % exc, flush=True)
        time.sleep(POLL_INTERVAL)


# ------------------------------------------------------------------- http ---

PAGE_TOP = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>ADS-B fleet status</title>
<meta http-equiv="refresh" content="30">
<style>
 body { font-family: system-ui, sans-serif; margin: 2rem; background:#111;
        color:#ddd; }
 table { border-collapse: collapse; }
 th, td { padding: .4rem .8rem; border-bottom: 1px solid #333;
          text-align: left; }
 .green { color: #7c7; } .amber { color: #fc6; } .red { color: #f66; }
 .dot { font-size: 1.1em; }
 small { color:#888; }
</style></head><body>
<h1>ADS-B fleet status</h1>
"""


def esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;"))


def render(state):
    dot = {"green": "●", "amber": "●", "red": "●"}
    out = [PAGE_TOP]
    tunnel = state.get("tunnel", {})
    tclass = "green" if tunnel.get("ok") else "red"
    out.append('<p>tunnel (ssh-master): <span class="%s">%s</span></p>'
               % (tclass, esc(tunnel.get("ssh_master", "?"))))
    out.append("<table><tr><th></th><th>site</th><th>node</th>"
               "<th>msgs/s 1090</th><th>msgs/s 978</th><th>aircraft</th>"
               "<th>hub ingest</th><th>tunnel</th><th>last seen</th></tr>")
    now = state.get("updated") or time.time()
    for row in state.get("sites", []):
        cls = row["status"]
        ports = " ".join("%s:%s" % (p, "open" if ok else "closed")
                         for p, ok in sorted(row["ports"].items()))
        last = row.get("last_advance")
        last_txt = "%ds ago" % int(now - last) if last else "never"
        out.append(
            '<tr><td class="dot %s">%s</td><td>%s<br><small>%s</small></td>'
            "<td>%s<br><small>%s</small></td><td>%s</td><td>%s</td>"
            "<td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                cls, dot[cls], esc(row["name"]), esc(row["id"]),
                "up" if row["node_up"] else "DOWN", esc(ports),
                "?" if row["rate_1090"] is None else row["rate_1090"],
                esc(row["rate_978"]) if row["dual_band"] else "n/a",
                "?" if row["aircraft"] is None else row["aircraft"],
                "ok" if row["ingest_ok"] else "STALE",
                "ok" if row.get("tunnel_ok") else "DOWN",
                esc(last_txt),
            ))
    out.append("</table>")
    events = state.get("hub", {}).get("watchdog_recent") or []
    if events:
        out.append("<h2>usbip-watchdog (last hour)</h2><pre>%s</pre>"
                   % esc("\n".join(events)))
    out.append("<p><small>updated %s — refreshes every 30s</small></p>"
               % esc(time.strftime("%Y-%m-%d %H:%M:%S %Z",
                                   time.localtime(now))))
    out.append("</body></html>")
    return "".join(out)


class Handler(BaseHTTPRequestHandler):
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
    threading.Thread(target=collector_loop, daemon=True).start()
    server = ThreadingHTTPServer((BIND, PORT), Handler)
    print("adsb-status listening on %s:%s" % (BIND, PORT), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
