"""Finestra semplice: scegli clip, accordatura, capotasto -> tab."""
import os
import subprocess
import sys
import threading
import traceback
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from .fretboard import Guitar
from .pipeline import transcribe
from .export import ascii_tab, to_json, write_midi
from .musicxml import to_musicxml, estimate_tempo

PRESETS = {
    "Standard (E A D G B E)": "E2 A2 D3 G3 B3 E4",
    "Drop D (D A D G B E)": "D2 A2 D3 G3 B3 E4",
    "Eb standard": "Eb2 Ab2 Db3 Gb3 Bb3 Eb4",
    "D standard": "D2 G2 C3 F3 A3 D4",
    "Drop C": "C2 G2 C3 F3 A3 D4",
    "Open G (D G D G B D)": "D2 G2 D3 G3 B3 D4",
    "DADGAD": "D2 A2 D3 G3 A3 D4",
    "7 corde standard": "B1 E2 A2 D3 G3 B3 E4",
}


def open_folder(p):
    if sys.platform.startswith("win"):
        os.startfile(p)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(p)])
    else:
        subprocess.Popen(["xdg-open", str(p)])


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("gt2tab — trascrizione chitarra → tab")
        self.geometry("980x680")
        self.files = []
        self.outdir = Path.home() / "Documents" / "gt2tab"

        top = ttk.Frame(self, padding=8)
        top.pack(fill="x")
        ttk.Button(top, text="Scegli clip…", command=self.pick).grid(row=0, column=0, sticky="w")
        self.lbl_files = ttk.Label(top, text="nessun file")
        self.lbl_files.grid(row=0, column=1, columnspan=5, sticky="w", padx=8)

        ttk.Label(top, text="Accordatura").grid(row=1, column=0, sticky="w", pady=6)
        self.preset = tk.StringVar(value=list(PRESETS)[0])
        cb = ttk.Combobox(top, textvariable=self.preset, values=list(PRESETS), width=26, state="readonly")
        cb.grid(row=1, column=1, sticky="w")
        cb.bind("<<ComboboxSelected>>", lambda e: self.tuning.set(PRESETS[self.preset.get()]))
        self.tuning = tk.StringVar(value=PRESETS[self.preset.get()])
        ttk.Entry(top, textvariable=self.tuning, width=28).grid(row=1, column=2, sticky="w", padx=6)

        ttk.Label(top, text="Capotasto").grid(row=1, column=3, sticky="e")
        self.capo = tk.IntVar(value=0)
        ttk.Spinbox(top, from_=0, to=12, textvariable=self.capo, width=4).grid(row=1, column=4, sticky="w", padx=4)

        ttk.Label(top, text="Canale").grid(row=2, column=0, sticky="w")
        self.channel = tk.StringVar(value="mix")
        ttk.Combobox(top, textvariable=self.channel, values=["mix", "0 (sinistro)", "1 (destro)"],
                     width=12, state="readonly").grid(row=2, column=1, sticky="w")
        ttk.Label(top, text="BPM").grid(row=2, column=5, sticky="e")
        self.bpm = tk.StringVar(value="")
        ttk.Entry(top, textvariable=self.bpm, width=6).grid(row=2, column=6, sticky="w", padx=4)
        ttk.Label(top, text="(vuoto = automatico)").grid(row=2, column=7, sticky="w")
        ttk.Button(top, text="Cartella output…", command=self.pick_out).grid(row=2, column=2, sticky="w", padx=6)
        self.lbl_out = ttk.Label(top, text=str(self.outdir))
        self.lbl_out.grid(row=3, column=0, columnspan=6, sticky="w", pady=(4, 0))

        bar = ttk.Frame(self, padding=(8, 0))
        bar.pack(fill="x")
        self.btn = ttk.Button(bar, text="Trascrivi", command=self.run)
        self.btn.pack(side="left")
        ttk.Button(bar, text="Apri cartella output", command=lambda: open_folder(self.outdir)).pack(side="left", padx=6)
        ttk.Button(bar, text="Apri spartito", command=self.open_score).pack(side="left")
        self.prog = ttk.Progressbar(bar, mode="indeterminate", length=200)
        self.prog.pack(side="left", padx=10)

        self.txt = tk.Text(self, font=("Menlo" if sys.platform == "darwin" else "Consolas", 10), wrap="none")
        self.txt.pack(fill="both", expand=True, padx=8, pady=8)

    def log(self, s):
        self.after(0, lambda: (self.txt.insert("end", s + "\n"), self.txt.see("end")))

    def open_score(self):
        """Apre l'ultimo .musicxml con il programma associato (MuseScore/Guitar Pro)."""
        xs = sorted(self.outdir.glob("*.musicxml"), key=lambda p: p.stat().st_mtime) if self.outdir.exists() else []
        if not xs:
            messagebox.showinfo("gt2tab", "Nessuno spartito ancora: premi Trascrivi.")
            return
        open_folder(xs[-1])

    def pick(self):
        f = filedialog.askopenfilenames(title="Clip DI", filetypes=[("Audio", "*.wav *.aif *.aiff *.flac"), ("Tutti", "*.*")])
        if f:
            self.files = list(f)
            self.lbl_files.config(text=", ".join(Path(x).name for x in self.files))

    def pick_out(self):
        d = filedialog.askdirectory(title="Cartella output")
        if d:
            self.outdir = Path(d)
            self.lbl_out.config(text=d)

    def run(self):
        if not self.files:
            messagebox.showinfo("gt2tab", "Scegli almeno una clip.")
            return
        try:
            g = Guitar(self.tuning.get().split(), int(self.capo.get()))
        except Exception as e:
            messagebox.showerror("Accordatura", str(e))
            return
        ch = None if self.channel.get() == "mix" else int(self.channel.get()[0])
        try:
            bpm = float(self.bpm.get().replace(",", ".")) if self.bpm.get().strip() else None
        except ValueError:
            messagebox.showerror("BPM", "BPM non valido")
            return
        self.btn.config(state="disabled")
        self.prog.start(12)
        self.txt.delete("1.0", "end")
        threading.Thread(target=self._work, args=(list(self.files), g, ch, bpm), daemon=True).start()

    def _work(self, files, g, ch, bpm):
        try:
            self.outdir.mkdir(parents=True, exist_ok=True)
            for f in files:
                self.log(f"== {Path(f).name}")
                r = transcribe(f, g, channel=ch, log=self.log)
                stem = Path(f).stem
                tab = ascii_tab(r["events"], g)
                (self.outdir / f"{stem}.tab.txt").write_text(tab, encoding="utf-8")
                (self.outdir / f"{stem}.json").write_text(
                    to_json(r["notes"], g, dict(source=str(f), backend=r["backend"])), encoding="utf-8")
                write_midi(self.outdir / f"{stem}.mid", r["notes"], g)
                b = bpm or estimate_tempo(r["analysis"])
                (self.outdir / f"{stem}.musicxml").write_text(
                    to_musicxml(r["events"], g, b, title=stem), encoding="utf-8")
                self.log(f"Tempo: {b:.0f} BPM  ->  {stem}.musicxml (apri con MuseScore o Guitar Pro)")
                self.log(tab + "\n")
            self.log(f"Fatto. File in {self.outdir}")
        except Exception:
            self.log(traceback.format_exc())
        finally:
            self.after(0, lambda: (self.prog.stop(), self.btn.config(state="normal")))


def main():
    App().mainloop()
