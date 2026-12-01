"""Confronta la trascrizione con il ground truth della clip sintetica."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gt2tab.fretboard import Guitar  # noqa: E402
from gt2tab.pipeline import transcribe  # noqa: E402
from gt2tab.export import ascii_tab  # noqa: E402


def main(wav, truth_path, backend="fallback"):
    truth = json.loads(Path(truth_path).read_text())
    g = Guitar()
    r = transcribe(wav, g, backend=backend)
    est = sorted(r["notes"], key=lambda n: n.start)
    used, rows = set(), []
    tp = 0
    pos_ok = tech_ok = tech_n = 0
    for t in truth:
        best = None
        for n in est:
            if n.id in used or n.pitch != t["pitch"]:
                continue
            if abs(n.start - t["start"]) <= 0.06:
                best = n
                break
        if best is None:
            rows.append(f"  MANCATA  {t}")
            continue
        used.add(best.id)
        tp += 1
        sn = g.n_strings - best.string if best.string is not None else None
        pos = (sn, best.fret) == (t["string"], t["fret"])
        pos_ok += pos
        want = (t.get("link"), (t.get("bend") or {}).get("type"), (t.get("bend") or {}).get("cents"),
                "vib" if t.get("vibrato") else None)
        got = (best.link_in, (best.bend or {}).get("type"), (best.bend or {}).get("cents"),
               "vib" if best.vibrato else None)
        if any(want) or any(got):
            tech_n += 1
            tech_ok += want == got
        rows.append(f"  {'ok ' if pos else 'pos'} t={t['start']:.2f} p={t['pitch']} "
                    f"vero=c{t['string']}t{t['fret']} {want}  stimato=c{sn}t{best.fret} {got}")
    fp = len(est) - tp
    print("\n".join(rows))
    P = tp / max(1, len(est))
    R = tp / max(1, len(truth))
    print(f"\nNote: P={P:.2f} R={R:.2f} F1={2*P*R/max(1e-9,P+R):.2f}  (falsi positivi {fp})")
    print(f"Posizione corda/tasto identica: {pos_ok}/{tp}")
    print(f"Tecniche corrette: {tech_ok}/{tech_n}")
    print()
    print(ascii_tab(r["events"], g))
    extra = [n for n in est if n.id not in used]
    if extra:
        print("\nFalsi positivi:", [(round(n.start, 2), n.pitch) for n in extra])


if __name__ == "__main__":
    main(*sys.argv[1:])
