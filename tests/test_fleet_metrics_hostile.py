"""The metrics job reads the nodes too."""
import json
import time

from test_fleet_metrics import fleet as metrics
from test_status_hostile import serve, trickle

NODE = "127.0.0.79"


def test_values_that_are_not_finite_are_dropped():
    assert metrics.pick("a 1e999\nb -1e999\nc 2\n", {"a": "a", "b": "b", "c": "c"}) == {"c": 2.0}


def test_slow_node_is_cut_off(monkeypatch):
    monkeypatch.setattr(metrics, "TIMEOUT", 1)
    srv = serve(NODE, {"stats.prom": trickle(b"HTTP/1.0 200 OK\r\n\r\n")})
    try:
        start = time.monotonic()
        assert metrics.fetch("http://%s:8504/data/stats.prom" % NODE) == ""
        assert time.monotonic() - start < 3
    finally:
        srv.shutdown()
        srv.server_close()


def test_one_broken_site_keeps_the_others(tmp_path, monkeypatch):
    rows = [{"id": "bad", "name": "bad"},
            {"id": "good", "name": "good", "status": "green", "node_up": True, "ingest_ok": True, "tunnel_ok": True}]
    monkeypatch.setattr(metrics, "fetch", lambda url, limit=0: json.dumps({"sites": rows}))
    monkeypatch.setattr(metrics, "node_hosts", dict)
    monkeypatch.setattr(metrics, "direct_paths", dict)
    monkeypatch.setattr(metrics, "OUT", tmp_path / "f.prom")
    monkeypatch.setattr(metrics, "RECEIVER", tmp_path / "none.json")
    metrics.main()
    text = (tmp_path / "f.prom").read_text()
    assert 'adsb_site_status{adsb_site="good"} 2' in text


def test_hub_readsb_version(tmp_path, monkeypatch):
    p = tmp_path / "receiver.json"
    monkeypatch.setattr(metrics, "RECEIVER", p)
    p.write_text('{"version": "3.16.21 wiedehopf git: 3219318 (x)"}')
    assert metrics.readsb_version() == "3.16.21"
    text = metrics.render([], 1, version="3.16.21")
    assert 'adsb_hub_readsb_info{version="3.16.21"} 1' in text
    for bad in ('{"version": "\\"} 1\\nevil 1"}', "[]", "{", '{"version": 5}'):
        p.write_text(bad)
        assert metrics.readsb_version() == ""


def test_a_site_file_we_may_not_read_is_skipped(tmp_path, monkeypatch):
    (tmp_path / "sites.d").mkdir()
    (tmp_path / "sites.d/a.env").write_text("SITE_ID=a\nNODE_HOST=h\n")
    (tmp_path / "sites.d/b.env").mkdir()
    monkeypatch.setattr(metrics, "CONFIG_DIR", tmp_path)
    assert metrics.node_hosts() == {"a": "h"}
