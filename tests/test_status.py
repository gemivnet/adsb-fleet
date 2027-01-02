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


def test_chosen_networks():
    ags = [{"id": "adsbx"}, {"id": "adsblol"}]
    ids = lambda *w: [a["id"] for a in status.chosen(ags, w)]  # noqa: E731
    assert ids() == []
    assert ids("all") == ["adsbx", "adsblol"]
    assert ids("all", "-adsbx") == ["adsblol"]
    assert ids("adsblol") == ["adsblol"]


def test_shell_and_page_pick_the_same_networks(tmp_path):
    import shutil
    import subprocess
    root = pathlib.Path(__file__).resolve().parent.parent
    shutil.copy(root / "hub/ingest/aggregators.conf", tmp_path)
    (tmp_path / "sites.d").mkdir()
    write_env(tmp_path / "sites.d", "x.env",
              'SITE_ID=x\nSITE_INDEX=3\nSITE_FEEDS="all -adsbx -squawk"\n')
    out = subprocess.run(
        ["bash", "-ec", ". %s; load_site_env x; site_feeds; echo $SITE_FEED_PORT"
         % (root / "hub/scripts/fleet-lib.sh")],
        env={"ADSB_FLEET_DIR": str(tmp_path), "PATH": "/usr/bin:/bin"},
        capture_output=True, text=True, check=True).stdout.splitlines()
    status.CONFIG_DIR = tmp_path
    mine = status.chosen(status.load_aggregators(), ["all", "-adsbx", "-squawk"])
    assert [line.split("|")[0] for line in out[:-1]] == [a["id"] for a in mine]
    assert len(mine) > 5 and out[-1] == "32033"


def test_parse_ss():
    got = status.parse_ss(
        '0 0 10.0.0.4:5000 1.2.3.4:30004 cgroup:/system.slice/system-readsb\\x2dfeed.slice/'
        'readsb-feed@home.service\n'
        "\t cubic bytes_sent:1234 bytes_acked:1200\n"
        "0 0 [::ffff:10.0.0.4]:80 [::ffff:5.6.7.8]:443\n")
    assert got[0] == {"unit": "readsb-feed@home.service", "ip": "1.2.3.4", "port": 30004, "sent": 1234}
    assert got[1]["ip"] == "5.6.7.8" and got[1]["unit"] == ""


def test_parse_mlat_log():
    ok = "Server:   ready         0.0 kB/s from server\npeer_count:  78 outlier_percent: 0.0\n"
    assert status.parse_mlat_log(ok) == {"connected": True, "peers": 78}
    assert status.parse_mlat_log(ok + "Disconnected from x\n")["connected"] is False
    assert status.parse_mlat_log("")["connected"] is False


def test_seen_counts_each_airframe_once_a_day():
    status._SEEN.update(day="", sites={})
    status.note_seen("a", ["abc123", "~ffffff"], 1_800_000_000)
    status.note_seen("a", ["abc123", "def456"], 1_800_000_010)
    assert len(status._SEEN["sites"]["a"]) == 2
    status.note_seen("a", ["abc123"], 1_800_000_000 + 86400)
    assert len(status._SEEN["sites"]["a"]) == 1


def test_render_escapes_and_shows_offline_site():
    feed = {"id": "x", "name": "Net", "url": "javascript:alert(1)", "state": "waiting",
            "detail": '"><b>', "planes": None, "kbps": None, "mlat": None, "since": None}
    row = _row(id="a", name="<b>A</b>", status="red", node_up=False, aircraft=None,
               rate_1090=None, last_advance=None, ports={"30005": False}, units={},
               tunnel_ok=True, pi={}, feeds=[feed])
    page = status.render({"sites": [row], "updated": 1000.0})
    assert "<b>" not in page and "javascript:" not in page
    assert "Offline" in page and "The Pi does not answer." in page


def test_link_quality_reads_only_its_own_site():
    text = ('adsb_site_ping_avg_ms{adsb_site="home"} 12.5\n'
            'adsb_site_ping_avg_ms{adsb_site="home-2"} 99\n'
            'adsb_site_direct_connection{adsb_site="home"} 0\n')
    got = status.link_quality(text, "home")
    assert got == {"ping_avg_ms": 12.5, "direct_connection": 0.0}
    facts = status.health_facts(_row(aircraft=1, rate_1090=1.0, link=got, pi={}), 1000.0)
    assert ("Latency to hub", "12 ms (relayed)", "") in facts


def test_a_pi_with_a_dead_receiver_still_shows_its_health():
    row = _row(id="a", name="A", status="red", node_up=False, pi_up=True, aircraft=None, rate_1090=None,
               last_advance=None, ports={"30005": False, "30978": True}, units={}, tunnel_ok=True,
               pi={"temperature_celsius": 41.0}, link={"ping_avg_ms": 12.0}, feeds=[])
    page = status.render({"sites": [row], "updated": 1000.0})
    assert "Pi online, receiver down" in page and "Offline" not in page
    assert "The 1090 MHz receiver does not answer." in page
    assert "41 °C" in page and "Latency to hub" in page
    row["ports"]["30978"] = False
    assert "The Pi is on, but its receivers do not answer." in status.render({"sites": [row], "updated": 1000.0})


def test_poll_reads_the_pi_when_only_its_web_server_answers(monkeypatch):
    asked = []
    monkeypatch.setattr(status, "tcp_open", lambda host, port: port == 8504)
    monkeypatch.setattr(status, "unit_active", lambda unit: "active")
    monkeypatch.setattr(status, "fetch_text", lambda url: asked.append(url) or "adsb_node_load1 0.5\n")
    row = status.poll_site({"id": "z", "index": 1, "name": "Z", "dual_band": True, "direct_connect": True,
                            "node_host": "node.example", "local_sink_port": 1, "feeds": [],
                            "ingest_json": "/nonexistent"}, 1000.0)
    assert row["status"] == "red" and row["pi_up"] and row["pi"] == {"load1": 0.5}
    assert [u.rsplit("/", 1)[1] for u in asked] == ["node.prom"]    # not the radio's old numbers


def test_the_tunnel_counts_only_with_this_sites_open_connection():
    home = {"id": "home", "direct_connect": False, "local_sink_port": 29004}
    mom = {"id": "mom", "direct_connect": True, "local_sink_port": 29012}
    socks = status.parse_ss(
        "0 0 127.0.0.1:44336 127.0.0.1:29004 cgroup:/system.slice/system-ssh\\x2dforward.slice/ssh-forward@home.service\n"
        "\t cubic bytes_sent:1640 bytes_acked:1641\n"
        "0 0 127.0.0.1:29012 127.0.0.1:40878 cgroup:/system.slice/ssh-master.service\n"
        "\t cubic bytes_sent:5\n")
    assert status.sink_sent(home, socks) == 1640
    assert status.sink_sent(mom, socks) is None     # ssh's own end is not enough


def test_a_remote_stream_that_stops_reaching_the_hub_is_noticed(tmp_path):
    f = tmp_path / "aircraft.json"
    site = {"id": "far", "index": 1, "ingest_json": str(f)}
    now = status.time.time()

    def at(t, messages, node_moving=True):
        f.write_text('{"messages": %d, "aircraft": []}' % messages)
        status.os.utime(f, (t, t))
        return status.ingest_ok(site, node_moving, t)

    assert at(now, 100) and at(now + 15, 200)
    late = now + 15 + status.STALE_AFTER + 1
    assert at(late, 200, node_moving=False)     # nothing in the sky: not the hub's fault
    assert not at(late + 1, 200)                # the node hears planes, the hub gets none
    assert at(late + 15, 260)


def test_numbers_say_which_radio_they_belong_to():
    pi = {"gain_db": 37.2, "noise_dbfs": -30.4, "dropped": 0}
    row = _row(aircraft=1, rate_1090=1.0, pi=pi, dual_band=True, ports={"30005": True, "30978": True})
    facts = {f[0]: f[1] for f in status.health_facts(row, 1000.0)}
    assert facts["1090 gain"] == "37.2 dB" and facts["1090 noise"] == "-30.4 dBFS"
    assert facts["978 receiver"] == "Running" and "Radio gain" not in facts
    row["ports"]["30978"] = False
    assert ("978 receiver", "Not running", "bad") in status.health_facts(row, 1000.0)
    row["dual_band"] = False
    facts = {f[0] for f in status.health_facts(row, 1000.0)}
    assert {"Radio gain", "Noise", "Samples dropped"} <= facts and "978 receiver" not in facts
