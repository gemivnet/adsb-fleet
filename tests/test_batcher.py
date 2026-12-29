"""Tests for hub/scripts/adsb_batcher.py (BEAST frame parser/filter)."""
import importlib.util
import pathlib

import pytest

_SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "hub" / "scripts" / "adsb_batcher.py"
_spec = importlib.util.spec_from_file_location("adsb_batcher", _SCRIPT)
batcher = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(batcher)

ESC = 0x1A


def build_frame(mtype, payload):
    """Wire-encode a BEAST frame: ESC, type, payload with ESC bytes doubled."""
    out = bytearray([ESC, mtype])
    for b in payload:
        out.append(b)
        if b == ESC:
            out.append(ESC)
    return bytes(out)


def long_payload(icao, ts=b"\x01\x02\x03\x04\x05\x06", sig=0x40):
    """21-byte payload for a type-0x33 (Mode-S long) frame carrying an ADS-B msg."""
    msg = bytearray(14)
    msg[0] = 0x8D  # DF17
    msg[1] = (icao >> 16) & 0xFF
    msg[2] = (icao >> 8) & 0xFF
    msg[3] = icao & 0xFF
    return bytes(ts) + bytes([sig]) + bytes(msg)


@pytest.fixture(autouse=True)
def clean_ignore():
    batcher.IGNORE.clear()
    yield
    batcher.IGNORE.clear()


def test_valid_truncated_valid_resyncs():
    """A frame truncated mid-payload must be dropped, not wedge the buffer."""
    good1 = build_frame(0x33, long_payload(0xABC123))
    truncated = build_frame(0x33, long_payload(0xDEAD01))[:7]  # cut mid-payload
    good2 = build_frame(0x33, long_payload(0x456789))
    frames, leftover = batcher.parse_frames(bytearray(good1 + truncated + good2))
    assert [bytes(f) for f in frames] == [good1, good2]
    assert leftover == bytearray()  # buffer drains — no infinite re-parse


def test_incomplete_tail_is_kept_and_completes():
    """Running out of data mid-frame is not corruption: keep bytes, finish later."""
    good = build_frame(0x33, long_payload(0xABC123))
    head, tail = good[:10], good[10:]
    frames, leftover = batcher.parse_frames(bytearray(good + head))
    assert [bytes(f) for f in frames] == [good]
    assert bytes(leftover) == head
    frames2, leftover2 = batcher.parse_frames(leftover + tail)
    assert [bytes(f) for f in frames2] == [good]
    assert leftover2 == bytearray()


def test_esc_escaping_round_trip():
    """Payload ESC bytes are doubled on the wire and preserved verbatim in output."""
    payload = long_payload(0x1A1A1A, ts=b"\x1a\x1a\x03\x04\x05\x1a", sig=ESC)
    wire = build_frame(0x33, payload)
    assert wire.count(bytes([ESC, ESC])) >= 4  # escaping actually exercised
    frames, leftover = batcher.parse_frames(bytearray(wire))
    assert len(frames) == 1
    assert bytes(frames[0]) == wire  # output keeps wire escaping intact
    assert leftover == bytearray()


def test_icao_filter_drops_ignored():
    keep, drop = 0xABC123, 0xBADBAD
    batcher.IGNORE.add(drop)
    stream = (build_frame(0x33, long_payload(keep))
              + build_frame(0x33, long_payload(drop))
              + build_frame(0x33, long_payload(keep)))
    frames, leftover = batcher.parse_frames(bytearray(stream))
    assert len(frames) == 2
    assert all(bytes(f) == build_frame(0x33, long_payload(keep)) for f in frames)
    assert leftover == bytearray()


def test_extract_icao():
    frame = bytearray(build_frame(0x33, long_payload(0xA1B2C3)))
    assert batcher.extract_icao(frame) == 0xA1B2C3
    # Mode-AC (0x31) carries no ICAO
    ac = bytearray(build_frame(0x31, b"\x01\x02\x03\x04\x05\x06\x40\x20\x21"))
    assert batcher.extract_icao(ac) is None


def test_ignore_list_comes_from_environment(monkeypatch):
    monkeypatch.setenv("SITE_IGNORE_ICAO", "ABC123 0xDEF456")
    _spec.loader.exec_module(batcher)
    assert batcher.IGNORE == {0xABC123, 0xDEF456}
    keep, drop = 0x111111, 0xABC123
    raw = build_frame(0x33, long_payload(drop)) + build_frame(0x33, long_payload(keep))
    frames, _ = batcher.parse_frames(bytearray(raw))
    assert [bytes(f) for f in frames] == [build_frame(0x33, long_payload(keep))]
