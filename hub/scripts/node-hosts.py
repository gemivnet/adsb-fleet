#!/usr/bin/env python3
"""Keep the nodes' tailnet addresses in /etc/hosts.

The hub does not use the tailnet's DNS, so nothing else resolves NODE_HOST.
The addresses come from the local tailscaled. A node it does not know keeps the
line it had. Run as root by adsb-node-hosts.timer and by hub/install.sh.
"""
import ipaddress
import json
import os
import pathlib
import re
import subprocess
import sys

CONFIG = pathlib.Path(os.environ.get("ADSB_FLEET_DIR", "/etc/adsb-fleet"))
HOSTS = pathlib.Path(os.environ.get("ADSB_HOSTS_FILE", "/etc/hosts"))
BEGIN, END = "# BEGIN adsb-fleet nodes", "# END adsb-fleet nodes"


def wanted():
    """NODE_HOST of every site."""
    names = []
    for f in sorted((CONFIG / "sites.d").glob("*.env")):
        m = re.search(r"^NODE_HOST=[\"']?([A-Za-z0-9.-]+)", f.read_text(), re.M)
        if m:
            names.append(m.group(1).lower())
    return names


def known(status):
    """Full tailnet name -> IPv4 address."""
    out = {}
    for peer in (status.get("Peer") or {}).values():
        for ip in peer.get("TailscaleIPs") or []:
            if ipaddress.ip_address(ip).version == 4:
                out[peer.get("DNSName", "").rstrip(".").lower()] = ip
    return out


def update(text, names, addresses):
    """The hosts file with our block brought up to date."""
    m = re.search(r"^%s\n(.*?)^%s\n" % (BEGIN, END), text, re.M | re.S)
    old = dict(reversed(line.split()) for line in m.group(1).splitlines()) if m else {}
    if m:
        text = text[:m.start()] + text[m.end():]
    lines = ["%s %s\n" % (ip, n) for n in names for ip in [addresses.get(n) or old.get(n)] if ip]
    if not lines:
        return text
    if text and not text.endswith("\n"):
        text += "\n"
    return text + BEGIN + "\n" + "".join(lines) + END + "\n"


def main():
    status = json.loads(subprocess.run(["tailscale", "status", "--json"], check=True,
                                       capture_output=True, timeout=20).stdout)
    before = HOSTS.read_text()
    after = update(before, wanted(), known(status))
    if after != before:
        new = HOSTS.with_name(HOSTS.name + ".adsb-new")
        new.write_text(after)
        new.chmod(0o644)
        new.replace(HOSTS)
        print("node addresses updated in %s" % HOSTS)


if __name__ == "__main__":
    sys.exit(main())
