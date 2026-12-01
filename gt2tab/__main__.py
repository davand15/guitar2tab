"""python -m gt2tab clip.wav [--tuning E2 A2 D3 G3 B3 E4] [--capo 0] [--out out/]"""
import argparse
from pathlib import Path

from .fretboard import Guitar
from .pipeline import transcribe
from .export import ascii_tab, to_json, write_midi
from .musicxml import to_musicxml, estimate_tempo


def main():
    from . import __version__
    ap = argparse.ArgumentParser(description=f"gt2tab {__version__}: trascrizione chitarra DI -> tablatura")
    ap.add_argument("audio")
    ap.add_argument("--tuning", nargs="+", default=["E2", "A2", "D3", "G3", "B3", "E4"],
                    help="dalla corda più grave alla più acuta")
    ap.add_argument("--capo", type=int, default=0)
    ap.add_argument("--frets", type=int, default=22)
    ap.add_argument("--backend", choices=["auto", "basic_pitch", "fallback"], default="auto")
    ap.add_argument("--tracker", choices=["pyin", "crepe"], default="pyin")
    ap.add_argument("--channel", type=int, default=None, help="usa solo questo canale (0/1)")
    ap.add_argument("--bpm", type=float, default=None, help="tempo (default: stimato)")
    ap.add_argument("--out", default="out")
    a = ap.parse_args()

    g = Guitar(a.tuning, a.capo, a.frets)
    r = transcribe(a.audio, g, a.backend, a.tracker, a.channel)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = Path(a.audio).stem
    tab = ascii_tab(r["events"], g)
    (out / f"{stem}.tab.txt").write_text(tab, encoding="utf-8")
    (out / f"{stem}.json").write_text(to_json(r["notes"], g, dict(source=str(a.audio), backend=r["backend"])), encoding="utf-8")
    write_midi(out / f"{stem}.mid", r["notes"], g)
    bpm = a.bpm or estimate_tempo(r["analysis"])
    (out / f"{stem}.musicxml").write_text(to_musicxml(r["events"], g, bpm, title=stem), encoding="utf-8")
    print(tab)
    print(f"\nScritti: {out}/{stem}.tab.txt  .musicxml  .json  .mid   (tempo {bpm:.0f} BPM)")


if __name__ == "__main__":
    main()
