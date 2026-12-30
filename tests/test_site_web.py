"""Each remote site can have a map of its own on the aggregation server."""
import os
import pathlib
import subprocess

import pytest

HUB = pathlib.Path(__file__).resolve().parent.parent / "hub"
SITE = """SITE_ID=%s
SITE_INDEX=%d
SITE_NAME="Example"
SITE_LAT=40.123456
SITE_LON=-100.987654
SITE_ALT_M=700
SITE_UUID=00000000-0000-0000-0000-000000000000
NODE_HOST=node.example
%s
"""


@pytest.fixture
def run(tmp_path):
    (tmp_path / "sites.d").mkdir()
    hub_env = "TUNNEL_USER=u\nREMOTE_HOST=h\nREMOTE_PORT=22\nVPN_IP=192.0.2.1\nSTATUS_FORWARD=%s\n"

    def go(script, *args, sites=(), status="false", **env):
        (tmp_path / "hub.env").write_text(hub_env % status)
        for name, index, extra in sites:
            (tmp_path / "sites.d" / (name + ".env")).write_text(SITE % (name, index, extra))
        return subprocess.run(["bash", str(HUB / script), *args], capture_output=True, text=True, env={
            **os.environ, "ADSB_FLEET_DIR": str(tmp_path),
            "ADSB_FLEET_LIB": str(HUB / "scripts/fleet-lib.sh"), **env})
    return go


TWO = [("barn", 1, "SITE_WEB_REMOTE_PORT=8010"), ("hangar", 2, "")]


def test_tunnel_carries_only_the_maps_asked_for(run):
    out = run("scripts/gen-ssh-master.sh", "-", sites=TWO).stdout
    assert "-R 192.0.2.1:8010:127.0.0.1:8101" in out
    assert "-R 192.0.2.1:8008:127.0.0.1:80 " in out
    assert out.count(" -R ") == 2


@pytest.mark.parametrize("port,status", [("8008", "false"), ("8009", "true"), ("8010", "false")])
def test_a_port_used_twice_is_refused(run, port, status):
    sites = [("barn", 1, "SITE_WEB_REMOTE_PORT=8010"), ("hangar", 2, "SITE_WEB_REMOTE_PORT=" + port)]
    got = run("scripts/gen-ssh-master.sh", "-", sites=sites, status=status)
    assert got.returncode and "used twice" in got.stderr


def test_a_port_must_be_a_number(run):
    got = run("scripts/gen-site-web.sh", sites=[("barn", 1, "SITE_WEB_REMOTE_PORT='1 -R 2'")])
    assert "must be a port number" in got.stderr


def test_a_map_shows_its_own_site_only(run):
    out = run("scripts/gen-site-web.sh", sites=TWO).stdout
    assert '== "127.0.0.1:8101"' in out and "8102" not in out
    assert "/run/readsb" not in out and "globe_history" not in out


def test_public_site_hands_readsb_a_rounded_position(run, tmp_path):
    fake = tmp_path / "readsb"
    fake.write_text('#!/bin/sh\necho "$@"\n')
    fake.chmod(0o755)
    script = tmp_path / "ingest.sh"
    script.write_text((HUB / "ingest/readsb_ingest.sh").read_text().replace("/run/adsb-ingest", str(tmp_path / "run")))
    out = {s: run(str(script), s, sites=TWO, READSB_BIN=str(fake)).stdout for s in ("barn", "hangar")}
    assert "--lat 40.12 --lon -100.99 " in out["barn"]
    assert "40.123456" in out["hangar"]
    assert (tmp_path / "run/barn/uuid").stat().st_mode & 0o077 == 0
