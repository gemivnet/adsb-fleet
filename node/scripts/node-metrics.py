#!/usr/bin/env python3
"""Write this node's own health as Prometheus text next to readsb's stats.

Runs every minute from cron. The file lands in /run/readsb, which tar1090
already serves on port 8504 (/data/node.prom), so the hub can read it without
another open port. Values that cannot be read are left out, never guessed.
"""
import glob
import json
import os
import pathlib
import re
import subprocess

OUT = pathlib.Path("/run/readsb/node.prom")
SPEED = "/var/lib/adsb-node/speed.json"     # written daily by node-speedtest.py
SPEED_KEYS = ("speed_down_mbps", "speed_up_mbps", "internet_ping_ms", "speed_tested_seconds")


def run(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def read(path):
    try:
        return pathlib.Path(path).read_text()
    except OSError:
        return ""


def wifi_dbm(text):
    """Signal level of the first interface in /proc/net/wireless, or None."""
    for line in text.splitlines()[2:]:
        f = line.split()
        if len(f) > 3:
            return float(f[3])
    return None


def collect():
    m = {}
    if t := read("/sys/class/thermal/thermal_zone0/temp").strip():
        m["temperature_celsius"] = int(t) / 1000
    if u := read("/proc/uptime").split():
        m["uptime_seconds"] = float(u[0])
    if l := read("/proc/loadavg").split():
        m["load1"] = float(l[0])
    if a := re.search(r"MemAvailable:\s+(\d+)", read("/proc/meminfo")):
        m["memory_available_bytes"] = int(a.group(1)) * 1024
    st = os.statvfs("/")
    m["disk_free_ratio"] = round(st.f_bavail / st.f_blocks, 4)
    m["disk_read_only"] = int(bool(st.f_flag & os.ST_RDONLY))
    if (w := wifi_dbm(read("/proc/net/wireless"))) is not None:
        m["wifi_signal_dbm"] = w
    if any(read(p).strip() == "rpi_volt" for p in glob.glob("/sys/class/hwmon/*/name")):
        # Logged by the kernel each time the supply sags; counts since boot.
        m["undervoltage_events"] = run("dmesg").count("Undervoltage detected")
    m["clock_synced"] = int(os.path.exists("/run/systemd/timesync/synchronized"))
    m["reboot_required"] = int(os.path.exists("/run/reboot-required"))
    if (n := run("systemctl", "show", "readsb", "-p", "NRestarts", "--value").strip()).isdigit():
        m["readsb_restarts"] = int(n)
    try:
        speed = json.loads(read(SPEED) or "{}")
    except ValueError:
        speed = {}
    m.update({k: speed[k] for k in SPEED_KEYS if k in speed})
    return m


def main():
    if not OUT.parent.is_dir():
        return  # readsb is not running; the hub reports that by itself
    tmp = OUT.with_suffix(".new")
    tmp.write_text("".join("adsb_node_%s %s\n" % kv for kv in sorted(collect().items())))
    tmp.chmod(0o644)
    tmp.replace(OUT)


if __name__ == "__main__":
    main()
