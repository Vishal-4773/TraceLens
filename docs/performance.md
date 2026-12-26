# Compare TraceLens with Task Manager

Run the live dashboard. The isolated model demo does not collect computer activity.

1. In the extracted project folder run `.\.venv\Scripts\python.exe run.py`. If you have no virtual environment yet, use the [setup commands](../README.md) first.
2. Press **Ctrl + Shift + Esc** and select **Performance**. Use the normal update speed if your version offers it.
3. In TraceLens open **Overview → Compare readings**. Keep the two windows side by side. Choose the same physical disk number and network adapter shown in Task Manager.
4. Start with **Processor time**. Click **Reset stats**. Wait for about 30 samples under a steady workload. Compare several updates of **Now** with Task Manager. **Mean**, **Low** and **High** describe recent TraceLens samples only.
5. If Task Manager shows 70% and TraceLens shows 68–69%, inspect the exact **Memory (%)** reading, and check available memory and usable total RAM at similar times. A constant one- or two-point difference across many updates deserves investigation. Avoid adding a fixed correction.

![Comparison window using labelled sample data](compare-readings.png)

This screenshot demonstrates the controls using example values. It contains no readings from your computer.

Low activity is normal. Rate cells include their own units, so 0.001 Mbps is displayed as 1.0 Kbps rather than a small rounded decimal. A genuine zero stays zero; missing data appears as a dash. The displayed interval is measured, so around 1.04 seconds is normal for one-second sampling.

## Read the correct counters

| Display | Calculation | What to compare |
|---|---|---|
| CPU | Windows processor time for the whole system, with a labelled psutil fallback. Windows also offers processor utility if available. | Choose the whole-system CPU chart. Processor utility is an alternative for older displays. Compare like measures and keep the choice fixed. |
| Memory | 100 × (total usable physical bytes − available physical bytes) / total usable physical bytes. The card rounds to a whole number. The table shows two decimals. | Compare the system's physical memory percentage. Summing the visible applications or using installed capacity can give a different value. |
| Disk active | 100 minus the selected disk's idle percentage on Windows. A busy-time counter may also be available on Linux. | Compare **Active time** for the same disk. Read and write speeds are separate values in decimal MB/s. A missing active-time counter changes the card to a labelled transfer rate. |
| Network | Changes in the selected interface's received and sent byte counters × 8 / actual elapsed seconds. | Compare **Receive** and **Send** separately for the same adapter. The chart plots receive traffic. 1 Mbps equals 1,000,000 bits per second. |

The desktop samples about once per second. TraceLens and Task Manager have independent clocks, refresh windows and rounding. The dashboard cannot promise identical instantaneous readings. The exact difference on your computer needs a side-by-side test.

**Auto** prefers a connected adapter with a recognizable Wi-Fi name and the lowest available numbered disk. Select a specific device if it is renamed, virtual, or one of several adapters. A pinned device stays selected if it disappears. An unavailable value is shown as a dash. When counters restart or a device first appears, a transfer rate needs two readings. Switching the actual source clears the comparison history to avoid mixing measurements. Choices last for the current app session.

**History** shows system-wide machine learning inputs for each one-second interval. Its disk and network rates are in KiB/s across the system. Device selections only affect the live comparison and overview. **Reset stats** clears the in-memory comparison table and leaves the ML baseline intact.

## If you see only memory

- Open **Overview** using the live launcher. A new device needs two readings to measure its transfer speed. The four charts work during baseline training.
- In **Compare readings** choose **Processor time** and set both device lists to **Auto** to clear a disconnected device selection. You can also select the specific drive and Wi-Fi adapter in use.
- If Windows processor utility is unavailable the CPU card uses processor time. When active time is unavailable, the disk card shows transfer speed. When individual devices are missing, TraceLens tries Windows network counters and system totals. **All disks** and **All adapters** cover the entire machine.
- A zero reading means the counter reported no measurable activity. A dash means a missing measurement. After a long pause the app uses fresh samples to rebuild rates. The live charts run separately from process scans. The displayed interval shows actual elapsed time.
- If the problem continues, the card captions and the **Compare readings** window show which sources have data. Hide any personal paths before sharing screenshots.

## If the computer feels slow

1. Compare the system totals with the separate **TraceLens app + monitor** line. That line sums the CPU share and resident memory of the dashboard and its monitor. Shared memory pages can count twice. It excludes scans in other processes.
2. Keep a small local folder selected for a baseline test. The collector reads metadata for every direct file once per interval. Avoid scanning the entire Downloads folder for a demonstration.
3. If you registered large model files, the optional watch list reads their full bytes on a schedule. To isolate the effect of the live monitor, compare your PC's Task Manager readings before and after pausing TraceLens. Resume monitoring after the comparison.
4. A new profile needs 40 varied, valid samples. Sleep or delayed sampling can extend learning time. Existing profiles can reload their baseline. File verification and Windows security checks are independent of this countdown.

## Check Windows counters

From the extracted project folder run this in PowerShell.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_performance.py -v
```

The native test checks that Windows supplies a usable system CPU value and an idle-time reading for at least one disk. It is skipped on Linux. It cannot read the Task Manager window. If the native test fails, check the CPU source and disk label in TraceLens. A machine with restricted or missing performance counters may show a fallback. Record the Windows build from `winver`, the selected devices, and concurrent readings if reporting a repeatable discrepancy. Omit private paths and process names.

## Investigate an alert

Open **Alerts** and double-click any ML alert. See [how the timeline works](protection.md). Try the isolated backup exercise through **TraceLens_Lab.cmd** without waiting for a live alert.

## Technical references

- [Microsoft's Task Manager CPU metric update](https://support.microsoft.com/en-us/servicing/os/windows-11/2025/08/august-29-2025-kb5064081-os-build-26100-5074-preview)
- [Microsoft memory footprint definitions](https://learn.microsoft.com/en-us/windows-hardware/test/assessments/results-for-the-memory-footprint-assessment) and [memory snapshot timing](https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/nf-sysinfoapi-globalmemorystatusex)
- [Language-independent performance counters](https://learn.microsoft.com/en-us/windows/win32/api/pdh/nf-pdh-pdhaddenglishcounterw) and [formatted per-device counter arrays](https://learn.microsoft.com/en-us/windows/win32/api/pdh/nf-pdh-pdhgetformattedcounterarrayw)

## Slow clicks in the desktop dashboard

Press **F12** after a delayed click to see session timings. This panel does not save or send data. The longest timer delay measures how late a 200 ms UI timer ran. The tab handler measures work inside the tab switch. It excludes the time waiting for Windows to deliver input and the time spent painting the final image. Sleep, minimizing the window or a background workload can affect the timer. Compare a new session before and after pressing Pause.

The monitor runs in a separate Python process. Its own Python runtime can use extra memory. The app batches updates delivered close together and retains each alert within its usual history limits. The charts update about once per second. Pausing and resuming starts a new monitor process, so wait for Live to appear. A blocked monitor gets time to shut down before the app stops that child process. Pending samples may be lost if the monitor cannot exit normally.
