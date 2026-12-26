# TraceLens 2.0.1 | Understand a slow Windows PC

**Windows x64 preview** · [Browser tour](docs/index.html) · [Test results](docs/validation.md) · [Build the installer](packaging/BUILD.md)

## Alert review update 2.0.1

The **Review queue** includes unreviewed High, Medium and repeated Low groups. Similar ML events can join a group within 10 seconds. The **Single lows** view retains isolated unreviewed Low groups. **Unreviewed** shows all pending ML groups. This prioritizes the queue without changing model scores or daily totals. A quiet group can still be important.

**Alerts → What counts?** explains the event stream using the language chosen in Assistant. TraceLens subscribes to future Microsoft Defender Antivirus events 1116–1119 while monitoring is active. Zero shown while listening means no matching entries were displayed. The view reports unavailable log access separately and keeps up to 200 recent entries. Use Windows Security → Protection history for previous actions.

The 2.0.1 update changes one desktop module. Windows installations retain their original 2.0 folder and shortcut names. See UPDATE.txt for instructions.

1. Open **Overview** and use the PC normally. Watch CPU, RAM, disk and network update roughly once per second. Press **F12** for session timing diagnostics.
2. Open **Assistant**. Choose English, Gujarati or Hindi and select a question. Answers use local rules and recent readings. The rest of the interface uses English. App data refreshes about every three seconds. Sorting uses the visible processes grouped by name. TCP counts established connections. Process I/O may include cached reads and writes.
3. Switch **App activity** to **Startup entries** for a read-only list of visible Run entries and Startup folders, or **Daily reports** to export one day of totals. Local reports cover the last 30 monitored dates per profile. The optional desktop notification switch and dark mode apply to this session.
4. Open **Alerts → Watch signals** to review 40 or more modified or removed files in the watched folder, or 12 or more process starts in one sampling interval. New startup entry names are checked about once a minute. Signals are limited to one per type per minute. Ordinary installs or backups can trigger them.
5. To remove the installed app, close it and uninstall TraceLens 2.0 from Windows Settings. Your watched files and the activity database in %LOCALAPPDATA%/TraceLens are preserved.

The app only reviews installers opened through its own Protection page. It cannot intercept every Windows launch or remove malware. Keep Defender or your other antivirus enabled. The demo uses fictional activity. Only share exports you have checked for personal information.

![Assistant with fictional app usage](docs/assistant.png)

## Source edition

TraceLens is a Python desktop project that monitors system activity, groups unusual intervals for human review and checks model files against known fingerprints. [Read the validation results and limitations](docs/validation.md).

**Try the alert quality lab.** Download this project and open [the offline demo](docs/alert-quality.html) locally in a browser. Compare two review thresholds, inspect false alarms and missed cases, or print the results. No Python setup is needed for this page.

In the desktop app, **Alerts → Alert quality lab** opens the simulation. **History → Evaluate history** saves a separate report for labeling your own scored activity. These reports are separate from live learning. [Read the experiment and results](docs/evaluation.md).

**Adaptive edition.** TraceLens compares each valid second of activity with a local baseline. The model can start scoring after 40 varied samples. It gathers more typical readings in the background and refits at 100, 200 and 300 training samples. Compatible one-second profiles resume automatically.

Extract this ZIP to a new writable folder. All project source, model examples, tests and guides are included. No earlier project folder is needed.

| Double-click | What opens |
|---|---|
| **START.cmd** | Live system monitor, Windows events, Protection, ML alerts and model checks |
| **TraceLens_Lab.cmd** | A safe block decision, an interactive anomaly investigation and the model release lab |

The launchers use a compatible existing project environment or the default 64-bit Python 3.10 or newer available through py or python. If a previous .venv is unusable, setup tries .venv-tracelens separately. The first launch asks for permission before installing dependencies from PyPI into a local virtual environment. Declining leaves the app closed. The optional launchers are plain text. An interactive first run asks before installing packages. The launchers require no administrator access and leave security settings unchanged. Dependencies still carry normal third-party software risks. No manual terminal setup is required. For a quick preview without installing anything, open [the decision screenshot](docs/installer-demo.png) or [the model report](docs/release-review.html).

## Understand an alert

In this simulated example, four flagged seconds become three groups. Two disk spikes appear together. **Count** shows how many seconds were flagged. **Peak** shows the most negative margin in the group. A margin such as −0.0001 is just below the review threshold.

![Three example review groups showing priority, count, peak margin and measured activity](docs/grouped-reviews.png)

1. Open **Alerts**. The badge counts the Review queue plus displayed Defender events and watch signals. Low, Medium and High indicate review priority. Even a high priority group can come from ordinary work.
2. Double-click a group. Check the measurements and nearby events. Select **Expected**, **Unexpected** or **Uncertain** and click **Save review**.
3. For activity you independently verified as ordinary, you may also tick **Use this peak sample for learning** before saving **Expected**. The next valid interval applies that approval. No other flagged interval in the group is added.
4. Choose **Saved reviews** from the dropdown to revisit your decisions. To revoke an approval, uncheck the box and save again. To remove a saved review, select **Unreviewed** and save.
5. To pause automatic additions for this run, uncheck **Grow baseline with typical activity** on Overview. Initial learning and manual approvals still work.

The [design notes](docs/design.md) explain grouping, limits and local storage. ML alerts cannot confirm malware. Review Microsoft Defender events separately.

## Run with VS Code or Python

Open the directory containing run.py in VS Code. From PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

After setup, use the final command to run again. For the lab, add `--interview`.
The CMD files are optional. `START.cmd check` checks setup without installing packages or opening the app. `START.cmd setup` explicitly authorizes a dependency install for automation.

## Installer protection

Use **Protection → Check installer** to verify a local EXE or MSI before opening it through TraceLens. The program requests a Windows antimalware scan, verifies protection status and checks the publisher signature. If evidence is incomplete, launch stays disabled. Microsoft Defender or your active endpoint product handles protection outside this app. Read the [scope and decision guide](docs/protection.md).

![Harmless file denied in interview mode](docs/installer-demo.png)

## Interview demo

1. Start **TraceLens_Lab.cmd**. The app reads an ordinary text marker and blocks it using an exact SHA-256 rule. The demo does not run malware.
2. Click **Investigate ML alert**. Explore a simulated backup scored by a trained Isolation Forest. Label the expected activity and export the redacted summary.
3. Click **Open ML release lab**. The lab trains two digit classifiers locally, then evaluates them on the same 450 held-out images.

### Try the model comparison

1. Click **Stage candidate**. TraceLens replaces a temporary copy of a model in its own lab and displays **HOLD**.
2. Click the orange **10** at row **8**, column **1**. Click **Next** to see the images where the candidate mistook an eight for a one.
3. Open **View evidence** for the two fingerprints and the quality rule. Click **Export report** and choose a new HTML or JSON filename.
4. Click **Restore demo** for the next person. Closing the lab removes its temporary files. Your exports stay where you saved them.

## Performance and startup

**TraceLens 2.0** runs live data collection and ML in a separate process, batches rapid updates, and keeps the selected alert when new groups arrive. Select a row and click **Open review** or double-click the row. Press **F12** to check dashboard timings after a delay. See [the troubleshooting guide](docs/performance.md#slow-clicks-in-the-desktop-dashboard).

The live window opens before scikit-learn loads. The first launch in a new folder can take longer while Python packages install. Opening the live dashboard again reuses that folder’s environment. The first ML score needs 40 varied, valid measurements for a new profile and then a fresh interval to score. During that time, device readings run separately from the ML collector.

**Overview → Compare readings** shows combined dashboard and monitor CPU and memory below the table. Shared memory can count twice. These figures exclude separate Windows services and child scan processes. The table above covers the entire computer and the selected devices.

**Processes** loads detailed CPU and memory fields only while it is open. Allow two updates for a process CPU percentage. App starts, exits and watched folder changes are tracked on other pages too. The history database uses write-ahead logging when supported. If **Protection** is waiting for Windows, its elapsed timer shows that a check is still pending. Windows controls how long the security checks take.

## Compare with Windows Task Manager

For the live dashboard, run `.\.venv\Scripts\python.exe run.py` without the demo flag. Open **Overview → Compare readings**. Select the same physical disk and Wi-Fi adapter as in Task Manager's **Performance** view. The panel shows precise readings, a 30-sample mean and the observed range. Rate cells automatically switch among bytes, kilobytes and megabytes or bits, kilobits and megabits per second. A zero is measured inactivity; a dash means no valid measurement. [See the comparison guide and screenshot](docs/performance.md).

## What changed in the model release lab?

The same classifier was trained with two different amounts of data. Both versions saw the same 450 held-out images during evaluation.

| Measure | Reference | Candidate |
|---|---:|---:|
| Training images | 1,347 | 100 |
| Accuracy | 96.89% | 88.67% |
| Macro F1 | 96.88% | 88.48% |
| Errors | 14 | 51 |
| Correctly read eights | 40 of 43 | 24 of 43 |

The candidate made **39 new mistakes**, corrected **2** and changed one wrong answer to another **4** times. This accounts for all 45 disagreements. The macro F1 drop was **8.39 percentage points**, computed before rounding. The demonstration allows up to 2 points.

These numbers come from [this run](docs/release-evidence.json) and measure digit classification only. A different build of a numerical library can change exact weights and scores. The stored fixtures let you test the same bytes every time.

## Use it outside the lab

**Watch your computer** with the optional desktop monitor.

```powershell
.\.venv\Scripts\python.exe run.py
```

Use **Open folder** to find the default `TraceLab` folder under your Windows user directory. Save a small text file there and change it a few seconds later. Look for the changes in **Overview**. **Processes** shows running applications. **Alerts** separates unusual activity from Windows Defender messages. **History** shows completed one-second intervals. **Model files** checks selected artifacts.

The anomaly model needs at least 40 valid intervals, about 40 seconds, with varied, ordinary activity. The file verification and activity display work during that time. A simple read with no change in file metadata can go unseen. Windows audit events require separate, pre-existing configuration. See [coverage and privacy](docs/design.md).

**Check a real release** from the command line. These two commands demonstrate the passing and held versions.

```powershell
$python = ".\.venv\Scripts\python.exe"
& $python -m tracelens.gate examples/approved.model.json examples/approved.csv examples/approved.manifest.json
& $python -m tracelens.gate examples/candidate.model.json examples/candidate.csv examples/candidate.manifest.json
$LASTEXITCODE
```

The last command displays **1** because the candidate failed the quality rule. The CLI accepts any local model file within the size limit, a CSV of paired classification results and a trusted manifest. See [how to check your own model](docs/your-model.md). The tool never needs to load an external model into a prediction engine.

## Verify the project

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m tracelens.release
.\.venv\Scripts\python.exe -m examples.make_demo rebuilt
```

The first command discovers the full test suite. Two native checks require Windows with working counters and antimalware services. The interface tests use offscreen controls and temporary folders. The second reruns training and prints a JSON report. The third regenerates all sample inputs and reports in a **new** directory. Choose a fresh directory for each run. The included GitHub Actions workflow runs tests on Windows and Linux when enabled in a repository.

On Linux, use `python3 -m venv .venv` and replace `.\.venv\Scripts\python.exe` with `.venv/bin/python`. The desktop requires a graphical session. CLI checks work headlessly. Windows log subscriptions are available only on Windows.

## Project guide

| File | What to look for |
|---|---|
| [Interview walkthrough](docs/interview.md) | A 90-second demo, questions, résumé wording and Windows checks |
| [Architecture and evaluation](docs/design.md) | Data flow, limitations, threat model, storage and sources |
| [Checking another model](docs/your-model.md) | File registration, paired CSV, trust and exit codes |
| [Training and scoring](tracelens/release.py) | Training split, metric calculation and prediction verification |
| [File verification](tracelens/guard.py) and [release decisions](tracelens/gate.py) | SHA-256 and quality checks suitable for a pipeline |
| [Activity collector](tracelens/monitor.py) and [watch list](tracelens/watch.py) | Local sampling, Isolation Forest, file scans and SQLite |
| [Desktop](tracelens/dashboard.py) and [lab](tracelens/lab.py) | Event views, interactive matrix and case inspection |

TraceLens is a defensive review prototype. It cannot certify a file as safe, infer who changed it, enforce machine-wide blocking, quarantine malware or enforce a deployment policy on its own. Keep endpoint protection enabled and use Windows Security to review actual detections.

The digit data comes from E. Alpaydin and C. Kaynak, [UCI Optical Recognition of Handwritten Digits](https://archive.ics.uci.edu/dataset/80/optical+recognition+of+handwritten+digits), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The demo uses the scikit-learn subset and adds a new split, trained weights, paired predictions, reports and an enlarged pixel rendering.
