"""Entry point dell'eseguibile: senza argomenti apre la finestra,
con argomenti funziona da riga di comando (come python -m gt2tab)."""
import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    # app "windowed": stdout/stderr possono essere None -> print() fallirebbe
    import os
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    if len(sys.argv) > 1:
        from gt2tab.__main__ import main
    else:
        from gt2tab.gui import main
    main()
