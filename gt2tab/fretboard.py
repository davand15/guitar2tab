"""Diteggiatura: assegnazione corda/tasto con Viterbi su eventi (note
singole o accordi), con vincoli fisici e costi di movimento della mano."""
import itertools
import re
import numpy as np

NAMES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def name_to_midi(s):
    m = re.fullmatch(r"([A-Ga-g])([#b]?)(-?\d)", s.strip())
    if not m:
        raise ValueError(f"Nota non valida: {s}")
    p = NAMES[m.group(1).upper()] + {"#": 1, "b": -1, "": 0}[m.group(2)]
    return 12 * (int(m.group(3)) + 1) + p


def midi_to_name(m):
    n = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"][m % 12]
    return f"{n}{m // 12 - 1}"


class Guitar:
    def __init__(self, tuning=("E2", "A2", "D3", "G3", "B3", "E4"), capo=0, n_frets=22):
        self.tuning = [name_to_midi(t) if isinstance(t, str) else int(t) for t in tuning]
        self.capo = int(capo)
        self.n_frets = int(n_frets)
        self.n_strings = len(self.tuning)

    def open_pitch(self, s):
        return self.tuning[s] + self.capo

    def lowest_pitch(self):
        return min(self.tuning) + self.capo

    def highest_pitch(self):
        return max(self.tuning) + self.n_frets

    def positions(self, pitch):
        """[(corda, tasto relativo al capotasto)]"""
        out = []
        for s in range(self.n_strings):
            f = pitch - self.open_pitch(s)
            if 0 <= f <= self.n_frets - self.capo:
                out.append((s, f))
        return out

    def string_label(self, s):
        """Etichetta tab: corda più acuta minuscola stile 'e'."""
        nm = midi_to_name(self.tuning[s])[:-1]
        return nm.lower() if s == self.n_strings - 1 else nm


DEFAULT_W = dict(span=1.0, height=0.12, high_fret=0.6, move=0.55, inversion=1.5,
                 wound_bend=1.2, ring_conflict=4.0, legato_far=3.0, open_tech=1e6,
                 link_string=1e6, max_span=5, open_bonus=0.15, low_fret_bend=1.5)


def group_events(notes, tol=0.035):
    notes = sorted(notes, key=lambda n: (n.start, n.pitch))
    ev = []
    for n in notes:
        if ev and n.start - ev[-1][0].start <= tol and n.link_in is None \
                and all(o.pitch != n.pitch for o in ev[-1]):
            ev[-1].append(n)
        else:
            ev.append([n])
    return ev


def _hand(assign):
    fr = [f for _, f in assign if f > 0]
    return min(fr) if fr else None


def _local_cost(ev, assign, g, w):
    frs = [f for _, f in assign if f > 0]
    span = (max(frs) - min(frs)) if frs else 0
    if span > w["max_span"]:
        return None
    c = w["span"] * max(0, span - 2)
    c += w["height"] * (min(frs) if frs else 0)
    c += w["high_fret"] * sum(1 for f in frs if f > 12)
    c -= w["open_bonus"] * sum(1 for _, f in assign if f == 0) * (len(ev) > 1)
    for n, (s, f) in zip(ev, assign):
        tech = n.bend is not None or n.vibrato is not None
        if tech and f == 0:
            c += w["open_tech"]
        if n.bend is not None and s < 3:
            c += w["wound_bend"]
        if n.bend is not None and 0 < f < 4:
            c += w["low_fret_bend"]
        if n.bend is not None and f + n.bend["cents"] // 100 > g.n_frets - g.capo + 2:
            c += w["open_tech"]
    order = sorted(zip(ev, assign), key=lambda x: x[0].pitch)
    strings = [s for _, (s, _) in order]
    c += w["inversion"] * sum(1 for a, b in zip(strings, strings[1:]) if b < a)
    return c


def assign_frets(notes, g, weights=None, max_cands=80):
    w = dict(DEFAULT_W, **(weights or {}))
    events = group_events(notes)
    cands, costs = [], []
    for ev in events:
        pos = [g.positions(n.pitch) for n in ev]
        lst = []
        if all(pos):
            for combo in itertools.product(*pos):
                ss = [s for s, _ in combo]
                if len(set(ss)) != len(ss):
                    continue
                c = _local_cost(ev, combo, g, w)
                if c is not None:
                    lst.append((c, combo))
        if not lst:
            # fuori estensione: tiene solo le note posizionabili
            keep = [i for i, p in enumerate(pos) if p]
            if not keep:
                cands.append([()])
                costs.append(np.array([0.0]))
                for n in ev:
                    n.string = n.fret = None
                continue
            ev[:] = [ev[i] for i in keep]
            pos = [pos[i] for i in keep]
            for combo in itertools.product(*pos):
                ss = [s for s, _ in combo]
                if len(set(ss)) == len(ss):
                    lst.append((w["span"] * 10, combo))
            if not lst:
                lst = [(0.0, tuple(p[0] for p in pos))]
        lst.sort(key=lambda x: x[0])
        lst = lst[:max_cands]
        cands.append([a for _, a in lst])
        costs.append(np.array([c for c, _ in lst]))

    byid = {}
    for k, ev in enumerate(events):
        for i, n in enumerate(ev):
            byid[n.id] = (k, i)

    def trans(kp, ap, k, a):
        c = 0.0
        hp, h = _hand(ap), _hand(a)
        if hp is not None and h is not None:
            gap = max(0.0, events[k][0].start - events[kp][0].start)
            c += w["move"] * abs(h - hp) / (1.0 + 4.0 * gap)
        t0 = events[k][0].start
        prev_strings = {}
        for n, (s, f) in zip(events[kp], ap):
            prev_strings[n.id] = (s, f)
            if n.end > t0 + 0.06 and s in [x for x, _ in a]:
                c += w["ring_conflict"]
        for n, (s, f) in zip(events[k], a):
            if n.link_from is not None and n.link_from in prev_strings:
                ps, pf = prev_strings[n.link_from]
                if ps != s:
                    c += w["link_string"]
                elif n.link_in in ("h", "p") and abs(f - pf) > 5:
                    c += w["legato_far"]
        return c

    K = len(events)
    if K == 0:
        return events
    D = [costs[0].copy()]
    B = [np.zeros(len(cands[0]), dtype=int)]
    for k in range(1, K):
        Dk = np.empty(len(cands[k]))
        Bk = np.empty(len(cands[k]), dtype=int)
        for j, a in enumerate(cands[k]):
            tc = np.array([D[k - 1][i] + trans(k - 1, ap, k, a) for i, ap in enumerate(cands[k - 1])])
            Bk[j] = int(tc.argmin())
            Dk[j] = tc[Bk[j]] + costs[k][j]
        D.append(Dk)
        B.append(Bk)
    j = int(D[-1].argmin())
    for k in range(K - 1, -1, -1):
        a = cands[k][j]
        for n, sf in zip(events[k], a):
            n.string, n.fret = sf
        j = B[k][j]
    # un legato/slide finito su altra corda non è suonabile: lo declassa
    sf = {n.id: (n.string, n.fret) for ev in events for n in ev}
    for ev in events:
        for n in ev:
            if n.link_from is not None and n.link_from in sf and sf[n.link_from][0] != n.string:
                n.link_in, n.link_from = None, None
    return events
