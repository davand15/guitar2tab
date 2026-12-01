# gt2tab — prototipo trascrizione chitarra DI → tablatura

Prototipo Python della pipeline del plugin. Offline, pensato per tracce DI pulite.

## Installer (utente finale)
Gli installer si costruiscono da soli su GitHub Actions a ogni push su `main`
(scheda Actions → ultima esecuzione → Artifacts), e diventano una Release quando si
crea un tag `v0.1.0`, `v0.2.0`…
- **Windows**: `gt2tab-setup-…-windows.exe` (non serve essere amministratore).
- **macOS Intel, da 10.14 Mojave in su**: `gt2tab-…-macos-intel.dmg`. Ogni binario
  dell'app viene controllato in build per non richiedere più di macOS 10.14.

App non firmata: Windows → "Ulteriori informazioni" → "Esegui comunque";
Mac → clic destro sull'app → Apri (solo la prima volta).

## Setup sviluppo
```bash
python3.11 -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```
Serve `ffmpeg` nel PATH. Senza `basic-pitch` la pipeline gira comunque col backend `fallback`.

## Uso
```bash
python -m gt2tab clip.wav --tuning D2 A2 D3 G3 B3 E4 --capo 0 --out out/
#   --backend auto|basic_pitch|fallback   (auto = Basic Pitch se installato)
#   --tracker pyin|crepe                  (f0 per bending/vibrato)
#   --channel 0|1                         (se la registrazione è stereo DI/processato)
```
Output: `.musicxml` (spartito pentagramma + TAB con ritmo e tecniche: si apre in
MuseScore — gratuito, su macOS 10.14 fino alla 4.5 — o Guitar Pro), `.tab.txt` (ASCII), `.json` (tutte le note con corda/tasto/tecniche: formato
di scambio per il port C++), `.mid` (un canale MIDI per corda, pitch bend ±12 st per bending/vibrato).

## Pipeline
1. **audio.py** — decodifica ffmpeg → mono 22.05 kHz.
2. **dsp.py** — SuperFlux semplificato (n_fft 1024, hop 5.8 ms) → onset + forza dell'onset
   (serve a distinguere plettrata vs legato).
3. **pitch.py** — pYIN completo in numpy (candidati YIN multi-soglia + HMM voiced/unvoiced,
   Viterbi a banda, finestra adattiva 46 ms); stima dell'accordatura rispetto a A440;
   tracker "guidato" per singole note dentro accordi; wrapper torchcrepe opzionale.
4. **notes.py** — backend Basic Pitch, oppure fallback: multi-pitch iterativo su picchi
   spettrali tonali (stima/cancellazione con smoothness, recupero ottave, filtro di
   prominenza contro i colpi percussivi) + segmentazione pYIN dei passaggi monofonici.
5. **techniques.py** — ricuce le note monofoniche non plettrate:
   - salto netto (< 22 ms) → hammer-on / pull-off
   - glissato a gradini o veloce (> 28 st/s) senza ritorno → slide
   - glissato liscio ≤ 3 st → bending nella nota (bend, bend+release, pre-bend), quantizzato a ¼ tono
   - vibrato: autocorrelazione del residuo (3.5–9 Hz, ≥ 20 cent, ≥ 2 cicli)
6. **fretboard.py** — Viterbi su eventi (note/accordi): una nota per corda, apertura max
   5 tasti, costi per spostamento della mano (scontati col tempo disponibile), posizione,
   inversioni di corda, corde che stanno ancora suonando; vincoli duri: legato/slide sulla
   stessa corda, niente bending/vibrato su corda a vuoto. Pesi in `DEFAULT_W`.
7. **export.py** — tab ASCII, JSON, MIDI. **musicxml.py** — tempo stimato
   dall'autocorrelazione degli onset (o `--bpm`), quantizzazione a sedicesimi in 4/4,
   legature di valore sulle stanghette, bend/release/pre-bend, H/P, slide, vibrato.

## Test
```bash
python tools/synth.py synth                       # clip sintetica con ground truth
python tools/evaluate.py synth/synth_lick.wav synth/synth_lick.truth.json
```
Stato sulla clip sintetica (fallback): note F1 0.95, tecniche 5/5 riconosciute tra quelle trovate.

## Limiti noti
- Il backend fallback è un ripiego: sui passaggi accordali percussivi produce voci spurie.
  Per la polifonia reale usare Basic Pitch.
- Le soglie (picked_thr, slide_rate, bend_min_cents, pesi diteggiatura) sono tarate su
  dati sintetici: vanno ricalibrate su clip vere con una trascrizione di riferimento.
- Bending dentro gli accordi (double-stop bend) disattivati di default.
