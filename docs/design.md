# Architecture and evaluation

TraceLens includes a live dashboard, an isolated interview mode and command-line tools. See [installer protection](protection.md) for the Windows launch checks. The demo trains models locally. The dashboard observes activity and checks selected files. The release command reviews evidence from a separate evaluator.

```mermaid
flowchart TD
  A["Labelled images"] --> B["Train two models"]
  B --> C["Score the same holdout"]
  B --> D["Write temporary weights"]
  D --> E["Compare file fingerprints"]
  C --> F["Release lab"]
  E --> F
  F --> G["Inspect errors"]
  F --> H["Export a report"]
```

## Model release lab

**Question.** What could go wrong if a model trained on fewer samples replaces the intended artifact?

**Data.** Scikit-learn supplies 1,797 labelled 8 × 8 images of handwritten digits. Each of the 64 pixel values is divided by 16, the fixed maximum in the data format. This transformation estimates nothing from the test set.

**Split.** Split image indices by class with seed 42 and a 25% holdout. Use all 1,347 training rows for the reference. Select a stratified subset of 100 of those rows with seed 2026 for the candidate. Both models are multiclass logistic regression with the same LBFGS solver, C of 3 and a 1,500-iteration cap. The small candidate is an intentional training-data reduction. There is no malicious payload or attack simulation.

**Reproducibility.** Write the numeric coefficients, intercepts, classes and pixel scale as JSON bytes. The lab checks that recomputing scores from each generated set of coefficients reproduces its trained model's predictions. The report includes seeds, numeric library versions, both file fingerprints and a digest of the ordered holdout indices. New weights can differ across builds. Check the stored example bytes to reproduce an exact fingerprint.

**Interpretation.** Accuracy counts all correct predictions. Recall for a class counts the share of its true examples found correctly. F1 is the harmonic mean of precision and recall. Macro F1 averages F1 across classes, giving each digit equal weight. A change from 0.97 to 0.95 is a drop of two percentage points. The displayed prediction score is the model's own estimate. Calibration has not been evaluated.

**Decision.** The lab represents an unexpected replacement of a specific approved version. It requires the original fingerprint and allows up to a 0.02 drop in macro F1. A different version always needs review under this policy. A third, unknown file produces UNVERIFIED because the displayed metrics belong only to the two generated models. The CLI handles planned releases by checking a record for the intended new version. See [the release guide](your-model.md).

**Limits.** The two-point limit is an illustrative choice. Use a separate validation set and the cost of mistakes to choose a real threshold. This is one split by image, so generalization to unseen writers is unknown. Reported differences describe this split. Repeating development decisions on the same holdout would compromise its value. Future work includes a separate final test set, paired uncertainty estimates and minimum recall requirements for sensitive classes.

## Live activity monitor

```mermaid
flowchart TD
  A["Process and folder snapshots"] --> B["One-second features"]
  B --> C["Isolation Forest"]
  C --> D["Review queue"]
  B --> E["Local history"]
  F["Windows event subscriptions"] --> G["Activity timeline"]
  H["Selected model files"] --> I["SHA-256 check"]
  I --> G
  I --> J["Local change history"]
```

A separate Python process collects process and folder snapshots about once per second and runs the live model. A Qt worker relays updates over a private local pipe. [The comparison panel](performance.md) displays per-device readings at that cadence independently of the system-wide ML windows. A separate worker reads registered files in 1 MiB blocks. The user interface receives events through signals. The application can run without Windows logs. The lab launched directly with `--demo` does not start a collector or open the watch list.

| Source | What it can show | Important gap |
|---|---|---|
| System counters | CPU, RAM, process starts and exits, available disk and network rates | System totals cannot identify the application responsible for an unusual interval. |
| Watched folder | Metadata changes in regular files directly in that folder | No recursive scan. A read without a change can be invisible. Very brief events can fall between samples. Limit of 2,500 direct entries. |
| Windows logs | New Defender records 1116–1119 and selected successful MSI installations under 11707 | Channels depend on availability and permissions. Other installers may produce no matching record. |
| Optional `--audit` | File access rights reported by Windows Security event 4663 for that folder | Requires existing audit settings, a matching audit rule and log access. The program makes no policy changes. |
| Model files | Up to 12 explicitly registered files, checked every 30 seconds while active or on demand | Only changes present during a check can be seen. Maximum 512 MiB per artifact. Rechecking large models can add disk load. |

For a file open, the application asks Windows for access. Windows may record an audited access event if the relevant conditions are met. TraceLens can then display the reported process, filename and access type. It does not intercept kernel calls or record every click, open or read. Different sources may report events in different orders.

### Activity model

The collector aggregates CPU, RAM, start and exit counts, folder changes and available I/O rates over one second. The live collector accepts intervals lasting 0.8 to 1.3 seconds and uses the measured duration for rates. It skips long pauses and resets of the selected counters. After 40 valid intervals, a 150-tree Isolation Forest fits the first 30, requiring at least five distinct training rows. The last 10 provide an initial alert count. Those 10 check rows stay out of training. They provide a repeated diagnostic and cannot measure future accuracy. A new profile, folder or set of available features uses a separate baseline.

A negative decision margin raises **REVIEW**. The margin is a score relative to the fitted threshold. The 0.05 contamination setting helps set that threshold on the training data. It does not guarantee a future alarm rate. The UI compares feature values with training medians to give context. These comparisons do not explain the causal source of the model score.

### Learning and review policy

- The first 30 training samples form the starting baseline. During normal use the live collector saves up to 270 additional intervals scored Typical. It skips a vector if five identical rows already exist in the baseline pool. Collection can take longer than five minutes. The model refits at 100, 200 and 300 baseline rows. Restarting restores the last reached stage and the rows collected since then.
- Turn off **Grow baseline with typical activity** to pause expansion for the current run. The initial baseline cannot check its own inputs for safety, so begin with ordinary activity. Selecting later samples with the current model can reinforce its mistakes. Growth may miss rare legitimate workloads or absorb unnoticed unwanted activity. Compare results over independent sessions before claiming improvement.
- A live group contributes at most its peak example through explicit approval. Approved peaks are separate from the 300 baseline rows. Saving an approval change refits on the next valid sample or on restart. Removing approval removes that example from future fits. The previous history and typical rows already collected remain unchanged.
- Similar alerts share a group when their leading comparison has the same category, the gap is at most 10 seconds and the total span is at most 60 seconds. Opening a group closes it to new intervals. The peak is the lowest margin. Different groups can reflect one task, and unrelated events can share a category. Review nearby events before deciding.
- Priorities are display rules. High means a margin at or below −0.08. Medium runs from above −0.08 through −0.02. Low runs from above −0.02 to just below zero. Zero and positive margins are Typical. These thresholds have no calibrated relationship to malware risk. They have no effect on Defender, installer checks or the live model threshold.

An ordinary backup can trigger an alert. Unknown malicious behavior may receive a typical score. With no independently labelled attack data, the prototype cannot estimate malware recall, precision or false negatives. The digit scores apply exclusively to the release lab.

To evaluate this part honestly, collect a normal training session first. Use a fresh session with a logged timetable of everyday tasks such as browsing, saving files and copying documents. Review alerts against that timetable. Report the number of reviewed windows per observed hour and how many ordinary tasks were flagged. Repeat on different days. Do not infer detection accuracy from these counts.

## Security and privacy

| Risk | Current control | Remaining limitation |
|---|---|---|
| A different model replaces a trusted version | Verify exact bytes before attributing CLI results. Track changes in the desktop view. | A match says nothing about whether the original model was trustworthy. An attacker with access to the trusted record could change it too. |
| Evaluation results are replaced | Compare the digest of the CSV with the evaluator's trusted manifest. Reject duplicate IDs, unknown labels and missing classes. | A dishonest evaluator can supply false results. Authenticating the evaluator is external to the tool. |
| Loading an untrusted artifact runs code | The file checker streams bytes. Only the lab's own generated numeric parameters are used for inference. | Use trusted local paths. This is a point-in-time check. An external consumer must still secure the file it will use. |
| Local access to monitoring history | Keep records on the local machine. Export watch evidence without the file path. | Local databases are unencrypted. Protect the user account. Paths, names and activity may appear on the live screen. Hashes can identify artifacts. |
| Accidental deletion or deployment | The app makes review recommendations. Lab staging touches only its temporary copy. Exports require fresh names. | Enforcement and remediation belong to the release owner and endpoint security software. |

On Windows, `%LOCALAPPDATA%\TraceLens\live_v1.sqlite3` contains baseline features and up to 8,640 aggregate rows per profile. The dashboard loads the most recent 200. The separate reviews_v1.sqlite3 file stores at most 200 reviewed summaries per profile including up to 30 approved peaks. Approvals are retained when older unapproved reviews expire. Summaries contain timestamps, scores, labels, measurement comparisons and peak feature values. Event names, process names and paths are omitted. Unreviewed groups and their nearby event text live only in memory, although aggregate samples remain in history. Choosing Unreviewed removes the stored review without clearing aggregate history. `model_files.sqlite3` stores local file paths, digests, last results and up to 100 transitions per registered file. The watch list applies across activity profiles. On Linux these databases are under `~/.local/share/TraceLens`. The interval length is part of the profile key. Saved one-second baselines are separate from previous 10-second data. At one sample per second the history limit covers about 2 hours and 24 minutes. Use `--profile interview` for a separate baseline. Keep private databases, model files, local event logs and real evaluation data out of your repository.

## References

- E. Alpaydin and C. Kaynak, [Optical Recognition of Handwritten Digits](https://archive.ics.uci.edu/dataset/80/optical+recognition+of+handwritten+digits), UCI Machine Learning Repository, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Derived outputs use the [scikit-learn digit subset](https://scikit-learn.org/stable/modules/generated/sklearn.datasets.load_digits.html), a new split, scaled pixels and newly trained models.
- Scikit-learn documentation for [F1](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.f1_score.html), [Isolation Forest](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.IsolationForest.html) and [model persistence](https://scikit-learn.org/stable/model_persistence.html).
- Microsoft documentation for [Defender events](https://learn.microsoft.com/en-us/defender-endpoint/troubleshoot-microsoft-defender-antivirus) and [Security event 4663](https://learn.microsoft.com/en-us/windows/security/threat-protection/auditing/event-4663).
