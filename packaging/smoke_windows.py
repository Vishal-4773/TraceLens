"""Exercise the staged runtime in a temporary profile on an x64 Windows runner."""

import os
import tempfile
import time
from pathlib import Path


def main():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    import pywintypes
    import win32event
    import win32evtlog
    from sklearn.ensemble import IsolationForest

    from tracelens.dashboard import Dashboard
    from tracelens.ui import C, W

    assert all((pywintypes, win32evtlog, win32event))
    model = IsolationForest(n_estimators=5, n_jobs=1, random_state=7).fit([[1], [2], [3], [4]])
    assert model.predict([[2]])[0] in (-1, 1)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        os.environ["LOCALAPPDATA"] = tmp
        app = W.QApplication([])
        # Only the default TraceLab folder is auto-created by Collector.
        watched = root / "observations"
        watched.mkdir()
        win = Dashboard(watched, "check")
        win.show()
        start = time.monotonic()
        state = []

        def poll():
            win.tabs[len(state) % 7].click()
            state.append(win.pages.currentIndex())
            if (
                win.failed
                or time.monotonic() - start > 40
                or (
                    win.guide.apps and win.guide.days and win.comparison.records and len(state) > 14
                )
            ):
                tick.stop()
                win.close()

        tick = C.QTimer()
        tick.timeout.connect(poll)
        tick.start(250)
        app.exec()
        if win.failed or not (
            win.guide.apps and win.guide.days and win.comparison.records and len(set(state)) == 7
        ):
            raise RuntimeError(win.problem.text() or "No complete monitoring cycle")
        print(
            "Seven tabs, live readings, ML imports, native log modules and daily aggregates passed."
        )


if __name__ == "__main__":
    main()
