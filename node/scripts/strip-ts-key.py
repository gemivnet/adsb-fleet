#!/usr/bin/env python3
"""Take the Tailscale key out of the card's cloud-init user-data.

    strip-ts-key.py /boot/firmware/user-data

Only the TS_AUTHKEY line inside the embedded site.env goes. WiFi settings stay:
cloud-init may need them again, and a node without network cannot be helped
from far away.
"""
import base64
import os
import re
import sys

path = sys.argv[1]
with open(path, "rb") as f:
    text = f.read()
m = re.search(rb"- path: /etc/adsb-node/site\.env\n(?:    (?!content:).*\n)*    content: (\S+)", text)
if not m:
    sys.exit("strip-ts-key: no site.env in %s, left as it is" % path)
env = base64.b64decode(m[1], validate=True)
clean = re.sub(rb"(?m)^TS_AUTHKEY=.*\n?", b"", env)
if clean != env:
    with open(path + ".new", "wb") as f:
        f.write(text[:m.start(1)] + base64.b64encode(clean) + text[m.end(1):])
        f.flush()
        os.fsync(f.fileno())
    os.replace(path + ".new", path)
    os.sync()
