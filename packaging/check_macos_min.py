"""Verifica che OGNI binario dentro l'app giri sulla macOS minima richiesta
(default 10.14 Mojave). Legge LC_BUILD_VERSION / LC_VERSION_MIN_MACOSX con otool.
Uso: python check_macos_min.py dist/gt2tab.app [10.14]"""
import subprocess
import sys
from pathlib import Path


def vtuple(s):
    return tuple(int(x) for x in s.split("."))


def minos(path):
    out = subprocess.run(["otool", "-l", str(path)], capture_output=True, text=True).stdout
    vals, lines = [], out.splitlines()
    for i, l in enumerate(lines):
        l = l.strip()
        if l == "cmd LC_BUILD_VERSION":
            for k in lines[i:i + 6]:
                k = k.strip()
                if k.startswith("minos "):
                    vals.append(k.split()[1])
        elif l == "cmd LC_VERSION_MIN_MACOSX":
            for k in lines[i:i + 4]:
                k = k.strip()
                if k.startswith("version "):
                    vals.append(k.split()[1])
    return vals


def is_macho(p):
    try:
        with open(p, "rb") as f:
            m = f.read(4)
    except OSError:
        return False
    return m in (b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca")


def main():
    root = Path(sys.argv[1])
    limit = vtuple(sys.argv[2] if len(sys.argv) > 2 else "10.14")
    bad, n = [], 0
    for p in root.rglob("*"):
        if p.is_file() and not p.is_symlink() and is_macho(p):
            n += 1
            for v in minos(p):
                if vtuple(v) > limit:
                    bad.append((str(p.relative_to(root)), v))
    print(f"Binari Mach-O controllati: {n}")
    for f, v in bad:
        print(f"  TROPPO NUOVO: {f} richiede macOS {v}")
    if bad:
        sys.exit(1)
    print(f"OK: tutto compatibile con macOS {'.'.join(map(str, limit))}")


if __name__ == "__main__":
    main()
