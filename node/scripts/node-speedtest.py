#!/usr/bin/env python3
"""Measure this node's internet connection once a day.

Downloads 10 MB and uploads 4 MB to Cloudflare's speed test and pings 1.1.1.1:
about 0.4 GB a month of the host's data. node-metrics.py passes the result on.
A test that fails writes nothing, so an old result shows its age.
"""
import json
import pathlib
import re
import subprocess
import time

OUT = pathlib.Path("/var/lib/adsb-node/speed.json")
URL = "https://speed.cloudflare.com"
DOWN, UP = 10_000_000, 4_000_000


def curl(what, *args, data=None):
    """Average Mbit/s of one transfer, or None. Too slow to finish still counts."""
    r = subprocess.run(
        ["curl", "-sS", "-m", "30", "-o", "/dev/null",
         "-w", "%%{http_code} %%{speed_%s}" % what, *args],
        input=data, capture_output=True, timeout=40)
    code, speed = r.stdout.decode().split()
    if code != "200" and r.returncode != 28:
        return None
    return round(float(speed) * 8 / 1e6, 1) or None


def ping_ms(text):
    m = re.search(r"= [\d.]+/([\d.]+)/", text)
    return float(m.group(1)) if m else None


def main():
    got = {
        "internet_ping_ms": ping_ms(subprocess.run(
            ["ping", "-q", "-c", "10", "-i", "0.3", "1.1.1.1"],
            capture_output=True, text=True, timeout=30).stdout),
        "speed_down_mbps": curl("download", "%s/__down?bytes=%d" % (URL, DOWN)),
        "speed_up_mbps": curl("upload", "--data-binary", "@-", URL + "/__up", data=bytes(UP)),
    }
    if got["speed_down_mbps"] is None and got["speed_up_mbps"] is None:
        raise SystemExit("node-speedtest: no transfer worked")
    got["speed_tested_seconds"] = int(time.time())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".new")
    tmp.write_text(json.dumps({k: v for k, v in got.items() if v is not None}))
    tmp.replace(OUT)


if __name__ == "__main__":
    main()
