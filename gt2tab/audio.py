"""I/O audio. Ordine: soundfile (incluso nell'installer) -> scipy (solo WAV)
-> ffmpeg (se presente nel PATH, per formati compressi)."""
import shutil
import subprocess
from math import gcd
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly


def _to_mono(x, channel):
    if x.ndim == 1:
        return x
    if channel is not None:
        return x[:, int(channel)]
    return x.mean(axis=1)


def _resample(x, sr_in, sr_out):
    if sr_in == sr_out:
        return x.astype(np.float32)
    g = gcd(int(sr_in), int(sr_out))
    return resample_poly(x, sr_out // g, sr_in // g).astype(np.float32)


def load(path, sr=22050, channel=None):
    """Carica audio mono float32.

    channel: None = mixdown; 0/1 = solo quel canale (utile se il Quad Cortex
    registra DI su un canale e processato sull'altro).
    """
    path = Path(path)
    try:
        import soundfile as sf
        x, sr_in = sf.read(str(path), dtype="float32", always_2d=False)
        return _resample(_to_mono(x, channel), sr_in, sr), sr
    except ImportError:
        pass
    except Exception:
        if path.suffix.lower() not in (".wav", ".wave"):
            return _load_ffmpeg(path, sr, channel)
    if path.suffix.lower() in (".wav", ".wave"):
        try:
            sr_in, x = wavfile.read(str(path))
        except Exception:
            return _load_ffmpeg(path, sr, channel)
        if x.dtype.kind == "i":
            x = x.astype(np.float32) / float(np.iinfo(x.dtype).max)
        elif x.dtype.kind == "u":
            x = (x.astype(np.float32) - 128) / 128.0
        return _resample(_to_mono(x.astype(np.float32), channel), sr_in, sr), sr
    return _load_ffmpeg(path, sr, channel)


def _load_ffmpeg(path, sr, channel):
    if not shutil.which("ffmpeg"):
        raise RuntimeError(f"Formato non supportato senza ffmpeg: {path.suffix}. Usa WAV/AIFF/FLAC.")
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-i", str(path)]
    cmd += ["-af", f"pan=mono|c0=c{int(channel)}"] if channel is not None else ["-ac", "1"]
    cmd += ["-ar", str(sr), "-f", "f32le", "-"]
    out = subprocess.run(cmd, capture_output=True, check=True).stdout
    y = np.frombuffer(out, dtype=np.float32).copy()
    if y.size == 0:
        raise ValueError(f"Nessun audio decodificato da {path}")
    return y, sr


def save_wav(path, y, sr):
    wavfile.write(str(path), sr, (np.clip(y, -1, 1) * 32767).astype(np.int16))
