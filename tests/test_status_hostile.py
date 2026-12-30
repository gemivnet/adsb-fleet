"""A node is in someone else's house: whatever it sends, the page stays up and
the other sites stay on it."""
import json
import pathlib
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from test_status import status

BAD, GOOD = "127.0.0.77", "127.0.0.78"
GOOD_AC = {"messages": 10, "aircraft": [{"hex": "abc123", "lat": 1}]}


def serve(host, files):
    """files: {name: bytes | callable(handler)} under /data/ on port 8504."""
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            got = files.get(self.path.rsplit("/", 1)[-1])
            if got is None:
                self.send_error(404)
            elif callable(got):
                got(self)
            else:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(got)

        def log_message(self, *args):
            pass

    class Server(ThreadingHTTPServer):
        daemon_threads = True

        def handle_error(self, *args):
            pass

    srv = Server((host, 8504), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def site(name, host, index):
    return {"id": name, "index": index, "name": name, "dual_band": False, "direct_connect": True,
            "node_host": host, "local_sink_port": 1, "feeds": [], "ingest_json": "/nonexistent"}


@pytest.fixture
def fleet(tmp_path, monkeypatch):
    servers = []
    monkeypatch.setattr(status, "tcp_open", lambda h, p: True)
    monkeypatch.setattr(status, "unit_active", lambda u: "active")
    monkeypatch.setattr(status, "run", lambda *a: "")
    monkeypatch.setattr(status, "HTTP_TIMEOUT", 1)
    monkeypatch.setattr(status, "SEEN_FILE", tmp_path / "seen.json")
    monkeypatch.setattr(status, "METRICS_FILE", tmp_path / "none.prom")
    monkeypatch.setattr(status, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(status, "load_sites", lambda: [site("bad", BAD, 1), site("good", GOOD, 2)])
    status._PREV.clear()
    status._SEEN.update(day="", sites={})
    servers.append(serve(GOOD, {"aircraft.json": json.dumps(GOOD_AC).encode(),
                                "node.prom": b"adsb_node_load1 0.5\n"}))

    def sweep(**files):
        servers.append(serve(BAD, {k.replace("_", "."): v for k, v in files.items()}))
        status.collect()
        status.collect()
        rows = {r["id"]: r for r in status.STATE["sites"]}
        # what the handler does with it
        json.dumps(status.STATE, allow_nan=False)
        page = status.render(status.STATE)
        assert rows["good"]["aircraft"] == 1 and rows["good"]["messages"] == 10
        assert rows["good"]["pi"] == {"load1": 0.5}
        assert "<h2>good</h2>" in page and "<h2>bad</h2>" in page
        return rows["bad"], page

    yield sweep
    for s in servers:
        s.shutdown()
        s.server_close()


@pytest.mark.parametrize("body", [
    b"[]", b"7", b'"x"', b"null", b"{", b"\xff\xfe",
    b"[" * 100_000 + b"]" * 100_000,
    b'{"messages": "lots", "aircraft": []}',
    b'{"messages": [1], "aircraft": 5}',
    b'{"messages": NaN, "aircraft": null}',
    b'{"messages": 1e999, "aircraft": {"a": 1}}',
    b'{"messages": -5, "aircraft": [1, null, "x", []]}',
    b'{"messages": ' + b"9" * 400 + b', "aircraft": []}',
    b'{"messages": 1, "aircraft": [{"hex": 5}, {"hex": ["a"]}, {"hex": null, "type": []}]}',
    b"{}",
])
def test_hostile_aircraft_json(fleet, body):
    bad, _ = fleet(aircraft_json=body)
    assert bad["messages"] is None or 0 <= bad["messages"] < 10**15
    assert bad["seen_today"] == 0


def test_only_real_addresses_are_counted(fleet):
    planes = [{"hex": "x" * 1000}, {"hex": "<b>"}, {"hex": "abc123"}, {"hex": "~abc123"}]
    bad, _ = fleet(aircraft_json=json.dumps({"messages": 1, "aircraft": planes}).encode())
    assert bad["seen_today"] == 1


@pytest.mark.parametrize("line", [
    "1.2.3", "...", "-.", "1e999", "-1e999", "1" * 400, "1e300", "NaN", "e5", "<b>",
])
def test_hostile_prom_values(fleet, line):
    names = ["adsb_node_" + n for n in (
        "temperature_celsius", "undervoltage_events", "wifi_signal_dbm", "load1",
        "memory_available_bytes", "disk_free_ratio", "uptime_seconds", "speed_tested_seconds",
        "speed_down_mbps", "internet_ping_ms")]
    radio = ["readsb_distance_max", "readsb_sdr_gain", "readsb_signal_noise", "readsb_demod_samples_dropped"]
    bad, page = fleet(aircraft_json=b'{"messages": 1, "aircraft": []}',
                      node_prom="".join("%s %s\n" % (n, line) for n in names).encode(),
                      stats_prom="".join("%s %s\n" % (n, line) for n in radio).encode())
    assert not bad["pi"] and "<b>" not in page


def test_unknown_names_are_not_copied(fleet):
    text = "".join("adsb_node_made_up_%d 1\n" % i for i in range(500))
    bad, _ = fleet(aircraft_json=b"{}", node_prom=text.encode())
    assert bad["pi"] == {}


def test_huge_answer_is_refused(fleet):
    body = b'{"messages": 1, "aircraft": [' + b'{"hex":"abc123"},' * 600_000 + b"{}]}"
    bad, _ = fleet(aircraft_json=body)
    assert bad["messages"] is None


def trickle(head):
    def answer(h):
        h.wfile.write(head)
        for _ in range(40):
            h.wfile.write(b" ")
            h.wfile.flush()
            time.sleep(0.2)
    return answer


@pytest.mark.parametrize("head", [b"HTTP/1.0 200 OK\r\n\r\n{", b"HTTP/1.0 200 OK\r\nX:"])
def test_slow_answer_is_cut_off(fleet, head):
    start = time.monotonic()
    bad, _ = fleet(aircraft_json=trickle(head))
    assert bad["messages"] is None
    assert time.monotonic() - start < 6          # two sweeps, 1 s budget each


def test_redirects_are_not_followed(fleet):
    hits = []

    def elsewhere(h):
        hits.append(1)

    def redirect(h):
        h.send_response(302)
        h.send_header("Location", "http://%s:8504/data/elsewhere" % BAD)
        h.end_headers()

    fleet(aircraft_json=redirect, elsewhere=elsewhere)
    assert not hits


def test_one_site_that_blows_up_does_not_hide_the_others(fleet, monkeypatch):
    real = status.fetch_aircraft_json

    def boom(s):
        if s["id"] == "bad":
            raise RuntimeError("anything")
        return real(s)

    monkeypatch.setattr(status, "fetch_aircraft_json", boom)
    bad, _ = fleet()
    assert bad["status"] == "red"


def test_broken_row_does_not_break_the_page():
    good = {"id": "g", "name": "good", "status": "green", "node_up": True, "aircraft": 1, "rate_1090": 1.0,
            "ports": {}, "units": {}, "tunnel_ok": True, "pi": {}, "feeds": [], "last_advance": None}
    page = status.render({"sites": [dict(good, name="broken", pi={"range_m": float("inf")}), good],
                          "updated": 1000.0})
    assert "<h2>good</h2>" in page and "<h2>broken</h2>" in page


def test_bad_seen_file_is_ignored(tmp_path, monkeypatch):
    p = pathlib.Path(tmp_path / "seen.json")
    p.write_text('{"day": "x", "sites": [1]}')
    monkeypatch.setattr(status, "SEEN_FILE", p)
    status.load_seen()


def test_idle_client_of_the_page_is_dropped():
    assert 0 < status.Handler.timeout <= 60


def test_a_site_file_we_may_not_read_does_not_hide_the_rest(tmp_path, monkeypatch):
    """`fleet new` writes owner-only files; install.sh opens them to the services."""
    (tmp_path / "sites.d").mkdir()
    (tmp_path / "sites.d/a.env").write_text("SITE_ID=a\nSITE_INDEX=1\n")
    (tmp_path / "sites.d/b.env").mkdir()          # unreadable, also when tests run as root
    monkeypatch.setattr(status, "CONFIG_DIR", tmp_path)
    assert [s["id"] for s in status.load_sites()] == ["a"]
