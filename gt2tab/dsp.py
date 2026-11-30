"""Utility DSP: STFT, onset envelope, peak picking."""
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from scipy.ndimage import maximum_filter1d, uniform_filter1d


def frames(y, n, hop, center=True):
    if center:
        y = np.pad(y, (n // 2, n // 2))
    if len(y) < n:
        y = np.pad(y, (0, n - len(y)))
    return sliding_window_view(y, n)[::hop]


def stft_mag(y, n_fft, hop, center=True):
    fr = frames(y, n_fft, hop, center)
    win = np.hanning(n_fft).astype(np.float32)
    return np.abs(np.fft.rfft(fr * win, axis=1)).astype(np.float32)


def onset_envelope(y, sr, n_fft=2048, hop=128):
    """SuperFlux semplificato: flusso spettrale positivo su log-magnitudo,
    con max-filter in frequenza (riduce falsi onset da vibrato/bending)."""
    S = stft_mag(y, n_fft, hop)
    L = np.log1p(100.0 * S)
    Lm = maximum_filter1d(L, size=5, axis=1)
    lag = 2
    flux = np.maximum(L[lag:] - Lm[:-lag], 0.0).sum(axis=1)
    flux = np.concatenate([np.zeros(lag), flux])
    ref = np.percentile(flux, 99.5) + 1e-9
    env = np.clip(flux / ref, 0, 1.5)
    times = np.arange(len(env)) * hop / sr
    return env, times


def pick_peaks(env, fps, delta=0.08, wait=0.045, max_win=0.03, avg_win=0.10):
    wm = max(1, int(max_win * fps))
    wa = max(1, int(avg_win * fps))
    mx = maximum_filter1d(env, size=2 * wm + 1)
    avg = uniform_filter1d(env, size=2 * wa + 1)
    cand = np.flatnonzero((env == mx) & (env >= avg + delta) & (env > 0))
    out, last = [], -1e9
    w = int(wait * fps)
    for c in cand:
        if c - last >= w:
            out.append(c)
            last = c
    return np.array(out, dtype=int)


def moving_average_nan(x, n):
    """Media mobile che ignora i NaN (n campioni, centrata)."""
    n = max(1, int(n))
    v = np.isfinite(x)
    xs = np.where(v, x, 0.0)
    num = uniform_filter1d(xs, n, mode="nearest")
    den = uniform_filter1d(v.astype(float), n, mode="nearest")
    with np.errstate(invalid="ignore", divide="ignore"):
        out = num / den
    out[den < 1e-6] = np.nan
    return out
