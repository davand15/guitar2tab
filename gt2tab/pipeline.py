"""Pipeline completa audio -> tab."""
import time
import numpy as np

from .audio import load
from .dsp import onset_envelope, pick_peaks, frames
from . import pitch as P
from .notes import basic_pitch_available, transcribe_basic_pitch, transcribe_fallback
from .techniques import link_chains, attach_contours, analyze_note
from .fretboard import assign_frets


class Analysis:
    def __init__(self, y, sr, tracker="pyin", hop=128, fmin=60.0, fmax=1400.0, onset_delta=0.08):
        self.y, self.sr = y, sr
        # padding iniziale così un attacco a t=0 resta un picco rilevabile
        pad = int(0.1 * sr)
        env, env_t = onset_envelope(np.concatenate([np.zeros(pad, y.dtype), y]), sr, n_fft=1024, hop=hop)
        # compensazione del ritardo/anticipo del picco di flusso (~ -10 ms)
        self.env, self.env_t = env, env_t - pad / sr + 0.010
        fps = sr / hop
        self.onsets = pick_peaks(self.env, fps, delta=onset_delta)
        self.onset_times = np.maximum(0.0, self.env_t[self.onsets])
        fr = frames(y, 1024, 256)
        self.rms_db = 20 * np.log10(np.sqrt((fr ** 2).mean(1)) + 1e-9)
        self.rms_times = np.arange(len(self.rms_db)) * 256 / sr
        if tracker == "crepe":
            self.pitch = P.crepe(y, sr, hop=hop, fmin=fmin, fmax=fmax)
        else:
            self.pitch = P.pyin(y, sr, fmin=fmin, fmax=fmax, hop=hop)
        off = self.pitch.estimate_tuning()
        if abs(off) > 0.05:
            self.pitch.apply_tuning(off)

    def onset_strength(self, t, win=0.025):
        m = (self.env_t >= t - win) & (self.env_t <= t + win)
        return float(self.env[m].max()) if m.any() else 0.0


def transcribe(path, guitar, backend="auto", tracker="pyin", channel=None, log=print):
    T = time.time()
    y, sr = load(path, 22050, channel)
    y = (y / (np.abs(y).max() + 1e-9) * 0.9).astype(np.float32)
    fmin = P.midi_to_hz(guitar.lowest_pitch() - 3)
    fmax = P.midi_to_hz(guitar.highest_pitch() + 4)
    ana = Analysis(y, sr, tracker=tracker, fmin=float(fmin), fmax=float(fmax))
    log(f"[analisi] {len(y)/sr:.1f}s  onset={len(ana.onset_times)}  "
        f"accordatura stimata {ana.pitch.tuning_offset*100:+.0f} cent  ({time.time()-T:.1f}s)")
    if backend == "auto":
        backend = "basic_pitch" if basic_pitch_available() else "fallback"
    if backend == "basic_pitch":
        notes = transcribe_basic_pitch(path, float(fmin), float(fmax))
    else:
        notes = transcribe_fallback(ana, guitar)
    log(f"[note] backend={backend}  note grezze={len(notes)}")
    notes = link_chains(notes, ana)
    attach_contours(notes, ana)
    for n in notes:
        analyze_note(n)
    notes = [n for n in notes if n.end - n.start >= 0.03 or n.link_in]
    events = assign_frets(notes, guitar)
    log(f"[tab] note={len(notes)} eventi={len(events)}  totale {time.time()-T:.1f}s")
    return dict(notes=notes, events=events, analysis=ana, backend=backend)
