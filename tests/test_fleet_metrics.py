import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent


def load(rel):
    spec = importlib.util.spec_from_file_location(pathlib.Path(rel).stem.replace("-", "_"), ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


fleet = load("hub/scripts/fleet-metrics.py")
node = load("node/scripts/node-metrics.py")

PING = """20 packets transmitted, 19 received, 5% packet loss, time 3815ms
rtt min/avg/max/mdev = 23.570/36.906/67.318/12.284 ms
"""


def test_ping():
    assert fleet.parse_ping(PING) == {
        "adsb_site_ping_loss_ratio": 0.05,
        "adsb_site_ping_avg_ms": 36.906, "adsb_site_ping_max_ms": 67.318}


def test_ping_dead_node_has_loss_but_no_latency():
    assert fleet.parse_ping("20 packets transmitted, 0 received, 100% packet loss") == {
        "adsb_site_ping_loss_ratio": 1.0}
    assert fleet.parse_ping("") == {}


def test_only_known_plain_numbers_pass():
    text = ("readsb_sdr_gain 38.6\nreadsb_signal_noise -30.9\nevil 1\n"
            'readsb_distance_max{site="other"} 5\nreadsb_messages_valid NaN\n'
            "readsb_aircraft_with_position 1 2\n")
    assert fleet.pick(text, fleet.RADIO) == {
        "adsb_site_gain_db": 38.6, "adsb_site_noise_dbfs": -30.9}


def test_render_groups_by_metric_and_escapes_name():
    out = fleet.render([("home", 'Ho"me', {"adsb_site_up": 1}),
                        ("hangar", "HANGAR", {"adsb_site_up": 0})], 7)
    assert 'adsb_site_info{adsb_site="home",name="Home"} 1' in out
    assert '# TYPE adsb_site_up gauge\nadsb_site_up{adsb_site="home"} 1\nadsb_site_up{adsb_site="hangar"} 0' in out
    assert "adsb_fleet_sites 2" in out


def test_wifi_signal():
    head = "Inter-| sta-|\n face | tus |\n"
    assert node.wifi_dbm(head + " wlan0: 0000   70.  -36.  -256  0 0\n") == -36
    assert node.wifi_dbm(head) is None


def test_every_node_metric_is_known_to_the_hub():
    assert {"adsb_node_" + k for k in node.collect()} <= set(fleet.NODE)


def test_speed_result_is_passed_on_and_known_to_the_hub(tmp_path, monkeypatch):
    f = tmp_path / "speed.json"
    f.write_text('{"speed_down_mbps": 38.1, "junk": 1}')
    monkeypatch.setattr(node, "SPEED", str(f))
    got = node.collect()
    assert got["speed_down_mbps"] == 38.1 and "junk" not in got
    assert {"adsb_node_" + k for k in node.SPEED_KEYS} <= set(fleet.NODE)
