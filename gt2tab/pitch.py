"""Tracking della f0.

- pyin(): implementazione pYIN (Mauch & Dixon 2014) in numpy: candidati YIN
  multi-soglia con prior Beta + HMM voiced/unvoiced decodificato con Viterbi
  a banda. Hop piccolo (5.8 ms) per seguire bene bending e vibrato.
- crepe(): wrapper opzionale torchcrepe, se installato.
- guided_contour(): f0 "guidata" da una nota nota (salienza armonica in una
  finestra di cent), funziona anche dentro gli accordi dove pYIN non regge.
"""
import numpy as np
from scipy.stats import beta as beta_dist
from numpy.lib.stride_tricks import sliding_window_view

from .dsp import frames, stft_mag


def hz_to_midi(f):
    return 69.0 + 12.0 * np.log2(np.asarray(f, dtype=float) / 440.0)


def midi_to_hz(m):
    return 440.0 * 2.0 ** ((np.asarray(m, dtype=float) - 69.0) / 12.0)


class PitchTrack:
    """f0 per frame. midi = NaN dove non c'è voce."""

    def __init__(self, times, midi, voiced_prob, hop_s):
        self.times = times
        self.midi = midi
        self.voiced_prob = voiced_prob
        self.hop_s = hop_s
        self.tuning_offset = 0.0  # semitoni, già sottratti da midi

    def slice(self, t0, t1):
        i0 = max(0, int(np.floor(t0 / self.hop_s)))
        i1 = min(len(self.times), int(np.ceil(t1 / self.hop_s)) + 1)
        return self.times[i0:i1], self.midi[i0:i1]

    def estimate_tuning(self):
        """Scarto medio dall'accordatura A440 (media circolare delle
        deviazioni dal semitono più vicino sui frame stabili)."""
        m = self.midi
        v = np.isfinite(m)
        if v.sum() < 50:
            return 0.0
        d = np.diff(m)
        stable = v.copy()
        stable[1:] &= np.isfinite(d) & (np.abs(np.nan_to_num(d)) < 0.03)
        dev = m[stable]
        if len(dev) < 50:
            return 0.0
        ang = np.angle(np.mean(np.exp(2j * np.pi * dev)))
        return float(ang / (2 * np.pi))

    def apply_tuning(self, offset):
        self.midi = self.midi - offset
        self.tuning_offset = offset


def _cmnd(fr, max_period):
    """Cumulative mean normalized difference function (YIN), vettoriale."""
    F, L = fr.shape
    W = L - max_period - 1
    n = 1 << int(np.ceil(np.log2(L + W)))
    X = np.fft.rfft(fr, n, axis=1)
    Xw = np.fft.rfft(fr[:, :W], n, axis=1)
    corr = np.fft.irfft(X * np.conj(Xw), n, axis=1)[:, : max_period + 2]
    cs = np.concatenate([np.zeros((F, 1)), np.cumsum(fr.astype(np.float64) ** 2, axis=1)], axis=1)
    taus = np.arange(max_period + 2)
    e_tau = cs[:, taus + W] - cs[:, taus]
    d = e_tau[:, :1] + e_tau - 2 * corr
    d[:, 0] = 0
    d = np.maximum(d, 0)
    cum = np.cumsum(d[:, 1:], axis=1)
    out = np.ones_like(d)
    with np.errstate(divide="ignore", invalid="ignore"):
        out[:, 1:] = d[:, 1:] * taus[1:] / cum
    out[~np.isfinite(out)] = 1.0
    return out


def pyin(y, sr, fmin=60.0, fmax=1400.0, frame_length=None, hop=128,
         n_thresholds=100, beta=(2, 18), boltzmann=2.0, resolution=0.1,
         max_transition_rate=35.92, switch_prob=0.01, no_trough_prob=0.01,
         silence_db=-55.0):
    min_p = max(2, int(np.floor(sr / fmax)))
    if frame_length is None:
        # finestra più corta possibile: meno "spalmatura" su legati/slide
        frame_length = 1 << int(np.ceil(np.log2(2.2 * sr / fmin)))
    max_p = min(frame_length - 2, int(np.ceil(sr / fmin)))
    if frame_length - max_p - 1 < max_p:
        raise ValueError("frame_length troppo corto per fmin")
    fr = frames(y.astype(np.float64), frame_length, hop, center=True)
    F = fr.shape[0]
    cm = _cmnd(fr, max_p)

    rms = np.sqrt((fr ** 2).mean(axis=1))
    silent = 20 * np.log10(rms + 1e-12) < 20 * np.log10(rms.max() + 1e-12) + silence_db

    thr = np.linspace(0, 1, n_thresholds + 1)
    bp = np.diff(beta_dist.cdf(thr, *beta))

    seg = cm[:, min_p - 1: max_p + 2]
    is_tr = (seg[:, 1:-1] < seg[:, :-2]) & (seg[:, 1:-1] <= seg[:, 2:])

    nb = int(np.ceil(12 * np.log2(fmax / fmin) / resolution)) + 1
    obs_v = np.zeros((F, nb))
    cand_f = [None] * F
    vprob = np.zeros(F)
    lam = boltzmann
    for i in range(F):
        if silent[i]:
            continue
        tr = np.flatnonzero(is_tr[i]) + min_p
        if tr.size == 0:
            continue
        h = cm[i, tr]
        below = h[:, None] < thr[None, 1:]
        pos = np.cumsum(below, axis=0) - 1
        nbel = below.sum(axis=0)
        with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
            norm = (1 - np.exp(-lam)) / (1 - np.exp(-lam * nbel))
        norm[nbel == 0] = 0
        prior = np.where(below, norm[None, :] * np.exp(-lam * pos), 0.0)
        probs = prior @ bp
        g = np.argmin(h)
        probs[g] += no_trough_prob * bp[~below[g]].sum()
        a, b, c = cm[i, tr - 1], cm[i, tr], cm[i, tr + 1]
        den = a - 2 * b + c
        shift = np.where(np.abs(den) > 1e-12, 0.5 * (a - c) / den, 0.0)
        tau = tr + np.clip(shift, -1, 1)
        f0 = sr / tau
        ok = (f0 >= fmin) & (f0 <= fmax)
        f0, probs = f0[ok], probs[ok]
        if f0.size == 0:
            continue
        bins = np.clip(np.round(12 * np.log2(f0 / fmin) / resolution).astype(int), 0, nb - 1)
        np.add.at(obs_v[i], bins, probs)
        vprob[i] = min(1.0, probs.sum())
        cand_f[i] = (bins, f0, probs)

    # --- HMM Viterbi a banda ---
    K = max(1, int(round(max_transition_rate * 12 * hop / sr / resolution)))
    d = np.arange(-K, K + 1)
    w = (K + 1 - np.abs(d)).astype(float)
    logk = np.log(w / w.sum())
    ls, lns = np.log(switch_prob), np.log(1 - switch_prob)
    tiny = 1e-30
    log_ov = np.log(obs_v + tiny)
    log_ou = np.log((1 - vprob)[:, None] / nb + tiny)

    def window(prev):
        p = np.pad(prev, (K, K), constant_values=-np.inf)
        return sliding_window_view(p, 2 * K + 1)  # (nb, 2K+1): prev[s+d]

    V = np.full(nb, -np.log(2 * nb)) + log_ov[0]
    U = np.full(nb, -np.log(2 * nb)) + log_ou[0]
    bpV = np.zeros((F, nb), dtype=np.int16)
    bpU = np.zeros((F, nb), dtype=np.int16)
    W2 = 2 * K + 1
    for t in range(1, F):
        wv, wu = window(V), window(U)
        cv = np.concatenate([wv + logk + lns, wu + logk + ls], axis=1)
        cu = np.concatenate([wv + logk + ls, wu + logk + lns], axis=1)
        av, au = cv.argmax(1), cu.argmax(1)
        r = np.arange(nb)
        V = cv[r, av] + log_ov[t]
        U = cu[r, au] + log_ou[t]
        bpV[t], bpU[t] = av, au
        m = max(V.max(), U.max())
        V -= m
        U -= m
    # backtrack
    state_v = V.max() >= U.max()
    s = int(V.argmax() if state_v else U.argmax())
    path_bin = np.zeros(F, dtype=int)
    path_voiced = np.zeros(F, dtype=bool)
    for t in range(F - 1, -1, -1):
        path_bin[t], path_voiced[t] = s, state_v
        if t == 0:
            break
        code = int(bpV[t, s] if state_v else bpU[t, s])
        from_u = code >= W2
        off = (code % W2) - K
        s = int(np.clip(s + off, 0, nb - 1))
        state_v = not from_u

    midi = np.full(F, np.nan)
    base = hz_to_midi(fmin)
    for t in range(F):
        if not path_voiced[t] or cand_f[t] is None:
            continue
        bins, f0, probs = cand_f[t]
        near = np.abs(bins - path_bin[t]) <= 2
        if near.any():
            j = np.flatnonzero(near)[np.argmax(probs[near])]
            midi[t] = hz_to_midi(f0[j])
        else:
            midi[t] = base + path_bin[t] * resolution
    times = np.arange(F) * hop / sr
    return PitchTrack(times, midi, vprob, hop / sr)


def crepe(y, sr, hop=128, fmin=60.0, fmax=1400.0, model="full", device=None):
    """torchcrepe (se installato). Restituisce PitchTrack sullo stesso hop."""
    import torch
    import torchcrepe
    from scipy.signal import resample_poly
    y16 = resample_poly(y, 16000, sr).astype(np.float32)
    hop16 = int(round(hop * 16000 / sr))
    audio = torch.from_numpy(y16)[None]
    f0, per = torchcrepe.predict(audio, 16000, hop16, fmin, fmax, model,
                                 batch_size=512, device=device or "cpu",
                                 return_periodicity=True)
    f0, per = f0[0].numpy(), per[0].numpy()
    per = torchcrepe.filter.median(torch.from_numpy(per)[None], 3)[0].numpy()
    midi = hz_to_midi(np.maximum(f0, 1e-3))
    midi[per < 0.45] = np.nan
    times = np.arange(len(midi)) * hop16 / 16000
    return PitchTrack(times, midi, per, hop16 / 16000)


def guided_contour(y, sr, t0, t1, midi_nominal, lo=-150, hi=350, step=5,
                   n_fft=4096, hop=128, n_harm=6):
    """Contorno (semitoni assoluti) di UNA nota anche dentro un accordo:
    per ogni frame massimizza la salienza armonica in [lo, hi] cent attorno
    alla nota nominale."""
    pad = n_fft // 2
    a = max(0, int(t0 * sr) - pad)
    b = min(len(y), int(t1 * sr) + pad)
    seg = y[a:b]
    if len(seg) < n_fft:
        return np.array([]), np.array([])
    S = np.sqrt(stft_mag(seg, n_fft, hop, center=False))
    times = (a + np.arange(S.shape[0]) * hop + n_fft / 2) / sr
    cents = np.arange(lo, hi + step, step)
    f = midi_to_hz(midi_nominal) * 2 ** (cents / 1200)
    sal = np.zeros((S.shape[0], len(cents)))
    for h in range(1, n_harm + 1):
        bpos = h * f * n_fft / sr
        ok = bpos < S.shape[1] - 2
        b0 = np.floor(bpos[ok]).astype(int)
        fr = bpos[ok] - b0
        val = S[:, b0] * (1 - fr) + S[:, b0 + 1] * fr
        sal[:, ok] += (0.85 ** (h - 1)) * val
    k = sal.argmax(1)
    kk = np.clip(k, 1, len(cents) - 2)
    r = np.arange(len(k))
    A, B, C = sal[r, kk - 1], sal[r, kk], sal[r, kk + 1]
    den = A - 2 * B + C
    sh = np.where(np.abs(den) > 1e-12, 0.5 * (A - C) / den, 0)
    c = cents[kk] + np.clip(sh, -1, 1) * step
    from scipy.signal import medfilt
    c = medfilt(c, 5)
    m = (times >= t0) & (times <= t1)
    return times[m], midi_nominal + c[m] / 100.0
