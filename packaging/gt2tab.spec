# PyInstaller spec: app autonoma con Python, Basic Pitch (+ modello) e
# tutte le librerie dentro. Uso: pyinstaller packaging/gt2tab.spec --noconfirm
import sys
from PyInstaller.utils.hooks import collect_all

ROOT = SPECPATH + "/.."
datas, binaries, hidden = [], [], ["gt2tab.gui", "gt2tab.__main__", "gt2tab.pipeline", "gt2tab.musicxml", "gt2tab.export", "gt2tab.tabview", "gt2tab._build"]
for pkg in ("basic_pitch", "librosa", "resampy", "soundfile", "pretty_midi", "mir_eval",
            "onnxruntime", "sklearn", "numba", "llvmlite", "scipy"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hidden += h
    except Exception as e:  # pacchetto non presente su questa piattaforma
        print(f"[spec] salto {pkg}: {e}")

a = Analysis([ROOT + "/app.py"], pathex=[ROOT], datas=datas, binaries=binaries,
             hiddenimports=hidden, excludes=["tensorflow", "coremltools", "tflite_runtime", "torch", "matplotlib", "PyQt5", "PySide6"])
pyz = PYZ(a.pure)

# console=False: niente finestra nera; con argomenti funziona da CLI (scrive i file)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="gt2tab", console=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="gt2tab", upx=False)

if sys.platform == "darwin":
    app = BUNDLE(coll, name="gt2tab.app", bundle_identifier="com.davand.gt2tab",
                 info_plist={"NSHighResolutionCapable": True, "CFBundleShortVersionString": __import__("os").environ.get("GT2TAB_VERSION", "dev").split("-")[0], "CFBundleVersion": __import__("os").environ.get("BUILD_NO", "0"),
                             "LSMinimumSystemVersion": "10.14"})
