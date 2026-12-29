#!/usr/bin/env python3
import sys, os, select

# ICAO addresses to drop, from SITE_IGNORE_ICAO in the site env ("ABC123 DEF456")
IGNORE = {int(x, 16) for x in os.environ.get("SITE_IGNORE_ICAO", "").split()}
ESC = 0x1A
FRAME_LEN = {0x31: 9, 0x32: 14, 0x33: 21}

def extract_icao(frame_bytes):
    msg_start = 1 + 1 + 6 + 1
    msg = frame_bytes[msg_start:]
    if not msg:
        return None
    df = msg[0] >> 3
    if df in (11, 17, 18) and len(msg) >= 4:
        return (msg[1] << 16) | (msg[2] << 8) | msg[3]
    return None

def parse_frames(raw):
    frames = []
    leftover = bytearray()
    i = 0
    while i < len(raw):
        if raw[i] != ESC:
            i += 1
            continue
        if i + 1 >= len(raw):
            leftover = raw[i:]
            break
        mtype = raw[i + 1]
        if mtype == ESC:
            i += 2
            continue
        if mtype not in FRAME_LEN:
            i += 1
            continue
        need = FRAME_LEN[mtype]
        frame_raw = bytearray([ESC, mtype])
        unescaped = bytearray()
        j = i + 2
        while len(unescaped) < need and j < len(raw):
            if raw[j] == ESC:
                if j + 1 >= len(raw):
                    leftover = raw[i:]
                    return frames, leftover
                if raw[j + 1] == ESC:
                    frame_raw.extend([ESC, ESC])
                    unescaped.append(ESC)
                    j += 2
                else:
                    break
            else:
                frame_raw.append(raw[j])
                unescaped.append(raw[j])
                j += 1
        if len(unescaped) < need:
            if j >= len(raw):        # genuinely incomplete: wait for more data
                leftover = raw[i:]
                break
            i = j                    # truncated/corrupt frame: drop it, resync at next ESC
            continue
        full_frame = bytearray([ESC, mtype]) + unescaped
        icao = extract_icao(full_frame)
        if icao not in IGNORE:
            frames.append(frame_raw)
        i = j
    return frames, leftover

def main():
    buf_size = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
    timeout_ms = int(sys.argv[2]) if len(sys.argv) > 2 else 50
    timeout_s = timeout_ms / 1000.0

    stdin_fd = sys.stdin.buffer.fileno()
    os.set_blocking(stdin_fd, False)
    raw_buf = bytearray()
    out_buf = bytearray()

    while True:
        ready, _, _ = select.select([stdin_fd], [], [], timeout_s)
        if ready:
            data = os.read(stdin_fd, buf_size)
            if not data:
                break
            raw_buf.extend(data)
        if len(raw_buf) >= buf_size or (raw_buf and not ready):
            frames, raw_buf = parse_frames(raw_buf)
            for f in frames:
                out_buf.extend(f)
        if len(out_buf) >= buf_size or (out_buf and not ready):
            sys.stdout.buffer.write(out_buf)
            sys.stdout.buffer.flush()
            out_buf.clear()

    if raw_buf:
        frames, _ = parse_frames(raw_buf)
        for f in frames:
            out_buf.extend(f)
    if out_buf:
        sys.stdout.buffer.write(out_buf)
        sys.stdout.buffer.flush()

if __name__ == "__main__":
    main()
