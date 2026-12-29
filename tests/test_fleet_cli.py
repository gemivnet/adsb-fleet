import importlib.machinery
import importlib.util
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
LIB = ROOT / "hub/scripts/fleet-lib.sh"


@pytest.fixture
def fleet(tmp_path, monkeypatch):
    loader = importlib.machinery.SourceFileLoader("fleet_cli", str(ROOT / "fleet"))
    spec = importlib.util.spec_from_loader("fleet_cli", loader)
    mod = importlib.util.module_from_spec(spec)
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    loader.exec_module(mod)
    mod.NODES, mod.SITES, mod.BUILD = tmp_path / "nodes", tmp_path / "sites.d", tmp_path / "build"
    return mod


def new(fleet, monkeypatch, **over):
    a = dict(id="hangar", name="Bob's \"big\" hangar $HOME", lat="40.5", lon="-100.25", alt="700", dual="y",
             timezone="UTC", tailnet="tail1234.ts.net", wifi="Host Net", wifi_password="p$a's \"x\" #1",
             wifi_country="HU", ts_key="tskey-auth-test") | over
    argv = ["fleet", "new"] + ["--%s=%s" % (k.replace("_", "-"), v) for k, v in a.items()]
    monkeypatch.setattr(sys, "argv", argv)
    fleet.main()


def test_new_writes_both_files(fleet, monkeypatch):
    new(fleet, monkeypatch)
    node, hub = fleet.read_env(fleet.NODES / "hangar.env"), fleet.read_env(fleet.SITES / "hangar.env")
    assert node["WIFI_PSK"] == "p$a's \"x\" #1" and node["SITE_DUAL_BAND"] == "true"
    assert hub["NODE_HOST"] == "adsb-hangar.tail1234.ts.net" and hub["SITE_INDEX"] == "1"
    assert "TS_AUTHKEY" not in hub and "WIFI_PSK" not in hub
    assert (fleet.NODES / "hangar.env").stat().st_mode & 0o77 == 0


def test_bash_reads_the_same_values(fleet, monkeypatch):
    new(fleet, monkeypatch)
    out = subprocess.run(["bash", "-c", 'source "$1"; printf "%s|%s" "$SITE_NAME" "$WIFI_PSK"', "_",
                          str(fleet.NODES / "hangar.env")], capture_output=True, text=True, check=True).stdout
    assert out == "Bob's \"big\" hangar $HOME|p$a's \"x\" #1"
    out = subprocess.run(["bash", "-c", 'source "$1"; load_site_env hangar; echo "$SITE_INGEST_PORT $SITE_DIRECT_CONNECT"',
                          "_", str(LIB)], capture_output=True, text=True, check=True,
                         env={"PATH": "/usr/bin:/bin", "ADSB_FLEET_DIR": str(fleet.SITES.parent)}).stdout
    assert out.split() == ["32011", "true"]


def test_index_counts_up_and_ids_are_unique(fleet, monkeypatch):
    new(fleet, monkeypatch)
    new(fleet, monkeypatch, id="barn", wifi="", wifi_password="")
    assert fleet.read_env(fleet.SITES / "barn.env")["SITE_INDEX"] == "2"
    new(fleet, monkeypatch, id="home", dual="n")
    assert fleet.read_env(fleet.SITES / "home.env")["SITE_INDEX"] == "0"
    with pytest.raises(SystemExit):
        new(fleet, monkeypatch)


@pytest.mark.parametrize("bad", [{"id": "Bad Name"}, {"lat": "95"}, {"ts_key": "nope"}, {"tailnet": "x"},
                                 {"wifi_password": ""}, {"wifi_country": "usa"}, {"id": "home"}])
def test_bad_answers_are_refused(fleet, monkeypatch, bad):
    with pytest.raises(SystemExit):
        new(fleet, monkeypatch, **bad)
    assert not list(fleet.SITES.glob("*.env"))
