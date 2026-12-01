"""Disegna la tablatura su un tk.Canvas, stile "foglio": battute, numeri di
tasto, bending con freccia, H/P con arco, slide, vibrato."""
import sys

PAPER = "#f7f5f0"
INK = "#1b1d22"
LINE = "#a3a8b0"
SOFT = "#6b7280"
TECH = "#d9480f"

if sys.platform == "darwin":
    SANS, MONO = "Helvetica Neue", "Menlo"
elif sys.platform.startswith("win"):
    SANS, MONO = "Segoe UI", "Consolas"
else:
    SANS, MONO = "DejaVu Sans", "DejaVu Sans Mono"

BEND_LABEL = {50: "¼", 100: "½", 150: "¾", 200: "full", 300: "1½", 400: "2"}


def bend_label(c):
    return BEND_LABEL.get(c, f"{c / 200:g}")


def render(cv, data, width):
    """data: dict(title, bpm, guitar, slots=[(start16, dur16, notes|None)])."""
    cv.delete("all")
    g = data["guitar"]
    ns = g.n_strings
    slots = data["slots"]
    left, right, top = 40, 40, 30
    W = max(600, width)
    cv.create_text(W / 2, top + 8, text=data["title"], font=(SANS, 20, "bold"), fill=INK)
    sub = f"♩ = {round(data['bpm'])}     Accordatura: {' '.join(g.string_label(s) for s in range(ns))}"
    if g.capo:
        sub += f"     Capotasto: {g.capo}° tasto"
    cv.create_text(W / 2, top + 36, text=sub, font=(SANS, 11), fill=SOFT)
    if not slots:
        cv.create_text(W / 2, top + 90, text="Nessuna nota rilevata", font=(SANS, 13), fill=SOFT)
        cv.tag_lower(cv.create_rectangle(0, 0, W + 2000, 2000, fill=PAPER, outline=""))
        return top + 120

    gap = 15
    staff_h = gap * (ns - 1)
    row_h = staff_h + 92
    n_bars = max(s + d for s, d, _ in slots) // 16 + 1
    usable = W - left - right - 28
    per_row = max(1, min(4, usable // 240))
    bar_w = usable / per_row
    y0 = top + 82
    pos = {}

    def xy(bar, p16, string):
        row, col = divmod(bar, per_row)
        x0 = left + 28 + col * bar_w
        x = x0 + 16 + (p16 / 16.0) * (bar_w - 32)
        ytop = y0 + row * row_h + 30
        y = ytop + (ns - 1 - string) * gap
        return x, y, ytop

    n_rows = (n_bars + per_row - 1) // per_row
    for r in range(n_rows):
        ytop = y0 + r * row_h + 30
        bars_here = min(per_row, n_bars - r * per_row)
        x_end = left + 28 + bars_here * bar_w
        for s in range(ns):
            y = ytop + s * gap
            cv.create_line(left + 28, y, x_end, y, fill=LINE)
        for k, ch in enumerate("TAB"):
            cv.create_text(left + 12, ytop + staff_h / 2 + (k - 1) * 17, text=ch,
                           font=(SANS, 13, "bold"), fill=INK)
        for s in range(ns):
            cv.create_text(left + 34, ytop + (ns - 1 - s) * gap, text=g.string_label(s),
                           font=(SANS, 7), fill=SOFT, anchor="e")
        for c in range(bars_here + 1):
            x = left + 28 + c * bar_w
            cv.create_line(x, ytop, x, ytop + staff_h, fill=INK, width=2 if (c == bars_here and r == n_rows - 1) else 1)
        for c in range(bars_here):
            cv.create_text(left + 30 + c * bar_w, ytop - 20, text=str(r * per_row + c + 1),
                           font=(SANS, 8), fill=SOFT, anchor="w")

    for start, dur, notes in slots:
        if not notes:
            continue
        bar, p16 = divmod(start, 16)
        dur_px = (dur / 16.0) * (bar_w - 32)
        for n in notes:
            x, y, ytop = xy(bar, p16, n.string)
            txt = str(n.fret)
            w = 7 * len(txt) + 4
            cv.create_rectangle(x - w / 2, y - 7, x + w / 2, y + 7, fill=PAPER, outline="")
            cv.create_text(x, y, text=txt, font=(MONO, 11, "bold"), fill=INK)
            pos[n.id] = (x, y, ytop)
            if n.bend:
                lab = bend_label(n.bend["cents"])
                peak = ytop - 12
                if n.bend["type"] == "prebend":
                    cv.create_line(x + 2, y - 8, x + 2, peak, arrow="last", fill=TECH, width=1.5)
                    cv.create_text(x + 2, peak - 8, text="pb " + lab, font=(SANS, 9, "bold"), fill=TECH)
                    px = x + 2
                else:
                    px = x + 24
                    cv.create_line(x + 7, y, x + 18, y - 2, px, peak, smooth=True, arrow="last", fill=TECH, width=1.5)
                    cv.create_text(px, peak - 8, text=lab, font=(SANS, 9, "bold"), fill=TECH)
                if n.bend.get("release"):
                    rx = px + 22
                    cv.create_line(px + 2, peak + 2, rx - 6, peak + 6, rx, y - 8, smooth=True, arrow="last",
                                   fill=TECH, width=1.5, dash=(3, 2))
            if n.vibrato:
                yy = ytop - 8 if not n.bend else ytop - 34
                length = max(24, min(dur_px, 80))
                pts = []
                k = 0
                xx = x - 4
                while xx < x - 4 + length:
                    pts += [xx, yy + (-3 if k % 2 else 3)]
                    xx += 4
                    k += 1
                if len(pts) >= 4:
                    cv.create_line(*pts, smooth=True, fill=TECH, width=1.5)

    # legati e slide (servono le posizioni di entrambe le note)
    for start, dur, notes in slots:
        for n in notes or []:
            if not n.link_in or n.link_from not in pos or n.id not in pos:
                continue
            x1, y1, t1 = pos[n.link_from]
            x2, y2, t2 = pos[n.id]
            if t1 != t2:  # su righe diverse: segno solo sulla seconda
                x1, y1 = x2 - 30, y2
            if n.link_in in ("h", "p"):
                ya = min(y1, y2) - 9
                cv.create_line(x1 + 2, ya, (x1 + x2) / 2, ya - 10, x2 - 2, ya, smooth=True, fill=INK)
                cv.create_text((x1 + x2) / 2, ya - 17, text=n.link_in.upper(), font=(SANS, 8, "bold"), fill=INK)
            else:
                up = n.link_in == "/"
                cv.create_line(x1 + 9, y1 + (4 if up else -4), x2 - 9, y2 + (-4 if up else 4), fill=INK, width=1.5)
    H = y0 + n_rows * row_h + 30
    bg = cv.create_rectangle(0, 0, W + 2000, H + 2000, fill=PAPER, outline="")
    cv.tag_lower(bg)
    return H
