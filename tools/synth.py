"""Genera una clip chitarra sintetica (additiva, con inarmonicità) con
ground truth: note, corde/tasti, bending, vibrato, slide, legati, accordi."""
import json
import sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gt2tab.fretboard import Guitar  # noqa: E402
from gt2tab.audio import save_wav  # noqa: E402

SR = 44100
G = Guitar()

# (start, dur, corda[1=e acuta], tasto, extra)
SPEC = [
    (0.00, 0.35, 1, 5, {}),
    (0.40, 0.20, 2, 8, {}),
    (0.60, 0.25, 2, 5, {"link": "p"}),
    (0.90, 0.85, 3, 7, {"bend": 200, "release": True}),
    (1.90, 0.20, 3, 5, {}),
    (2.10, 0.25, 3, 7, {"link": "h"}),
    (2.40, 0.80, 1, 5, {"vibrato": (5.5, 40)}),
    (3.40, 0.20, 4, 7, {}),
    (3.60, 0.45, 4, 9, {"link": "/"}),
    (4.30, 1.20, "chord", [(5, 0), (4, 2), (3, 2), (2, 1), (1, 0)], {}),
    (5.80, 1.20, "chord", [(6, 3), (5, 2), (4, 0), (3, 0), (2, 3), (1, 3)], {}),
    (7.30, 0.70, 2, 7, {"prebend": 200}),
    (8.30, 0.50, 6, 3, {}),
]


def tone(f_contour, amp, decay=2.2, picked=True, B=1.2e-4, seed=0):
    n = len(f_contour)
    t = np.arange(n) / SR
    out = np.zeros(n)
    rng = np.random.default_rng(seed)
    f0 = float(np.median(f_contour))
    for h in range(1, 30):
        fh = h * np.sqrt(1 + B * h * h)
        if fh * f0 > SR / 2.3:
            break
        a = abs(np.sin(np.pi * h * 0.13)) / h ** 0.9
        env = np.exp(-t * (decay + 0.45 * h))
        ph = 2 * np.pi * np.cumsum(f_contour * fh) / SR + rng.uniform(0, 2 * np.pi)
        out += a * env * np.sin(ph)
    att = np.minimum(1, t / (0.002 if picked else 0.006))
    out *= att
    if picked:
        nb = int(0.006 * SR)
        burst = rng.standard_normal(nb) * np.exp(-np.arange(nb) / (0.0015 * SR))
        out[:nb] += 0.6 * burst
    rel = np.minimum(1, (n - np.arange(n)) / (0.01 * SR))
    return amp * out * rel


def hz(m):
    return 440 * 2 ** ((m - 69) / 12)


def pitch_of(string, fret):
    return G.open_pitch(G.n_strings - string) + fret


def build(spec=SPEC, seed=1):
    total = max(s[0] + s[1] for s in spec) + 0.6
    y = np.zeros(int(total * SR))
    truth = []
    i = 0
    rng = np.random.default_rng(seed)
    while i < len(spec):
        st, du, s, f, ex = spec[i]
        if s == "chord":
            for k, (cs, cf) in enumerate(f):
                p = pitch_of(cs, cf)
                o = st + 0.012 * k
                n = int((du - 0.012 * k) * SR)
                y[int(o * SR):int(o * SR) + n] += tone(np.full(n, hz(p)), 0.18, 1.6, seed=rng.integers(1e9))
                truth.append(dict(start=o, end=st + du, pitch=p, string=cs, fret=cf))
            i += 1
            continue
        # gruppo legato/slide: nota + successive con "link"
        grp = [spec[i]]
        while i + 1 < len(spec) and "link" in spec[i + 1][4]:
            i += 1
            grp.append(spec[i])
        i += 1
        g0 = grp[0][0]
        g1 = grp[-1][0] + grp[-1][1]
        n = int((g1 - g0) * SR)
        tt = np.arange(n) / SR
        m = np.zeros(n)
        for j, (gs, gd, _, gf, gex) in enumerate(grp):
            a = int((gs - g0) * SR)
            if gex.get("link") == "/" or gex.get("link") == "\\":
                prev = grp[j - 1][3]
                steps = list(range(prev, gf + 1)) if gf > prev else list(range(prev, gf - 1, -1))
                sl = 0.07
                for q, fr in enumerate(steps):
                    b0 = a + int(q * sl / len(steps) * SR)
                    m[b0:] = pitch_of(s, fr)
                truth.append(dict(start=gs, end=gs + gd, pitch=pitch_of(s, gf), string=s, fret=gf, link=gex["link"]))
                continue
            m[a:] = pitch_of(s, gf)
            tr = dict(start=gs, end=gs + gd, pitch=pitch_of(s, gf), string=s, fret=gf)
            if "link" in gex:
                tr["link"] = gex["link"]
            if "bend" in gex:
                c = gex["bend"] / 100
                seg = tt[a:] - tt[a]
                rise = np.clip((seg - 0.12) / 0.14, 0, 1)
                fall = np.clip((seg - 0.50) / 0.15, 0, 1) if gex.get("release") else 0
                shape = (0.5 - 0.5 * np.cos(np.pi * rise)) * (1 - (0.5 - 0.5 * np.cos(np.pi * fall)))
                m[a:] += c * shape
                tr["bend"] = dict(cents=gex["bend"], release=gex.get("release", False), type="bend")
            if "prebend" in gex:
                c = gex["prebend"] / 100
                seg = tt[a:] - tt[a]
                fall = np.clip((seg - 0.2) / 0.18, 0, 1)
                m[a:] += c * (1 - (0.5 - 0.5 * np.cos(np.pi * fall)))
                tr["bend"] = dict(cents=gex["prebend"], release=True, type="prebend")
            if "vibrato" in gex:
                r, d = gex["vibrato"]
                seg = tt[a:] - tt[a]
                ramp = np.clip((seg - 0.1) / 0.15, 0, 1)
                m[a:] += ramp * d / 100 * (0.5 - 0.5 * np.cos(2 * np.pi * r * seg))
                tr["vibrato"] = dict(rate_hz=r, depth_cents=d)
            truth.append(tr)
        # sintesi continua con ri-eccitazione morbida sui legati
        f_c = hz(m)
        sig = tone(f_c, 0.35, 1.8, seed=rng.integers(1e9))
        for j, (gs, gd, _, gf, gex) in enumerate(grp[1:], 1):
            if gex.get("link") in ("h", "p"):
                a = int((gs - g0) * SR)
                k = tone(f_c[a:], 0.22, 1.8, picked=False, seed=rng.integers(1e9))
                fade = np.clip(np.arange(n - a) / (0.004 * SR), 0, 1)
                sig[a:] = sig[a:] * (1 - fade) * 0.15 + k
        y[int(g0 * SR):int(g0 * SR) + n] += sig
    y += 10 ** (-70 / 20) * np.random.default_rng(3).standard_normal(len(y))
    y /= np.abs(y).max() / 0.8
    return y, truth


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "synth")
    out.mkdir(parents=True, exist_ok=True)
    y, truth = build()
    save_wav(out / "synth_lick.wav", y, SR)
    (out / "synth_lick.truth.json").write_text(json.dumps(truth, indent=1))
    print(f"scritto {out}/synth_lick.wav ({len(y)/SR:.1f}s), {len(truth)} note")
