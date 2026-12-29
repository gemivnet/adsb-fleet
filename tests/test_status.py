"""Tests for the pure logic in hub/status/adsb-status.py."""
import importlib.util
import pathlib

import pytest

_SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "hub" / "status" / "adsb-status.py"
_spec = importlib.util.spec_from_file_location("adsb_status", _SCRIPT)
status = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(status)


def write_env(tmp_path, name, content):
    p = tmp_path / name
    p.write_text(content)
    return p


def test_parse_env_file(tmp_path):
    p = write_env(tmp_path, "x.env", """
# a comment
SITE_ID=hangar
SITE_NAME="Example Hangar"
SITE_INDEX=1   # trailing comment
EMPTY=
""")
    env = status.parse_env_file(p)
    assert env["SITE_ID"] == "hangar"
    assert env["SITE_NAME"] == "Example Hangar"
    assert env["SITE_INDEX"] == "1"
    assert env["EMPTY"] == ""


def test_load_site_derived_ports(tmp_path):
    p = write_env(tmp_path, "hangar.env",
                  "SITE_ID=hangar\nSITE_INDEX=1\nSITE_DUAL_BAND=true\n"
                  "NODE_HOST=adsb-hangar\n")
    site = status.load_site(p)
    assert site["local_sink_port"] == 29011
    assert site["dual_band"] is True
    assert site["ingest_json"] == "/run/adsb-ingest/hangar/aircraft.json"


def test_load_site_home_overrides(tmp_path):
    p = write_env(tmp_path, "home.env",
                  "SITE_ID=home\nSITE_INDEX=0\nNODE_HOST=localhost\n"
                  "SITE_LOCAL_SINK_PORT=29004\n")
    site = status.load_site(p)
    assert site["local_sink_port"] == 29004      # grandfathered, not 29010
    assert site["ingest_json"] == "/run/readsb/aircraft.json"


def test_compute_rate_advancing():
    prev = {"messages": 1000, "time": 100.0, "last_advance": 100.0}
    rate, last = status.compute_rate(prev, 1150, 110.0)
    assert rate == pytest.approx(15.0)
    assert last == 110.0


def test_compute_rate_stuck_keeps_old_last_advance():
    prev = {"messages": 1000, "time": 100.0, "last_advance": 90.0}
    rate, last = status.compute_rate(prev, 1000, 115.0)
    assert rate == 0.0
    assert last == 90.0          # counter did not move


def test_compute_rate_counter_reset():
    # readsb restart: counter goes backwards -> no bogus negative rate
    prev = {"messages": 99999, "time": 100.0, "last_advance": 100.0}
    rate, last = status.compute_rate(prev, 12, 115.0)
    assert rate is None


def test_compute_rate_no_data():
    rate, last = status.compute_rate({"last_advance": 50.0}, None, 115.0)
    assert rate is None
    assert last == 50.0


def _row(**kw):
    row = {
        "node_up": True, "services_ok": True, "ingest_ok": True,
        "last_advance": 995.0,
    }
    row.update(kw)
    return row


def test_classify_green():
    assert status.classify(_row(), 1000.0) == "green"


def test_classify_amber_stale():
    # listed-but-silent: reachable, services fine, counter stuck too long
    now = 1000.0
    assert status.classify(
        _row(last_advance=now - status.STALE_AFTER - 1), now) == "amber"


def test_classify_amber_ingest_stale():
    assert status.classify(_row(ingest_ok=False), 1000.0) == "amber"


def test_classify_red_node_down():
    assert status.classify(_row(node_up=False), 1000.0) == "red"


def test_classify_red_service_down():
    assert status.classify(_row(services_ok=False), 1000.0) == "red"


def test_direct_connect_defaults(tmp_path):
    remote = write_env(tmp_path, "r.env", "SITE_ID=r\nSITE_INDEX=1\n")
    home = write_env(tmp_path, "h.env", "SITE_ID=home\nSITE_INDEX=0\n")
    assert status.load_site(remote)["direct_connect"] is True
    assert status.load_site(home)["direct_connect"] is False
