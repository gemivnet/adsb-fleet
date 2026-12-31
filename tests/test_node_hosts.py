"""The hub finds its nodes without the tailnet's DNS."""
import importlib.util
import pathlib

SRC = pathlib.Path(__file__).resolve().parent.parent / "hub/scripts/node-hosts.py"
spec = importlib.util.spec_from_file_location("node_hosts", SRC)
nh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nh)

A, B = "adsb-a.example.ts.net", "adsb-b.example.ts.net"
BASE = "127.0.0.1 localhost\n"


def test_addresses_come_from_tailscale():
    peers = {"k": {"DNSName": A + ".", "TailscaleIPs": ["fd7a::1", "100.64.0.1"]}, "x": {"DNSName": "", "TailscaleIPs": None}}
    assert nh.known({"Peer": peers}) == {A: "100.64.0.1"}
    assert nh.known({"Peer": None}) == {}


def test_only_our_block_changes_and_reruns_are_quiet():
    once = nh.update(BASE, [A, B], {A: "100.64.0.1", "other.example.ts.net": "100.64.0.9"})
    assert once.startswith(BASE) and "100.64.0.1 " + A in once
    assert B not in once and "other" not in once
    assert nh.update(once + "192.0.2.5 printer\n", [A], {A: "100.64.0.1"}).count(nh.BEGIN) == 1
    assert nh.update(once, [A, B], {A: "100.64.0.1"}) == once


def test_a_new_address_replaces_the_old_and_a_missing_node_keeps_its_line():
    both = nh.update(BASE, [A, B], {A: "100.64.0.1", B: "100.64.0.2"})
    moved = nh.update(both, [A, B], {A: "100.64.0.7"})
    assert "100.64.0.7 " + A in moved and "100.64.0.1 " not in moved
    assert "100.64.0.2 " + B in moved
    assert nh.update(moved, [], {}) == BASE


def test_names_are_read_from_the_site_files(tmp_path, monkeypatch):
    (tmp_path / "sites.d").mkdir()
    (tmp_path / "sites.d/a.env").write_text("SITE_ID=a\nNODE_HOST=%s   # note\n" % A)
    (tmp_path / "sites.d/b.env").write_text("SITE_ID=b\n")
    monkeypatch.setattr(nh, "CONFIG", tmp_path)
    assert nh.wanted() == [A]
