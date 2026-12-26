# How to evaluate alert quality

Open **Alerts → Alert quality lab** in the desktop app or open **alert-quality.html** locally in a browser. The page runs offline. Select **Calibrated** and then **Missed cases**. Explore individual examples and return to **Live default**. Neither selection affects the live model. Print the summary or save the scored rows and metrics as JSON.

## What was tested

The demo uses the initial Isolation Forest configuration of the live monitor and excludes later adaptation, with five one-second features. It uses CPU, memory, starts, exits and folder changes. The live monitor can also use I/O counters. All demo data is synthetic. The scenario labels describe whether a scripted interval was intended for review. They do not establish whether any software was malicious.

- Seed 57 produces 40 ordinary intervals. The detector trains on the first 30. Ten are reserved for the same initial check used by the app.
- Seed 145 produces 200 calibration intervals. Within a grid from −0.300 to +0.300, the procedure maximizes recall while allowing at most 5% of the 160 ordinary calibration intervals to raise false alarms. Ties favor fewer false alarms, then a cutoff closer to zero.
- Seed 310 produces a separate 200-interval test set with the same scenario proportions. Each evaluation set includes 144 ordinary desktop intervals, ten scheduled backups, six software updates and 40 scripted review intervals. Draws can overlap by chance. The scenario name and label are excluded from model inputs.
- The signed score must be strictly below the cutoff to trigger a review. The packaged cutoff was chosen on calibration data alone. Moving the slider after seeing the test data is exploratory. A new decision would require another independent evaluation.

## Results in the packaged demo

| Measurement | Default | Calibrated |
|---|---:|---:|
| Cutoff | 0 | −0.025 |
| Review cases found out of 40 | 27 | 10 |
| Ordinary intervals flagged out of 160 | 36 | 5 |
| Misses | 13 | 30 |
| Precision | 42.9% | 66.7% |
| Recall | 67.5% | 25.0% |
| F1 | 52.4% | 36.4% |

The stricter cutoff prevented 31 false alarms at the cost of 17 additional misses. It could be a poor choice when missing an incident is expensive. The live app keeps its default. To reproduce the experiment from the project folder with dependencies installed, run "python -m tracelens.evaluation". This rebuilds the sample report. Library versions may affect margins.

## Evaluate a real session

1. Monitor a small test folder. After baseline learning, record the times of activities you can verify independently. Include ordinary and unusual activity. Only use harmless activities such as writing test files in your folder.
2. Open **History → Evaluate history** and save the report outside the project. The export uses scored rows from the last 200 intervals, across all filters. The report includes time of day, numeric features and model margins. Paths, process names and raw logs are excluded. Avoid sharing personal activity reports.
3. Label known intervals as ordinary or needing review. Leave uncertain ones blank. Scores are hidden on the labeling screen but still present in the local HTML. **Show results** ignores unlabeled intervals. A dash indicates an undefined metric.
4. Save JSON before closing the tab to keep a record. Labels stay separate from the live model. The app does not automatically import the JSON or retrain on it.

A useful next experiment is to collect separate sessions on different days, define a review policy in advance and evaluate an untouched session. Report the number of labeled intervals and sessions. Consecutive seconds can belong to one incident, so interval counts alone cannot establish incident-level detection rates.
