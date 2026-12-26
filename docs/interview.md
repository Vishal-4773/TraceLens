# TraceLens interview guide

## Show a decision in 30 seconds

Open **Alert quality lab**. Explain that the 200 windows are synthetic. Select **Calibrated**. False alarms fall from 36 to 5, but the detector now finds only 10 of the 40 cases needing review. Select **Missed cases** and inspect one example. Explain why the app keeps its live threshold. [Experiment details](evaluation.md)

## Demonstrate installer checks

Open **TraceLens_Lab.cmd**. Show the actual hash decision on a harmless text marker. Explain that the live Protection tab can refuse an installer opened through TraceLens. Windows security software handles the rest of the computer.

Click **Investigate ML alert** and point out that a simulated backup causes 205 folder changes. Show the normal median, mark the workload Expected and explain why unusual activity alone is insufficient for deleting a file. Click **Open ML release lab** for the evaluation below.

## 90-second model demo

Start with `.\.venv\Scripts\python.exe run.py --demo`. Keep the saved HTML report ready. Use the isolated lab on a shared screen so recruiters can see the experiment without seeing your personal apps and filenames.

| Time | What to do | What to say |
|---|---|---|
| 0–15 s | Point to the two training sizes. | “Two versions of a digit reader are ready. Can we tell if the intended version is present and whether the new one should ship?” |
| 15–30 s | Click **Stage candidate** and open **View evidence**. | “I replaced a temporary copy with a model trained on only 100 examples. The fingerprint changed, and the macro F1 score dropped by 8.39 points. My demo allows two.” |
| 30–55 s | Close the evidence window. Click row 8, column 1, then **Next**. | “Of 43 eights, the original model read 40 correctly. The candidate got only 24 right and called ten of them ones. Here are the actual test images.” |
| 55–70 s | Select **New errors** and then **Fixes**. | “The candidate introduced 39 new errors and fixed two. Four other predictions changed between two wrong answers. That explains all 45 changes.” |
| 70–90 s | Click **Export report** and save to a fresh filename. | “I would hold this release, check the training data and get the intended file from the release owner. The fingerprint alone cannot tell me why it changed.” |

Use the figures shown by your own run if they vary. For an extra 30 seconds, run the candidate command in the README. The **new version's own** fingerprint matches its manifest, yet the quality check still holds the release. This distinguishes a planned update from the lab's unexpected replacement.

## Interview questions to practise

**Why use logistic regression?** The input has only 64 pixel features. A fast, reproducible baseline lets me compare models and inspect specific failures without needing a GPU. I kept the algorithm and hyperparameters fixed.

**How did you prevent data leakage?** I split the data before training and selected the candidate's 100 samples from the training partition only. I divided by a known constant. Neither model was fitted on the 450 evaluation images. My test checks that the sets are disjoint.

**Why macro F1 if you already have accuracy?** It gives each class an equal contribution. I still inspect per-class recall because even an average with equal weights can hide a costly error.

**What does SHA-256 prove here?** I can compare bytes with an expected digest at the time I read them. If someone replaces both the file and the trusted record, this check can be fooled. In a production design I would verify an independently signed record and protect the evaluator.

**Why use Isolation Forest for the dashboard?** I have activity measurements and few reliable threat labels. The model ranks unusual intervals for investigation. A normal bulk copy can trigger a review. To evaluate it, I would collect time-separated sessions with independently recorded labels and measure false alerts per hour first.

**Does the project detect every file open or remove malware?** No. It polls snapshots and can consume selected Windows audit events when available. It keeps statistical reviews separate from Defender reports. It never deletes a flagged file.

**What would you build next?** Verify trusted release signatures outside the producer environment, add per-class quality limits for costly mistakes, and test on data from a later time period. Choose one change and explain how you would test it.

## Before sharing

- Run the tests in the README on your own Windows machine. The supplied local run used Python 3.12, Linux and Qt's offscreen interface. Windows records were exercised with XML fixtures. Live Windows channels require separate validation.
- Open the dashboard and save a harmless file in the watched folder. Wait a couple of seconds, edit the file and check that both events appear. Record any unavailable sources. Try the [temporary model check](your-model.md) and export a redacted record.
- Rehearse the demo. Explain one misclassified image in your own words. If you share a screen recording, use the lab and keep private paths, processes and documents off screen.
- If you put the project on GitHub, include the README, screenshot, sample report, test suite and workflow. Leave out the virtual environment, machine history and any private data. Confirm the workflow results on GitHub before claiming a Windows pass.

## Résumé wording

Adapt this after you have run the project and can explain your own contribution.

> Built a Python desktop tool for ML release review with SHA-256 file checks, paired model evaluation and an interactive confusion matrix. Compared two digit classifiers on 450 held-out images and identified 39 new errors and two fixes. Added automated tests for model checks, file changes and report export.

For an AI security interview, lead with the trust boundary and what happens when the file changes. For an AI engineering interview, lead with the evaluation design and the error analysis. Keep the claims limited to the tasks you can demonstrate.
