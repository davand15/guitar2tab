"""Export: tab ASCII, JSON (per il port C++ / plugin), MIDI multicanale
(un canale per corda, con pitch bend per bending e vibrato)."""
import json
import struct
import numpy as np


def _frac(cents):
    steps = cents / 200.0
    table = {0.25: "¼", 0.5: "½", 0.75: "¾", 1.0: "full", 1.5: "1½", 2.0: "2"}
    return table.get(steps, f"{steps:g}")


def note_token(n):
    if n.fret is None:
        return "?"
    f = n.fret
    tok = ""
    if n.link_in:
        tok += n.link_in
    if n.bend:
        c = n.bend["cents"]
        tgt = f + c // 100 if c % 100 == 0 else None
        tgt_s = str(tgt) if tgt is not None else f"({_frac(c)})"
        if n.bend["type"] == "prebend":
            tok += f"{f}pb{tgt_s}" + (f"r{f}" if n.bend["release"] else "")
        else:
            tok += f"{f}b{tgt_s}" + (f"r{f}" if n.bend["release"] else "")
    else:
        tok += str(f)
    if n.vibrato:
        tok += "~"
    return tok


def ascii_tab(events, g, width=100, sec_per_dash=0.12):
    ns = g.n_strings
    cols = []
    for k, ev in enumerate(events):
        col = [""] * ns
        for n in ev:
            if n.string is not None:
                col[n.string] = note_token(n)
        nxt = events[k + 1][0].start if k + 1 < len(events) else ev[0].start + 0.5
        gap = int(np.clip(round((nxt - ev[0].start) / sec_per_dash), 1, 8))
        cols.append((ev[0].start, col, gap))
    labels = [g.string_label(s) for s in range(ns)]
    lw = max(len(l) for l in labels)
    head = f"Accordatura: {' '.join(labels)}" + (f"   Capotasto: {g.capo}" if g.capo else "")
    lines_out = [head, ""]
    rows = [[] for _ in range(ns)]
    tline, cur = "", 0

    def flush():
        nonlocal rows, tline, cur
        if cur == 0:
            return
        lines_out.append(" " * (lw + 1) + tline)
        for s in range(ns - 1, -1, -1):
            lines_out.append(labels[s].ljust(lw) + "|" + "".join(rows[s]) + "|")
        lines_out.append("")
        rows = [[] for _ in range(ns)]
        tline, cur = "", 0

    for t, col, gap in cols:
        cw = max(1, max(len(c) for c in col))
        piece = cw + gap
        if cur + piece > width:
            flush()
        if cur == 0:
            for s in range(ns):
                rows[s].append("-")
            tline += " "
            cur = 1
        for s in range(ns):
            rows[s].append(col[s].ljust(cw, "-") + "-" * gap)
        stamp = f"{t:.1f}"
        tline += (stamp if len(stamp) <= piece - 1 else "").ljust(piece)
        cur += piece
    flush()
    legend = "Legenda: h hammer-on  p pull-off  / \\ slide  bN bend fino al tasto N  " \
             "pb pre-bend  rN release  ~ vibrato"
    return "\n".join(lines_out + [legend])


def to_json(notes, g, meta=None):
    d = dict(meta=meta or {}, tuning=g.tuning, capo=g.capo,
             notes=[n.to_dict(g.n_strings) for n in sorted(notes, key=lambda n: (n.start, -n.pitch))])
    return json.dumps(d, indent=1, ensure_ascii=False, default=lambda o: o.item() if hasattr(o, "item") else str(o))


# --------------------------------------------------------------- MIDI
def _vlq(v):
    out = [v & 0x7F]
    v >>= 7
    while v:
        out.append((v & 0x7F) | 0x80)
        v >>= 7
    return bytes(reversed(out))


def write_midi(path, notes, g, bend_range=12, tpq=480, bpm=120.0):
    tick = lambda s: int(round(s * tpq * bpm / 60.0))
    evs = []  # (tick, order, bytes)
    for ch in range(g.n_strings):
        for cc, val in ((101, 0), (100, 0), (6, bend_range), (38, 0)):
            evs.append((0, 0, bytes([0xB0 | ch, cc, val])))
    for n in notes:
        if n.string is None:
            continue
        ch = n.string
        vel = int(np.clip(n.velocity * 127, 20, 127))
        t0, t1 = tick(n.start), max(tick(n.end), tick(n.start) + 1)
        evs.append((t0, 1, bytes([0xE0 | ch, 0x00, 0x40])))
        evs.append((t0, 2, bytes([0x90 | ch, n.pitch, vel])))
        evs.append((t1, 0, bytes([0x80 | ch, n.pitch, 0])))
        if (n.bend or n.vibrato) and n.contour_m is not None:
            for tt, mm in zip(n.contour_t[::4], n.contour_m[::4]):
                if not np.isfinite(mm) or tt < n.start or tt > n.end:
                    continue
                v = int(np.clip(8192 + (mm - n.pitch) / bend_range * 8192, 0, 16383))
                evs.append((tick(tt), 3, bytes([0xE0 | ch, v & 0x7F, v >> 7])))
    evs.sort(key=lambda e: (e[0], e[1]))
    data, last = bytearray(), 0
    us = int(60e6 / bpm)
    data += _vlq(0) + bytes([0xFF, 0x51, 0x03]) + us.to_bytes(3, "big")
    for t, _, b in evs:
        data += _vlq(t - last) + b
        last = t
    data += _vlq(0) + bytes([0xFF, 0x2F, 0x00])
    with open(path, "wb") as f:
        f.write(b"MThd" + struct.pack(">IHHH", 6, 0, 1, tpq))
        f.write(b"MTrk" + struct.pack(">I", len(data)) + data)
