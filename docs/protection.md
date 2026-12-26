# Installer protection

Use **START.cmd → Protection → Check installer**. This screen accepts ordinary local EXE and MSI files up to 128 MiB on a Windows fixed drive. A separate **Check Defender** button reads current protection status. The monitor can still run when a security provider is unavailable.

![The harmless text marker was blocked by an exact fingerprint rule](installer-demo.png)

## What happens when I select a file?

- The worker rejects unsupported files, unsafe locations, links and cloud reparse points. It requests a stable read handle, computes SHA-256 and compares it to the single training deny rule.
- For a real installer it submits the complete bytes to the Windows Antimalware Scan Interface (AMSI). The provider depends on the computer. This is a buffer scan. Scanning the outer file cannot check everything the installer may later download or run.
- After an acceptable scan result, it queries Microsoft Defender status and the Windows Authenticode signature. TraceLens requires active, current Defender real-time and on-access protection and a valid signature with a named publisher. A legitimate unsigned installer will be held.
- Only a manual check can make **Review and open** available. The confirmation defaults to No. Confirm only a recognized publisher and a source you trust. The app checks everything again, compares publisher and digest, verifies the bytes while holding a read handle, then requests a normal Windows open. Windows may still cancel or block that request.
- For a threat or unexpected result, leave the file closed. Review Windows Security → Virus & threat protection → Protection history. TraceLens never changes exclusions, disables protection or automatically deletes a file. Defender may take action under the computer's existing policy.

| Result | Meaning |
|---|---|
| BLOCKED | A deny rule, provider detection or antimalware policy refused the request. |
| HELD | A requirement failed, the file changed, a check timed out or evidence was incomplete. |
| REVIEW | The checks returned acceptable results. A human still needs to review the source and publisher. |
| REQUESTED | A user confirmed and TraceLens handed the request to Windows. This says nothing about installation success. |

**Watch a folder.** Choose the watched folder in the live dashboard, then enable **Scan new installers in the watched folder**. After a short delay TraceLens checks newly observed or changed EXE and MSI files directly in that folder. It queues at most ten paths and records overflow. It never opens a file from this queue. Selection resets when changing folders. Existing files require a manual scan. Polling may miss changes and cannot prevent execution through other applications. Automatic checks stop when monitoring pauses. A running check can finish.

**Scope.** This is an application-level launch gate and a defensive portfolio prototype. It does not intercept installations launched through Explorer, scripts or other apps. It does not provide kernel enforcement, protect an already compromised host, guarantee safety or measure malware recall. Windows and its active security software supply system-wide protection. A privileged local attacker, writable software dependencies, adjacent files and subsequent downloaded payloads fall outside this check.

**Privacy.** Installation checks use Windows interfaces. Windows trust and antimalware services may contact their providers under existing computer policies. The app keeps up to 100 recent decisions in memory. An exported JSON report includes the decision, available digests, security status and signer details. It omits local paths. Inspect any report before sharing it. Only use the isolated interview mode when sharing a screen with personal files present.

**Alert investigation.** In **Alerts**, double-click a live ML group to inspect up to 100 recent events from its flagged intervals. Nearby events provide context without proving causality. Export a JSON summary to keep measurements and event counts without event names or paths. Use **Save review** to store the assessment locally. Only an **Expected** review with explicit approval adds its peak sample to the model. [Review policy and limits](design.md#learning-and-review-policy)

## Windows references

- [AMSI scanning](https://learn.microsoft.com/en-us/windows/win32/api/amsi/nf-amsi-amsiscanbuffer) and [result definitions](https://learn.microsoft.com/en-us/windows/win32/api/amsi/ne-amsi-amsi_result)
- [Defender status](https://learn.microsoft.com/en-us/powershell/module/defender/get-mpcomputerstatus)
- [Authenticode signature status](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.security/get-authenticodesignature)
