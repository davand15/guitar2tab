"""Interfaccia gt2tab. Si apre subito: il motore di trascrizione (numpy,
scipy, Basic Pitch) si carica in background mentre la finestra è già visibile."""
import json
import os
import subprocess
import sys
import threading
import traceback
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from . import __version__
try:
    from ._build import BUILD
except Exception:
    BUILD = "locale"
VERSION_TXT = f"v{__version__} · build {BUILD}"
from .tabview import render, SANS, MONO

BG, PANEL, CARD, BORDER = "#101217", "#171a21", "#1f232c", "#2b303b"
TEXT, MUTED, ACCENT, ACCENT_H, OK, ERR = "#e7e9ee", "#8d95a8", "#ff6a3d", "#ff8a63", "#3ecf8e", "#ff5f6d"

PRESETS = {
    "Standard": "E2 A2 D3 G3 B3 E4",
    "Drop D": "D2 A2 D3 G3 B3 E4",
    "Eb standard": "Eb2 Ab2 Db3 Gb3 Bb3 Eb4",
    "D standard": "D2 G2 C3 F3 A3 D4",
    "Drop C#": "C#2 G#2 C#3 F#3 A#3 D#4",
    "Drop C": "C2 G2 C3 F3 A3 D4",
    "Open G": "D2 G2 D3 G3 B3 D4",
    "Open D": "D2 A2 D3 F#3 A3 D4",
    "DADGAD": "D2 A2 D3 G3 A3 D4",
    "7 corde (B)": "B1 E2 A2 D3 G3 B3 E4",
    "Personalizzata": "",
}
SETTINGS = Path.home() / ".gt2tab.json"


def open_path(p):
    if sys.platform.startswith("win"):
        os.startfile(str(p))  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(p)])
    else:
        subprocess.Popen(["xdg-open", str(p)])


class FlatButton(tk.Label):
    """Pulsante piatto (tk.Button ignora i colori su macOS)."""

    def __init__(self, master, text, command, primary=False, small=False, **kw):
        self.bg = ACCENT if primary else CARD
        self.bg_h = ACCENT_H if primary else BORDER
        self.fg = "#ffffff" if primary else TEXT
        size = 10 if small else (14 if primary else 11)
        super().__init__(master, text=text, bg=self.bg, fg=self.fg, cursor="hand2",
                         font=(SANS, size, "bold" if primary else "normal"),
                         padx=14 if not small else 10, pady=10 if primary else (4 if small else 7), **kw)
        self.command = command
        self.enabled = True
        self.bind("<Enter>", lambda e: self.enabled and self.config(bg=self.bg_h))
        self.bind("<Leave>", lambda e: self.config(bg=self.bg if self.enabled else BORDER))
        self.bind("<Button-1>", lambda e: self.enabled and self.command())

    def set_enabled(self, on):
        self.enabled = on
        self.config(bg=self.bg if on else BORDER, fg=self.fg if on else MUTED,
                    cursor="hand2" if on else "arrow")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"gt2tab {VERSION_TXT}")
        self.geometry("1180x780")
        self.minsize(960, 620)
        self.configure(bg=BG)
        self.engine = None
        self.files, self.results, self.current = [], {}, None
        self.outdir = Path.home() / "Documents" / "gt2tab"
        self._style()
        self._layout()
        self._load_settings()
        self.status("Caricamento del motore di trascrizione…", MUTED)
        threading.Thread(target=self._load_engine, daemon=True).start()

    # ------------------------------------------------------------ stile
    def _style(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure("TCombobox", fieldbackground=CARD, background=CARD, foreground=TEXT,
                     arrowcolor=TEXT, bordercolor=BORDER, lightcolor=CARD, darkcolor=CARD,
                     selectbackground=CARD, selectforeground=TEXT, padding=6)
        st.map("TCombobox", fieldbackground=[("readonly", CARD)], foreground=[("readonly", TEXT)])
        self.option_add("*TCombobox*Listbox.background", CARD)
        self.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        self.option_add("*TCombobox*Listbox.font", (SANS, 11))
        st.configure("Accent.Horizontal.TProgressbar", troughcolor=CARD, background=ACCENT,
                     bordercolor=CARD, lightcolor=ACCENT, darkcolor=ACCENT, thickness=6)
        st.configure("Vertical.TScrollbar", background=CARD, troughcolor=PAPER_T, bordercolor=PAPER_T,
                     arrowcolor=MUTED, lightcolor=CARD, darkcolor=CARD)

    def _label(self, parent, text, size=11, color=TEXT, bold=False, **kw):
        return tk.Label(parent, text=text, bg=parent["bg"], fg=color,
                        font=(SANS, size, "bold" if bold else "normal"), **kw)

    def _entry(self, parent, var, width=8):
        return tk.Entry(parent, textvariable=var, width=width, bg=CARD, fg=TEXT, insertbackground=TEXT,
                        relief="flat", font=(SANS, 12), highlightthickness=1,
                        highlightbackground=BORDER, highlightcolor=ACCENT)

    def _section(self, parent, title):
        self._label(parent, title.upper(), 9, MUTED, True).pack(anchor="w", pady=(16, 6))

    # ------------------------------------------------------------ layout
    def _layout(self):
        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=22, pady=(16, 8))
        logo = tk.Frame(head, bg=BG)
        logo.pack(side="left")
        self._label(logo, "gt2tab", 22, TEXT, True).pack(side="left")
        self._label(logo, "  chitarra → tablatura", 13, MUTED).pack(side="left", pady=(6, 0))
        self._label(head, VERSION_TXT, 10, MUTED).pack(side="right")

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=22, pady=(0, 18))

        side = tk.Frame(body, bg=PANEL, width=310, padx=18, pady=6)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)

        self._section(side, "Clip")
        self.btn_pick = FlatButton(side, "＋  Scegli file audio…", self.pick)
        self.btn_pick.pack(fill="x")
        self.lst = tk.Listbox(side, height=5, bg=CARD, fg=TEXT, selectbackground=ACCENT,
                              selectforeground="#fff", relief="flat", highlightthickness=0,
                              font=(SANS, 11), activestyle="none", borderwidth=0)
        self.lst.pack(fill="x", pady=(8, 0))
        self.lst.bind("<<ListboxSelect>>", self._on_select)

        self._section(side, "Accordatura")
        self.preset = tk.StringVar(value="Standard")
        cb = ttk.Combobox(side, textvariable=self.preset, values=list(PRESETS), state="readonly",
                          font=(SANS, 12))
        cb.pack(fill="x")
        cb.bind("<<ComboboxSelected>>", self._on_preset)
        self.tuning = tk.StringVar(value=PRESETS["Standard"])
        self._entry(side, self.tuning, 24).pack(fill="x", pady=(6, 0), ipady=4)
        self._label(side, "dalla corda più grave alla più acuta", 9, MUTED).pack(anchor="w", pady=(3, 0))

        row = tk.Frame(side, bg=PANEL)
        row.pack(fill="x")
        c1, c2 = tk.Frame(row, bg=PANEL), tk.Frame(row, bg=PANEL)
        c1.pack(side="left", fill="x", expand=True)
        c2.pack(side="left", fill="x", expand=True, padx=(12, 0))
        self._section(c1, "Capotasto")
        self.capo = tk.StringVar(value="0")
        self._entry(c1, self.capo, 5).pack(fill="x", ipady=4)
        self._section(c2, "Tempo (BPM)")
        self.bpm = tk.StringVar(value="")
        self._entry(c2, self.bpm, 5).pack(fill="x", ipady=4)
        self._label(side, "BPM vuoto = stimato in automatico", 9, MUTED).pack(anchor="w", pady=(3, 0))

        self._section(side, "Canale")
        seg = tk.Frame(side, bg=PANEL)
        seg.pack(fill="x")
        self.channel = tk.StringVar(value="mix")
        self.seg_btns = {}
        for key, lab in (("mix", "Stereo/Mono"), ("0", "Sinistro"), ("1", "Destro")):
            b = tk.Label(seg, text=lab, bg=CARD, fg=TEXT, font=(SANS, 10), padx=8, pady=5, cursor="hand2")
            b.pack(side="left", expand=True, fill="x", padx=(0, 4))
            b.bind("<Button-1>", lambda e, k=key: self._set_channel(k))
            self.seg_btns[key] = b
        self._set_channel("mix")

        self._section(side, "Cartella di output")
        self.lbl_out = self._label(side, "", 10, TEXT, wraplength=270, justify="left", cursor="hand2")
        self.lbl_out.pack(anchor="w")
        self.lbl_out.bind("<Button-1>", lambda e: self.pick_out())
        self._label(side, "clic per cambiare", 9, MUTED).pack(anchor="w")

        spacer = tk.Frame(side, bg=PANEL)
        spacer.pack(fill="both", expand=True)
        self.prog = ttk.Progressbar(side, mode="indeterminate", style="Accent.Horizontal.TProgressbar")
        self.prog.pack(fill="x", pady=(0, 8))
        self.lbl_status = self._label(side, "", 10, MUTED, wraplength=270, justify="left")
        self.lbl_status.pack(anchor="w", pady=(0, 10))
        self.btn_run = FlatButton(side, "Trascrivi", self.run, primary=True)
        self.btn_run.pack(fill="x", pady=(0, 12))
        self.btn_run.set_enabled(False)

        main = tk.Frame(body, bg=BG)
        main.pack(side="left", fill="both", expand=True, padx=(18, 0))
        bar = tk.Frame(main, bg=BG)
        bar.pack(fill="x", pady=(0, 10))
        self.lbl_title = self._label(bar, "Nessuna trascrizione", 15, TEXT, True)
        self.lbl_title.pack(side="left")
        self.btn_log = FlatButton(bar, "Log", self.toggle_log, small=True)
        self.btn_log.pack(side="right")
        self.btn_folder = FlatButton(bar, "Mostra file", lambda: open_path(self.outdir), small=True)
        self.btn_folder.pack(side="right", padx=6)
        self.btn_score = FlatButton(bar, "Apri in MuseScore / Guitar Pro", self.open_score, small=True)
        self.btn_score.pack(side="right")

        self.view = tk.Frame(main, bg=PAPER_T)
        self.view.pack(fill="both", expand=True)
        self.cv = tk.Canvas(self.view, bg=PAPER_T, highlightthickness=0)
        sb = ttk.Scrollbar(self.view, orient="vertical", command=self.cv.yview)
        self.cv.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.cv.pack(side="left", fill="both", expand=True)
        self.cv.bind("<Configure>", lambda e: self._schedule_redraw())
        self.cv.bind_all("<MouseWheel>", self._wheel)
        self.cv.bind_all("<Button-4>", lambda e: self.cv.yview_scroll(-3, "units"))
        self.cv.bind_all("<Button-5>", lambda e: self.cv.yview_scroll(3, "units"))

        self.log_txt = tk.Text(main, height=10, bg=PANEL, fg=MUTED, insertbackground=TEXT,
                               relief="flat", font=(MONO, 10), wrap="word", padx=10, pady=8)
        self.log_visible = False
        self._redraw_job = None
        self._empty_state()

    # ------------------------------------------------------------ helpers
    def _empty_state(self):
        self.cv.delete("all")
        w = max(400, self.cv.winfo_width())
        self.cv.create_text(w / 2, 180, text="♪", font=(SANS, 48), fill="#c9c4b8")
        self.cv.create_text(w / 2, 250, text="Scegli una clip DI e premi Trascrivi",
                            font=(SANS, 15), fill="#6b7280")
        self.cv.create_text(w / 2, 278, text="La tablatura apparirà qui", font=(SANS, 11), fill="#9aa0a8")

    def _wheel(self, e):
        d = -e.delta if sys.platform == "darwin" else -e.delta // 120 * 3
        self.cv.yview_scroll(int(d), "units")

    def _set_channel(self, k):
        self.channel.set(k)
        for key, b in self.seg_btns.items():
            b.config(bg=ACCENT if key == k else CARD, fg="#fff" if key == k else TEXT)

    def _on_preset(self, _e=None):
        v = PRESETS.get(self.preset.get(), "")
        if v:
            self.tuning.set(v)

    def status(self, text, color=MUTED):
        self.after(0, lambda: self.lbl_status.config(text=text, fg=color))

    def log(self, s):
        self.after(0, lambda: (self.log_txt.insert("end", s + "\n"), self.log_txt.see("end")))

    def toggle_log(self):
        if self.log_visible:
            self.log_txt.pack_forget()
        else:
            self.log_txt.pack(fill="x", pady=(10, 0))
        self.log_visible = not self.log_visible

    def _load_settings(self):
        try:
            s = json.loads(SETTINGS.read_text())
            self.preset.set(s.get("preset", "Standard"))
            self.tuning.set(s.get("tuning", PRESETS["Standard"]))
            self.capo.set(str(s.get("capo", 0)))
            if s.get("outdir"):
                self.outdir = Path(s["outdir"])
        except Exception:
            pass
        self.lbl_out.config(text=str(self.outdir))

    def _save_settings(self):
        try:
            SETTINGS.write_text(json.dumps(dict(preset=self.preset.get(), tuning=self.tuning.get(),
                                                capo=self.capo.get(), outdir=str(self.outdir))))
        except Exception:
            pass

    # ------------------------------------------------------------ motore
    def _load_engine(self):
        try:
            from .fretboard import Guitar
            from .pipeline import transcribe
            from .export import ascii_tab, to_json, write_midi
            from .musicxml import to_musicxml, estimate_tempo, build_slots
            from .notes import basic_pitch_available
            bp = basic_pitch_available()
            if bp:  # pre-carica Basic Pitch così la prima trascrizione non attende
                import basic_pitch.inference  # noqa: F401
            self.engine = dict(Guitar=Guitar, transcribe=transcribe, ascii_tab=ascii_tab, to_json=to_json,
                               write_midi=write_midi, to_musicxml=to_musicxml,
                               estimate_tempo=estimate_tempo, build_slots=build_slots)
            self.status("Pronto" + (" · Basic Pitch attivo" if bp else " · modalità base (senza Basic Pitch)"), OK)
            self.after(0, lambda: self.btn_run.set_enabled(True))
            demo = os.environ.get("GT2TAB_DEMO")
            if demo:
                self.after(300, lambda: self._demo(demo))
        except Exception:
            self.log(traceback.format_exc())
            self.status("Errore nel caricamento del motore: vedi Log", ERR)

    def _demo(self, path):
        self.files = [path]
        self.lst.delete(0, "end")
        self.lst.insert("end", "  " + Path(path).name)
        self.run()

    # ------------------------------------------------------------ azioni
    def pick(self):
        f = filedialog.askopenfilenames(title="Clip DI",
                                        filetypes=[("Audio", "*.wav *.aif *.aiff *.flac"), ("Tutti", "*.*")])
        if f:
            self.files = list(f)
            self.lst.delete(0, "end")
            for x in self.files:
                self.lst.insert("end", "  " + Path(x).name)

    def pick_out(self):
        d = filedialog.askdirectory(title="Cartella di output")
        if d:
            self.outdir = Path(d)
            self.lbl_out.config(text=d)
            self._save_settings()

    def open_score(self):
        r = self.results.get(self.current)
        if not r or not r.get("musicxml"):
            messagebox.showinfo("gt2tab", "Prima trascrivi una clip.")
            return
        open_path(r["musicxml"])

    def _on_select(self, _e=None):
        sel = self.lst.curselection()
        if sel and sel[0] < len(self.files):
            f = self.files[sel[0]]
            if f in self.results:
                self.current = f
                self._show(f)

    def run(self):
        if not self.engine:
            return
        if not self.files:
            messagebox.showinfo("gt2tab", "Scegli almeno una clip.")
            return
        E = self.engine
        try:
            g = E["Guitar"](self.tuning.get().split(), int(self.capo.get() or 0))
        except Exception as e:
            messagebox.showerror("Accordatura", f"Accordatura non valida:\n{e}")
            return
        try:
            bpm = float(self.bpm.get().replace(",", ".")) if self.bpm.get().strip() else None
        except ValueError:
            messagebox.showerror("Tempo", "BPM non valido")
            return
        ch = None if self.channel.get() == "mix" else int(self.channel.get())
        self._save_settings()
        self.btn_run.set_enabled(False)
        self.prog.start(10)
        threading.Thread(target=self._work, args=(list(self.files), g, ch, bpm), daemon=True).start()

    def _work(self, files, g, ch, bpm):
        E = self.engine
        errors = []
        for i, f in enumerate(files):
            stem = Path(f).stem
            self.status(f"Trascrizione {i + 1}/{len(files)}: {Path(f).name}…", TEXT)
            self.log(f"== {Path(f).name}")
            try:
                self.outdir.mkdir(parents=True, exist_ok=True)
                r = E["transcribe"](f, g, channel=ch, log=self.log)
                b = bpm or E["estimate_tempo"](r["analysis"])
                res = dict(title=stem, bpm=b, guitar=g, events=r["events"])
                # ogni export indipendente: un errore non blocca gli altri
                for name, fn in (
                    ("musicxml", lambda: (self.outdir / f"{stem}.musicxml").write_text(
                        E["to_musicxml"](r["events"], g, b, title=stem), encoding="utf-8")),
                    ("tab", lambda: (self.outdir / f"{stem}.tab.txt").write_text(
                        E["ascii_tab"](r["events"], g), encoding="utf-8")),
                    ("json", lambda: (self.outdir / f"{stem}.json").write_text(
                        E["to_json"](r["notes"], g, dict(source=str(f), backend=r["backend"])), encoding="utf-8")),
                    ("midi", lambda: E["write_midi"](self.outdir / f"{stem}.mid", r["notes"], g)),
                ):
                    try:
                        fn()
                        res[name] = self.outdir / {"musicxml": f"{stem}.musicxml", "tab": f"{stem}.tab.txt",
                                                   "json": f"{stem}.json", "midi": f"{stem}.mid"}[name]
                    except Exception:
                        self.log(f"[errore export {name}]\n" + traceback.format_exc())
                        errors.append(f"{Path(f).name}: export {name} non riuscito")
                res["slots"] = E["build_slots"](r["events"], g, b) if r["events"] else []
                self.results[f] = res
                self.current = f
                self.after(0, lambda f=f: self._show(f))
                self.log(f"Tempo {b:.0f} BPM · file in {self.outdir}")
            except Exception:
                self.log(traceback.format_exc())
                errors.append(f"{Path(f).name}: trascrizione non riuscita")
        self.after(0, lambda: (self.prog.stop(), self.btn_run.set_enabled(True)))
        if errors:
            self.status("Completato con errori (vedi Log)", ERR)
            self.after(0, lambda: messagebox.showwarning("gt2tab", "\n".join(errors) + "\n\nDettagli nel Log."))
        else:
            self.status(f"Fatto · {len(files)} clip trascritte", OK)
        if os.environ.get("GT2TAB_DEMO_DONE"):
            self.after(1500, lambda: Path(os.environ["GT2TAB_DEMO_DONE"]).write_text("ok"))

    def _show(self, f):
        r = self.results[f]
        self.lbl_title.config(text=r["title"])
        self._redraw()

    def _schedule_redraw(self):
        if self._redraw_job:
            self.after_cancel(self._redraw_job)
        self._redraw_job = self.after(120, self._redraw)

    def _redraw(self):
        self._redraw_job = None
        r = self.results.get(self.current)
        if not r:
            self._empty_state()
            return
        h = render(self.cv, r, self.cv.winfo_width())
        self.cv.configure(scrollregion=(0, 0, self.cv.winfo_width(), h))


PAPER_T = "#f7f5f0"


def main():
    App().mainloop()
