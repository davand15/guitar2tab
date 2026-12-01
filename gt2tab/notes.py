"""Rilevamento note.

Backend:
- basic_pitch: Spotify Basic Pitch (se installato) -> note polifoniche.
- fallback: onset (SuperFlux) + multi-pitch iterativo per salienza armonica
  (stima/cancellazione con smoothness spettrale, stile Klapuri) per gli
  accordi; segmentazione pYIN per i passaggi monofonici (legati, bending,
  slide vengono spezzati per livelli e poi ricuciti da techniques.py).
"""
from dataclasses import dataclass, field
from typing import Optional
import itertools
import numpy as np

from .dsp import stft_mag
from .pitch import midi_to_hz

_ids = itertools.count()


@dataclass
class Note:
    start: float
    end: float
    pitch: int
    velocity: float = 0.8
    picked: bool = True
    source: str = ""
    link_in: Optional[str] = None      # 'h' 'p' '/' '\\'
    link_from: Optional[int] = None    # id della nota da cui arriva il legato/slide
    bend: Optional[dict] = None
    vibrato: Optional[dict] = None
    string: Optional[int] = None       # indice interno 0 = corda più grave
    fret: Optional[int] = None
    id: int = field(default_factory=lambda: next(_ids))
    contour_t: Optional[np.ndarray] = field(default=None, repr=False)
    contour_m: Optional[np.ndarray] = field(default=None, repr=False)

    def to_dict(self, n_strings=6):
        d = dict(id=self.id, start=round(self.start, 4), end=round(self.end, 4),
                 pitch=int(self.pitch), velocity=round(float(self.velocity), 3),
                 picked=self.picked, link_in=self.link_in, link_from=self.link_from,
                 bend=self.bend, vibrato=self.vibrato, fret=self.fret,
                 string=None if self.string is None else n_strings - self.string)
        return d


# ---------------------------------------------------------------- Basic Pitch
def basic_pitch_available():
    try:
        import basic_pitch  # noqa: F401
        return True
    except Exception:
        return False


def transcribe_basic_pitch(path, fmin_hz, fmax_hz, onset_threshold=0.5,
                           frame_threshold=0.3, min_note_ms=50):
    from pathlib import Path
    import basic_pitch
    from basic_pitch.inference import predict
    # Preferisce il modello ONNX: onnxruntime è l'unico motore con build per
    # macOS 10.14 (Mojave) e Windows senza TensorFlow/CoreML.
    model = Path(basic_pitch.__file__).parent / "saved_models" / "icassp_2022" / "nmp.onnx"
    if not model.exists():
        model = basic_pitch.ICASSP_2022_MODEL_PATH
    _, _, events = predict(
        str(path), model,
        onset_threshold=onset_threshold, frame_threshold=frame_threshold,
        minimum_note_length=min_note_ms, minimum_frequency=fmin_hz,
        maximum_frequency=fmax_hz, multiple_pitch_bends=False, melodia_trick=True)
    notes = [Note(float(s), float(e), int(p), float(a), source="basic_pitch")
             for s, e, p, a, *_ in events]
    notes.sort(key=lambda n: (n.start, n.pitch))
    return notes


# ---------------------------------------------------------------- fallback
def spectral_peaks(X, sr, n_fft, rel=0.015, fmax=5000.0, min_prom_db=9.0, wlen_hz=90.0):
    """Picchi spettrali TONALI con interpolazione parabolica.
    La prominenza in dB su una finestra di ~90 Hz scarta i "blob" a banda
    larga (colpi percussivi, palm-mute molto smorzati)."""
    from scipy.signal import find_peaks
    top = int(fmax * n_fft / sr)
    Xs = X[:top]
    LdB = 20 * np.log10(Xs + 1e-12)
    wl = max(3, int(wlen_hz * n_fft / sr)) | 1
    pk, _ = find_peaks(LdB, height=LdB.max() + 20 * np.log10(rel),
                       prominence=min_prom_db, wlen=wl)
    pk = pk[(pk > 1) & (pk < len(Xs) - 1)]
    la, lb, lc = (np.log(Xs[pk + k] + 1e-12) for k in (-1, 0, 1))
    den = la - 2 * lb + lc
    sh = np.where(np.abs(den) > 1e-12, 0.5 * (la - lc) / den, 0.0)
    f = (pk + sh) * sr / n_fft
    amp = np.exp(lb - 0.25 * (la - lc) * sh)
    return f, amp


def _match(pm, amp, m, n_harm, tol):
    """Per la nota m: indice del picco per ogni armonica (o -1)."""
    idx = np.full(n_harm, -1)
    if len(pm) == 0:
        return idx
    for h in range(1, n_harm + 1):
        tgt = m + 12 * np.log2(h)
        j = int(np.argmin(np.abs(pm - tgt)))
        if abs(pm[j] - tgt) < tol:
            idx[h - 1] = j
    return idx


def multipitch(X, sr, n_fft, midi_lo, midi_hi, max_poly=6, rel_thr=0.2,
               n_harm=8, tuning=0.0, octave_ratio=1.5, tol=0.3, min_harm=3):
    """Stima/cancellazione iterativa sui PICCHI spettrali.
    Restituisce [(midi, salienza relativa)] (None = ottava recuperata)."""
    f, amp = spectral_peaks(X, sr, n_fft)
    if len(f) == 0:
        return []
    pm = 69 + 12 * np.log2(f / 440.0) - tuning
    amp = amp.copy()
    w = 0.9 ** np.arange(n_harm)
    found, rels, octs, first = [], [], [], None
    for _ in range(max_poly):
        best, best_s, best_idx = None, 0.0, None
        for m in range(midi_lo, midi_hi + 1):
            if any(abs(m - q) <= 1 for q in found):
                continue
            idx = _match(pm, amp, m, n_harm, tol)
            ok = idx >= 0
            if ok.sum() < min(min_harm, int((m + 12 * np.log2(np.arange(1, n_harm + 1)) < 69 + 12 * np.log2(5000 / 440)).sum())):
                continue
            if not (ok[0] or ok[1]):
                continue
            a_h = np.where(ok, amp[np.maximum(idx, 0)], 0.0)
            sal = float((w * a_h).sum())
            if sal > best_s:
                best, best_s, best_idx = m, sal, idx
        if best is None:
            break
        if first is None:
            first = best_s
        elif best_s < rel_thr * first:
            break
        found.append(best)
        rels.append(best_s / first)
        ok = best_idx >= 0
        a_h = np.where(ok, amp[np.maximum(best_idx, 0)], 0.0)
        r = [a_h[h - 1] / np.sqrt(a_h[h - 2] * a_h[h] + 1e-12) for h in (2, 4, 6) if a_h[h - 2] > 0 and a_h[h] > 0]
        if len(r) >= 2 and np.median(r) > octave_ratio and best + 12 <= midi_hi:
            octs.append(best + 12)
        # cancellazione con smoothness spettrale
        sm = np.convolve(np.pad(a_h, 1, mode="edge"), np.ones(3) / 3, "valid")
        q = np.minimum(a_h, sm)
        for h in np.flatnonzero(ok):
            j = best_idx[h]
            amp[j] = max(0.0, amp[j] - q[h])
    out = dict(zip(found, rels))
    for o in octs:
        if o not in out and len(out) < max_poly:
            out[o] = None
    return sorted((int(k), v) for k, v in out.items())


def _mono_levels(t, m, min_dur=0.025, hyst=0.62):
    """Quantizza un contorno con isteresi -> regioni (t0, t1, livello)."""
    regs = []
    level, t_start, last_t = None, None, None
    for ti, mi in zip(t, m):
        if not np.isfinite(mi):
            if level is not None and ti - last_t > 0.04:
                regs.append([t_start, last_t, level])
                level = None
            continue
        if level is None:
            level, t_start = int(round(mi)), ti
        elif abs(mi - level) > hyst:
            regs.append([t_start, ti, level])
            level, t_start = int(round(mi)), ti
        last_t = ti
    if level is not None:
        regs.append([t_start, last_t, level])
    # fonde le regioni troppo corte nella successiva (transitori)
    out = []
    for r in regs:
        if out and r[2] == out[-1][2] and r[0] - out[-1][1] < 0.05:
            out[-1][1] = r[1]
        else:
            out.append(r)
    return [r for r in out if r[1] - r[0] >= min_dur]


def transcribe_fallback(ana, guitar, mono_rel_thr=0.5, picked_thr=0.5):
    y, sr = ana.y, ana.sr
    on_t = ana.onset_times
    dur = len(y) / sr
    n_fft = 8192
    lo = guitar.lowest_pitch()
    hi = guitar.highest_pitch()
    notes = []
    bounds = list(on_t) + [dur]
    rms_t, rms_db = ana.rms_times, ana.rms_db
    for k in range(len(on_t)):
        t0, t1 = bounds[k], bounds[k + 1]
        a = int((t0 + 0.035) * sr)
        b = int(min(t1 - 0.01, t0 + 0.30) * sr)
        if b - a < 0.04 * sr:
            b = int(min(t1, t0 + 0.1) * sr)
            if b - a < 0.03 * sr:
                continue
        seg = y[a:b]
        if len(seg) < n_fft:
            seg = np.pad(seg, (0, n_fft - len(seg)))
        X = stft_mag(seg, n_fft, n_fft // 4, center=False).mean(axis=0)
        mp = multipitch(X, sr, n_fft, lo, hi)
        if not mp:
            # picchi poco netti (es. bending in corso): si usa pYIN se è sicuro
            tt0, mm0 = ana.pitch.slice(t0, min(t1, t0 + 0.3))
            ok = np.isfinite(mm0)
            if len(mm0) == 0 or ok.mean() < 0.6:
                continue
            mp = [(int(round(np.median(mm0[ok][:max(3, ok.sum() // 4)]))), 1.0)]
        pitches = [p for p, _ in mp]
        # fine nota: decadimento di 30 dB o prossimo onset
        mseg = (rms_t >= t0) & (rms_t < t1)
        end = t1
        if mseg.any():
            pk = rms_db[mseg].max()
            dead = np.flatnonzero(mseg & (rms_db < pk - 30) & (rms_t > t0 + 0.05))
            if dead.size:
                end = rms_t[dead[0]]
        vel = float(np.clip((rms_db[mseg].max() + 60) / 60, 0.1, 1.0)) if mseg.any() else 0.7
        picked = ana.onset_strength(t0) >= picked_thr
        tt, mm = ana.pitch.slice(t0, end)
        vfrac = np.isfinite(mm).mean() if len(mm) else 0
        strongest = max(mp, key=lambda x: x[1] or 0)[0]
        visited = set(np.round(mm[np.isfinite(mm)]).astype(int).tolist()) if len(mm) else set()
        # candidati "spiegati" dal contorno (bending/slide nella finestra) non contano
        others = [r for p, r in mp if p != strongest and p not in visited]
        mono = len(mp) == 1 or (vfrac > 0.6 and all(r is not None and r < mono_rel_thr for r in others))
        if mono and vfrac > 0.5:
            regs = _mono_levels(tt, mm)
            if not regs:
                notes.append(Note(t0, end, strongest, vel, picked, "fallback"))
                continue
            # la prima regione eredita l'onset plettrato
            regs[0][0] = t0
            for i, (r0, r1, lev) in enumerate(regs):
                notes.append(Note(r0, r1, lev, vel, i == 0 and picked, "fallback-mono"))
        else:
            for p in pitches:
                # onset debole + nota già in risonanza -> prolunga, non duplica
                if not picked:
                    prev = [n for n in notes if n.pitch == p and abs(n.end - t0) < 0.03]
                    if prev:
                        prev[-1].end = max(prev[-1].end, end)
                        continue
                notes.append(Note(t0, end, p, vel, picked, "fallback-poly"))
    notes.sort(key=lambda n: (n.start, n.pitch))
    return notes
