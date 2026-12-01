"""Export MusicXML 3.1: pentagramma (chiave di violino 8vb) + TAB, 4/4,
ritmo quantizzato a sedicesimi, con tecniche (bend/release/pre-bend,
hammer-on/pull-off, slide, vibrato). Si apre in MuseScore, Guitar Pro,
TuxGuitar."""
import numpy as np
from xml.sax.saxutils import escape

STEPS = [("C", 0), ("C", 1), ("D", 0), ("D", 1), ("E", 0), ("F", 0),
         ("F", 1), ("G", 0), ("G", 1), ("A", 0), ("A", 1), ("B", 0)]
DIV = 4                  # divisioni per semiminima -> 1 = sedicesimo
BAR = 16                 # sedicesimi per battuta (4/4)
# durata in sedicesimi -> (tipo, puntata)
NOTE_TYPES = {16: ("whole", False), 12: ("half", True), 8: ("half", False),
              6: ("quarter", True), 4: ("quarter", False), 3: ("eighth", True),
              2: ("eighth", False), 1: ("16th", False)}


def split_duration(d):
    """Scompone in valori scrivibili (dal più lungo), es. 5 -> [4, 1]."""
    out = []
    for v in (16, 12, 8, 6, 4, 3, 2, 1):
        while d >= v:
            out.append(v)
            d -= v
    return out


def estimate_tempo(ana, lo=70, hi=180):
    """BPM dall'autocorrelazione dell'inviluppo degli onset."""
    env = ana.env - ana.env.mean()
    fps = 1.0 / (ana.env_t[1] - ana.env_t[0])
    ac = np.correlate(env, env, "full")[len(env) - 1:]
    best, best_v = 120.0, -np.inf
    for bpm in np.arange(lo, hi + 0.5, 0.5):
        lag = 60.0 / bpm * fps
        v = 0.0
        for k, w in ((1, 1.0), (2, 0.5), (4, 0.25), (0.5, 0.5)):
            L = lag * k
            i = int(L)
            if 1 <= i < len(ac) - 1:
                v += w * (ac[i] * (1 - (L - i)) + ac[i + 1] * (L - i))
        v *= np.exp(-0.5 * (np.log2(bpm / 110.0) / 0.9) ** 2)  # prior debole
        if v > best_v:
            best, best_v = bpm, v
    return float(best)


def quantize(events, bpm):
    """Posizione in sedicesimi di ogni evento (fase che minimizza l'errore)."""
    grid = 60.0 / bpm / 4
    t = np.array([ev[0].start for ev in events])
    best_off, best_err = 0.0, np.inf
    for off in np.linspace(0, grid, 12, endpoint=False):
        e = np.abs(((t - t[0] + off) / grid) - np.round((t - t[0] + off) / grid)).sum()
        if e < best_err:
            best_off, best_err = off, e
    q = np.round((t - t[0] + best_off) / grid).astype(int)
    for i in range(1, len(q)):
        if q[i] <= q[i - 1]:
            q[i] = q[i - 1] + 1
    return q, grid


def _pitch_xml(m):
    step, alter = STEPS[m % 12]
    s = f"<step>{step}</step>"
    if alter:
        s += f"<alter>{alter}</alter>"
    return s + f"<octave>{m // 12 - 1}</octave>"


def _tuning_xml(g):
    out = []
    for s in range(g.n_strings):
        step, alter = STEPS[g.tuning[s] % 12]
        out.append(f'<staff-tuning line="{s + 1}"><tuning-step>{step}</tuning-step>'
                   + (f"<tuning-alter>{alter}</tuning-alter>" if alter else "")
                   + f"<tuning-octave>{g.tuning[s] // 12 - 1}</tuning-octave></staff-tuning>")
    return "".join(out)


def build_slots(events, g, bpm):
    """Lista di (inizio, durata, note|None) in sedicesimi, senza sovrapposizioni."""
    q, grid = quantize(events, bpm)
    slots = []
    for k, ev in enumerate(events):
        start = int(q[k])
        nxt = int(q[k + 1]) if k + 1 < len(events) else None
        real = max(n.end for n in ev) - ev[0].start
        dur_real = max(1, int(round(real / grid)))
        dur = dur_real if nxt is None else min(nxt - start, dur_real)
        dur = max(1, dur)
        if nxt is None:
            dur = min(dur, 16)
        notes = [n for n in ev if n.string is not None]
        slots.append((start, dur, notes))
        if nxt is not None and start + dur < nxt:
            slots.append((start + dur, nxt - start - dur, None))
    return slots


def _note_xml(n, g, dur, tie_start, tie_stop, chord, staff, voice, tab, first_piece, last_piece, ids):
    typ, dot = NOTE_TYPES[dur]
    x = ["<note>"]
    if chord:
        x.append("<chord/>")
    if n is None:
        x.append("<rest/>")
    else:
        x.append(f"<pitch>{_pitch_xml(n.pitch)}</pitch>")
    x.append(f"<duration>{dur}</duration>")
    if n is not None:
        if tie_stop:
            x.append('<tie type="stop"/>')
        if tie_start:
            x.append('<tie type="start"/>')
    x.append(f"<voice>{voice}</voice><type>{typ}</type>")
    if dot:
        x.append("<dot/>")
    x.append(f"<staff>{staff}</staff>")
    if n is None:
        x.append("</note>")
        return "".join(x)
    nt, tech, orn = [], [], []
    if tie_stop:
        nt.append('<tied type="stop"/>')
    if tie_start:
        nt.append('<tied type="start"/>')
    if tab:
        tech.append(f"<string>{g.n_strings - n.string}</string><fret>{n.fret}</fret>")
    if first_piece:
        # arrivo di un legato/slide
        if n.link_in in ("h", "p") and n.link_from in ids:
            tag = "hammer-on" if n.link_in == "h" else "pull-off"
            tech.append(f'<{tag} number="1" type="stop"/>')
        if n.link_in in ("/", "\\") and n.link_from in ids:
            nt.append('<slide type="stop" number="1" line-type="solid"/>')
        if n.bend and tab:
            c = n.bend["cents"] / 100.0
            if n.bend["type"] == "prebend":
                tech.append(f"<bend><bend-alter>{c:g}</bend-alter><pre-bend/></bend>")
            else:
                tech.append(f"<bend><bend-alter>{c:g}</bend-alter></bend>")
            if n.bend.get("release"):
                tech.append(f"<bend><bend-alter>{-c:g}</bend-alter><release/></bend>")
    if last_piece:
        # partenza di un legato/slide verso la nota successiva
        out = ids.get(("out", n.id))
        if out == "h" or out == "p":
            tag = "hammer-on" if out == "h" else "pull-off"
            txt = "H" if out == "h" else "P"
            tech.append(f'<{tag} number="1" type="start">{txt}</{tag}>')
        if out in ("/", "\\"):
            nt.append('<slide type="start" number="1" line-type="solid"/>')
    if n.vibrato and first_piece:
        orn.append('<wavy-line type="start" number="1"/><wavy-line type="stop" number="1"/>')
    if tech:
        nt.append("<technical>" + "".join(tech) + "</technical>")
    if orn:
        nt.append("<ornaments>" + "".join(orn) + "</ornaments>")
    if nt:
        x.append("<notations>" + "".join(nt) + "</notations>")
    x.append("</note>")
    return "".join(x)


def to_musicxml(events, g, bpm, title="Trascrizione", composer="gt2tab"):
    slots = build_slots(events, g, bpm)
    ids = {}
    for ev in events:
        for n in ev:
            ids[n.id] = n
    for ev in events:
        for n in ev:
            if n.link_in and n.link_from in ids:
                ids[("out", n.link_from)] = n.link_in
    total = slots[-1][0] + slots[-1][1] if slots else BAR
    n_bars = max(1, -(-total // BAR))
    # spezza gli slot sulle stanghette
    per_bar = [[] for _ in range(n_bars)]
    for start, dur, notes in slots:
        pos, left, first = start, dur, True
        while left > 0:
            b = pos // BAR
            room = BAR - pos % BAR
            d = min(left, room)
            pieces = split_duration(d)
            for i, p in enumerate(pieces):
                is_last = left - d == 0 and i == len(pieces) - 1
                per_bar[b].append((p, notes, first, is_last))
                first = False
            pos += d
            left -= d
    parts = []
    for b in range(n_bars):
        items = per_bar[b]
        used = sum(p for p, *_ in items)
        if used < BAR:
            for p in split_duration(BAR - used):
                items.append((p, None, True, True))
        m = [f'<measure number="{b + 1}">']
        if b == 0:
            m.append(f"<attributes><divisions>{DIV}</divisions><key><fifths>0</fifths></key>"
                     f"<time><beats>4</beats><beat-type>4</beat-type></time><staves>2</staves>"
                     f'<clef number="1"><sign>G</sign><line>2</line><clef-octave-change>-1</clef-octave-change></clef>'
                     f'<clef number="2"><sign>TAB</sign><line>5</line></clef>'
                     f'<staff-details number="2"><staff-lines>{g.n_strings}</staff-lines>{_tuning_xml(g)}'
                     + (f"<capo>{g.capo}</capo>" if g.capo else "") + "</staff-details></attributes>")
            m.append(f'<direction placement="above"><direction-type><metronome><beat-unit>quarter</beat-unit>'
                     f"<per-minute>{round(bpm)}</per-minute></metronome></direction-type>"
                     f'<sound tempo="{round(bpm)}"/></direction>')
        for staff, voice, tab in ((1, 1, False), (2, 5, True)):
            if staff == 2:
                m.append(f"<backup><duration>{BAR}</duration></backup>")
            for p, notes, first, last in items:
                if not notes:
                    m.append(_note_xml(None, g, p, False, False, False, staff, voice, tab, first, last, ids))
                    continue
                for i, n in enumerate(sorted(notes, key=lambda n: n.pitch)):
                    m.append(_note_xml(n, g, p, not last, not first, i > 0, staff, voice, tab, first, last, ids))
        m.append("</measure>")
        parts.append("".join(m))
    tun = " ".join(g.string_label(s) for s in range(g.n_strings))
    head = ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 3.1 Partwise//EN" '
            '"http://www.musicxml.org/dtds/partwise.dtd">\n'
            '<score-partwise version="3.1">'
            f"<work><work-title>{escape(title)}</work-title></work>"
            f'<identification><creator type="composer">{escape(composer)}</creator>'
            f"<miscellaneous><miscellaneous-field name=\"tuning\">{escape(tun)}</miscellaneous-field>"
            "</miscellaneous></identification>"
            '<part-list><score-part id="P1"><part-name>Chitarra</part-name>'
            '<score-instrument id="P1-I1"><instrument-name>Electric Guitar</instrument-name></score-instrument>'
            '<midi-instrument id="P1-I1"><midi-channel>1</midi-channel><midi-program>28</midi-program></midi-instrument>'
            "</score-part></part-list>"
            '<part id="P1">')
    return head + "\n".join(parts) + "</part></score-partwise>\n"
