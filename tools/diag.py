"""Stampa i passaggi intermedi del backend fallback (diagnostica CI)."""
import sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gt2tab.audio import load  # noqa: E402
from gt2tab.pipeline import Analysis  # noqa: E402
from gt2tab.notes import multipitch, spectral_peaks  # noqa: E402
from gt2tab.dsp import stft_mag  # noqa: E402

y, sr = load(sys.argv[1])
print("audio", y.dtype, len(y), sr, float(np.abs(y).max()))
y = (y / (np.abs(y).max() + 1e-9) * 0.9).astype(np.float32)
a = Analysis(y, sr, fmin=70, fmax=1400)
print("onsets", np.round(a.onset_times, 3))
for t0 in (0.0, 0.4, 2.4, 4.3):
    tt, mm = a.pitch.slice(t0 + 0.05, t0 + 0.15)
    seg = y[int((t0 + 0.035) * sr):int((t0 + 0.3) * sr)]
    seg = np.pad(seg, (0, max(0, 8192 - len(seg))))
    X = stft_mag(seg, 8192, 2048, center=False).mean(0)
    f, amp = spectral_peaks(X, sr, 8192)
    print(t0, "pyin", np.round(np.nanmedian(mm), 2), "picchi", np.round(69 + 12 * np.log2(f[:8] / 440), 1),
          "mp", multipitch(X, sr, 8192, 40, 86))
