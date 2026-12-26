# Release checks

This project is a Windows monitoring and alert review prototype. The desktop observations below were made on Linux using Python 3.12, PySide6 6.8.3, scikit-learn 1.8.0, psutil 7.2.2 and NumPy 2.3.5. Timing varies with hardware and workload.

## What ran

- The automated suite discovered 94 tests. 92 passed. Two tests need a live Windows system and were skipped. They cover Windows performance counters and scanning harmless content through the Windows antimalware interface.
- A live offscreen desktop run on a new profile displayed the first system readings after about 1.9 seconds. The initial baseline was ready after 40 valid samples. The first score arrived after about 43 seconds from startup. This single run excludes dependency installation time.
- The automated tests exercise saved feedback, approval changes, retraining stages, group timing, file changes, activity exports and installer decisions. The Windows event examples use sample XML.
- The offline alert experiment reproduces 36 false alarms and 13 misses with the default cutoff. The stricter cutoff gives 5 false alarms and 30 misses on the same 200 simulated test intervals. See [the full evaluation](evaluation.md). These figures measure one synthetic experiment, not protection against real malware.

## Queue tests in 2.0.1

A simulated replay of four readings retained three groups. One repeated High group appeared in the queue and two isolated Low groups appeared in Single lows. This is a UI test. It does not measure a change in model accuracy. Simulated log transitions covered active, disconnected and paused states.

## Dashboard responsiveness in 2.0

In an offscreen test, 273 automated tab clicks ran during monitoring, including an initial fit and pause/resume. Median time for a button click plus a window capture was about 8 ms. In a separate burst test, 300 synthetic notifications caused one table reset instead of 300. These accelerated checks do not measure Windows input delivery or browser latency. A reported delay of 10–20 seconds on a user's PC was not reproduced here.

## Reliability changes

- The collector skips individual invalid history rows and reports the count. A damaged stored model check is shown as unavailable. A temporary error reading learning approvals triggers another attempt after ten seconds. A damaged database file or an invalid training baseline may still require a different profile or database recovery.
- The history, live UI and grouping logic use sample capture time. Delayed rendering no longer merges readings that were far apart. Small negative margins keep a visible nonzero value.
- The comparison panel explains when the requested CPU utility reading is unavailable. Local exports with the default names are excluded from new Git additions. Custom names and files already tracked need a separate review.

## Reproduce

From the extracted folder containing run.py, use the environment from setup.

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m tracelens.gate examples/approved.model.json examples/approved.csv examples/approved.manifest.json
~~~

The Windows installer has not been run on a physical Windows system. The Windows launchers, live Windows logs and native protection integration were not exercised on this Linux machine. The supplied GitHub Actions workflow includes a Windows job and separate launcher checks. Review job output for skips. The simulator and installer marker use harmless examples. Keep private monitoring records out of public posts.
