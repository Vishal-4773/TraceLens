# Check your own model

There are two independent questions. Is this the exact file you expected? Does this version still meet the quality requirement? Use the watcher for the first question and the release command for both.

## Check one file

In the project folder, open PowerShell after completing the installation in the README.

```powershell
$python = ".\.venv\Scripts\python.exe"
$expected = (Get-Content .\examples\reference.sha256 -Raw).Trim()
& $python -m tracelens.guard .\examples\approved.model.json --expected $expected
& $python -m tracelens.guard .\examples\candidate.model.json --expected $expected
```

The approved file matches. The candidate differs. The file check exits with 0 for a match, 1 for changed bytes and 2 if it cannot complete verification. A legitimate update can change a file. Investigate the release record before updating the trusted fingerprint.

## Show a live change in the dashboard

Use a separate PowerShell window in the same project folder to prepare a temporary copy for this exercise. The randomly named folder avoids overwriting existing work.

```powershell
$demo = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ("TraceLens-" + [guid]::NewGuid()))
$file = Join-Path $demo.FullName "digit-classifier.model.json"
Copy-Item .\examples\approved.model.json $file
$file
(Get-Content .\examples\reference.sha256 -Raw).Trim()
```

1. Launch `.\.venv\Scripts\python.exe run.py` from another terminal in the project folder. In **Model files**, choose **Watch a model**. Paste the file path printed above into the file chooser.
2. Paste the 64-character fingerprint shown by PowerShell. Confirm **Match**.
3. In the original PowerShell window, run the line below. It replaces only the temporary demonstration copy.

```powershell
Copy-Item .\examples\candidate.model.json $file -Force
```

4. Click **Check now** or wait for the next 30-second check while monitoring is active. **Changed** appears in **Model files** and a transition is recorded in **Overview**.
5. **Export evidence** saves a new JSON report with both digests, times and status changes. **Stop watching** removes only the local registration and history after confirmation. You can discard the temporary copy manually after the exercise.

For your own artifact, obtain the expected SHA-256 from a trusted, independently verified release record. Computing a hash of an unknown file and approving that same hash gives no evidence of its origin. Use a regular local file under 512 MiB outside synced folders. The watcher reads bytes only. It does not unpickle models or invoke the model's runtime.

## Evaluate a planned release

Suppose a team intentionally trained a new document classifier. The new weights should differ from the previous release. A trusted evaluation job should record the intended **new** artifact digest and the digest of its evaluation results. TraceLens verifies both before using those results. The score compares the new predictions with the previous version on the same examples.

1. In your trusted training environment, choose a labelled holdout set with examples for every class. Keep its rows out of both training sets and out of model selection.
2. Run both classifiers on the exact same examples. Join the two sets of predictions to ground truth by stable ID. Reject duplicates, missing IDs and unexpected labels before exporting. Replace private IDs with random study IDs.
3. Write a UTF-8 CSV. The sample below illustrates the format. It is too small to estimate real performance.

```csv
id,truth,reference,candidate
01,invoice,invoice,invoice
02,receipt,receipt,invoice
03,receipt,invoice,receipt
04,invoice,invoice,invoice
```

4. Use the evaluation job to create a JSON manifest with the same structure as [the candidate fixture](../examples/candidate.manifest.json). Include the literal schema `tracelens-paired-v1`, `model_sha256`, `predictions_sha256` and the full `labels` array of strings. For this example the labels are `["invoice","receipt"]`. Use the exact file bytes. Re-saving a CSV can change its line endings.
5. Obtain the manifest through a protected channel, such as a signed release record verified by your organization. Supply a trusted policy threshold separately. Keep the record and verification code outside the control of the party supplying an untrusted file.
6. Run the check. Replace these sample paths with your own.

```powershell
.\.venv\Scripts\python.exe -m tracelens.gate .\classifier.onnx .\paired.csv .\verified.manifest.json --max-drop 0.02
$LASTEXITCODE
```

| Exit | Decision | What to do |
|---|---|---|
| 0 | PASS | Both fingerprints match and the macro F1 drop is within tolerance. Review important class recalls before approving. |
| 1 | HOLD | The inputs match the record but the macro F1 drop exceeds the tolerance. Investigate new mistakes. |
| 2 | UNVERIFIED | A check failed or an input was missing, changed or invalid. Obtain verified inputs before drawing a conclusion. |

A CI job that must stop an unapproved release should require exit code 0 and fail on any nonzero exit. The supplied workflow tests public fixtures. It does not deploy anything.

**Input limits.** Use 2 to 100 distinct classes, a minimum of one example per class, up to 100,000 observations, a CSV up to 16 MiB and a manifest up to 16 KiB. Use short string IDs and labels with no leading or trailing spaces. The result lists recall scores in the order of `labels`. A small class can have a very uncertain recall estimate.

**Trust boundary.** The program cannot verify that an evaluator ran a particular model, that labels are correct or that all examples were included. It trusts the source of the manifest and the evaluation job. The example manifests are unsigned teaching fixtures. The tool does not authenticate an author, verify signatures, execute an external model, measure every security property or guarantee that a file stays unchanged after checking.
