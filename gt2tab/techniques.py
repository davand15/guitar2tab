"""Tecniche: legati (h/p), slide (/ \\), bending (bend, release, pre-bend),
vibrato. Lavora su qualsiasi lista di note (Basic Pitch o fallback)."""
import numpy as np

from .dsp import moving_average_nan
from .pitch import guided_contour


def _active_at(notes, t, exclude):
    return [n for n in notes if n is not exclude and n.start < t - 0.015 and n.end > t + 0.03]


def classify_link(n1, n2, pt, abrupt_s=0.022, tol=0.2):
    """'legato' (salto netto) | 'glide' (passaggio continuo) | None."""
    t, m = pt.slice(max(n1.start + 0.015, n2.start - 0.15), min(n2.end, n2.start + 0.15))
    if len(m) < 4 or np.isfinite(m).mean() < 0.7:
        return "legato" if abs(n2.pitch - n1.pitch) <= 5 else None
    near2 = np.flatnonzero(np.abs(m - n2.pitch) < tol)
    if near2.size == 0:
        return None
    k2 = near2[0]
    near1 = np.flatnonzero(np.abs(m[:k2] - n1.pitch) < tol)
    if near1.size == 0:
        return "glide"
    k1 = near1[-1]
    dt = t[k2] - t[k1]
    return "legato" if dt <= abrupt_s else "glide"


def staircase_score(t, m, p0, p1):
    """Frazione di frame del glissato vicini (±0.2 st) a un semitono intero.
    Slide sui tasti -> 'a gradini' (alto); bending -> liscio (~0.4)."""
    lo, hi = min(p0, p1), max(p0, p1)
    sel = np.isfinite(m) & (m > lo + 0.25) & (m < hi - 0.25)
    if sel.sum() < 4:
        return 0.5
    d = np.abs(m[sel] - np.round(m[sel]))
    return float((d < 0.2).mean())


def glide_rate(t, m, p0, p1, tol=0.15):
    """Velocità del glissato (semitoni/s) da p0 a p1."""
    if len(m) < 3:
        return 0.0
    away = np.flatnonzero(np.isfinite(m) & (np.abs(m - p0) > tol))
    if away.size == 0:
        return 0.0
    k0 = away[0]
    arr = np.flatnonzero(np.isfinite(m[k0:]) & (np.abs(m[k0:] - p1) < tol))
    if arr.size == 0:
        return 0.0
    dt = max(t[k0 + arr[0]] - t[k0], 1e-3)
    return abs(p1 - p0) / dt


def link_chains(notes, ana, picked_thr=0.5, max_bend=3, slide_rate=28.0):
    """Ricuce le note monofoniche consecutive non plettrate."""
    pt = ana.pitch
    notes = sorted(notes, key=lambda n: (n.start, n.pitch))
    for n in notes:
        if n.source == "basic_pitch":
            n.picked = ana.onset_strength(n.start) >= picked_thr
    # predecessore monofonico per ogni nota non plettrata
    pred = {}
    for j, n2 in enumerate(notes):
        if n2.picked:
            continue
        cands = [n1 for n1 in notes[:j] if abs(n1.end - n2.start) < 0.07 and n1.pitch != n2.pitch]
        if not cands:
            continue
        n1 = min(cands, key=lambda n: abs(n.end - n2.start))
        others = [o for o in _active_at(notes, n2.start, n1) if o is not n2]
        if others:
            continue
        pred[n2.id] = n1
    # catene
    byid = {n.id: n for n in notes}
    succ = {}
    for nid, n1 in pred.items():
        succ.setdefault(n1.id, []).append(byid[nid])
    removed = set()
    heads = [n for n in notes if n.id not in pred and n.id in succ]
    for head in heads:
        chain, links = [head], []
        cur = head
        while cur.id in succ:
            nxt = min(succ[cur.id], key=lambda n: n.start)
            links.append(classify_link(cur, nxt, pt))
            chain.append(nxt)
            cur = nxt
        i, base = 1, head
        while i < len(chain):
            L = links[i - 1]
            if L is None:
                chain[i].picked = True
                base = chain[i]
                i += 1
                continue
            if L == "legato":
                n = chain[i]
                n.link_in = "h" if n.pitch > base.pitch else "p"
                n.link_from = base.id
                base = n
                i += 1
                continue
            j = i
            while j + 1 < len(chain) and links[j] == "glide":
                j += 1
            run = chain[i:j + 1]
            rel = [r.pitch - base.pitch for r in run]
            t, m = pt.slice(base.start, run[-1].end)
            sc = staircase_score(t, m, base.pitch, run[-1].pitch if abs(rel[-1]) else max(r.pitch for r in run))
            tgt_p = run[-1].pitch
            peak_p = max((r.pitch for r in run), key=lambda p: abs(p - base.pitch))
            released = abs(tgt_p - base.pitch) == 0
            rate = glide_rate(t, m, base.pitch, peak_p)
            # bending: liscio, entro max_bend, e (rilasciato oppure lento);
            # slide: a gradini o veloce, senza ritorno
            bendlike = (max(abs(r) for r in rel) <= max_bend and sc < 0.6
                        and (released or rate < slide_rate))
            if bendlike:
                # famiglia bending: tutto dentro la nota base
                base.end = max(base.end, run[-1].end)
                removed.update(r.id for r in run)
            else:
                tgt = run[-1]
                tgt.link_in = "/" if tgt.pitch > base.pitch else "\\"
                tgt.link_from = base.id
                base.end = min(base.end, tgt.start)
                removed.update(r.id for r in run[:-1])
                base = tgt
            i = j + 1
    return [n for n in notes if n.id not in removed]


def attach_contours(notes, ana):
    for n in notes:
        overl = sum(1 for o in notes if o is not n and o.start < n.end - 0.03 and o.end > n.start + 0.03)
        t, m = ana.pitch.slice(n.start, n.end)
        good = np.isfinite(m) & (np.abs(m - n.pitch) < 4)
        if overl == 0 and len(m) and good.mean() > 0.6:
            mm = np.where(good, m, np.nan)
            n.contour_t, n.contour_m = t, mm
        else:
            ct, cm = guided_contour(ana.y, ana.sr, n.start, n.end, n.pitch + ana.pitch.tuning_offset, lo=-60, hi=260)
            n.contour_t, n.contour_m = ct, cm - ana.pitch.tuning_offset if len(cm) else cm
            n._poly = True


def analyze_note(n, attack_s=0.03, bend_min_cents=70, poly_bend_min=None):
    """poly_bend_min=None: niente tecniche sulle note dentro accordi
    (il contorno guidato è poco affidabile con colpi percussivi)."""
    if n.contour_m is None or len(n.contour_m) < 8:
        return
    if getattr(n, "_poly", False) and poly_bend_min is None:
        return
    t, m = n.contour_t, n.contour_m
    sel = t >= n.start + attack_s
    t, m = t[sel], m[sel]
    if len(m) < 6 or np.isfinite(m).mean() < 0.5:
        return
    hop = np.median(np.diff(t)) if len(t) > 1 else 0.0058
    trend = moving_average_nan(m, round(0.09 / hop))
    v = np.isfinite(trend)
    if v.sum() < 6:
        return
    tr = trend[v]
    tv = t[v]
    fretted = int(round(np.percentile(tr, 5)))
    if abs(fretted - n.pitch) <= 3 and not getattr(n, "_poly", False):
        n.pitch = fretted
    rel = (tr - n.pitch) * 100
    peak = np.percentile(rel, 95)
    nfirst = max(3, int(0.04 / hop))
    start_lv = np.median(rel[:nfirst])
    end_lv = np.median(rel[-nfirst:])
    thr = poly_bend_min if getattr(n, "_poly", False) else bend_min_cents
    if peak >= thr:
        top = rel >= peak - 35
        if top.sum() * hop >= 0.03:
            amount = float(np.median(rel[top]))
            q = int(round(amount / 50.0) * 50)
            kpk = np.flatnonzero(top)
            if start_lv >= thr:
                typ = "prebend"
                release = end_lv < 40
            else:
                typ = "bend"
                release = end_lv < 40 and kpk[-1] < len(rel) - nfirst
            t_peak = float(tv[kpk[0]])
            n.bend = dict(type=typ, cents=q, measured=round(amount, 1), release=bool(release),
                          t_peak=round(t_peak, 3))
    # vibrato sul residuo rispetto al trend
    dur = t[-1] - t[0]
    if dur >= 0.25:
        slow = moving_average_nan(m, round(0.30 / hop))
        res = (m - slow) * 100
        r = res[np.isfinite(res)]
        if len(r) > 20:
            r = r - r.mean()
            ac = np.correlate(r, r, "full")[len(r) - 1:]
            ac /= ac[0] + 1e-9
            lo, hi = int(1 / 9.0 / hop), int(1 / 3.5 / hop)
            hi = min(hi, len(ac) - 1)
            if hi > lo:
                k = lo + int(np.argmax(ac[lo:hi]))
                depth = 2 * np.sqrt(2) * r.std()
                cycles = dur * (1 / (k * hop))
                if ac[k] > 0.35 and depth >= 20 and cycles >= 2:
                    n.vibrato = dict(rate_hz=round(1 / (k * hop), 2), depth_cents=round(float(depth), 1))
