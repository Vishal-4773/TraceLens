"""Entry point for an offline per-user installation."""

import ctypes
import multiprocessing
import os
from pathlib import Path

root = Path(__file__).resolve().parent
plugins = root / "runtime/Lib/site-packages/PySide6/plugins"
os.environ["QT_PLUGIN_PATH"] = str(plugins)
os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = str(plugins / "platforms")
for variable in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ[variable] = "1"

if __name__ == "__main__":
    multiprocessing.freeze_support()
    try:
        from run import main

        main()
    except (Exception, SystemExit) as err:
        if isinstance(err, SystemExit) and err.code in (None, 0):
            raise
        ctypes.windll.user32.MessageBoxW(
            None,
            "TraceLens could not start.\n\n"
            + str(err)[:600]
            + "\n\nCheck that the installation is complete.",
            "TraceLens",
            16,
        )
        raise SystemExit(1) from err
