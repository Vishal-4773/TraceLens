# TraceLens 2.0 Windows package

Build from a fresh source checkout with Python 3.11 or later and NSIS 3.11 including the amd64 Unicode stubs. The build creates an offline installation for one account. No machine-wide changes, startup registration or Defender exclusions are requested.

From the parent of the extracted TraceLens folder on Linux with makensis and 7zz available, run the following commands.

~~~sh
python TraceLens/packaging/fetch.py build/cache
python TraceLens/packaging/stage.py build/cache build/product
makensis -NOCD TraceLens/packaging/setup.nsi
7zz t TraceLens_Setup_2.0.exe
~~~

The script verifies SHA-256 for CPython and nine wheels before extraction. Review hashes.json and THIRD_PARTY.txt. Staging requires a fresh destination and generates the adjacent uninstall manifest. The installer uses a fixed per-user folder. It leaves the activity database and watched folder alone. The output is unsigned.

## Windows release checklist

Run the repository workflow on a trusted Windows runner. The offline-runtime job checks Python imports, one small ML fit, live measurements, app summaries, all seven tabs and a clean close. This job does not install the NSIS executable.

Before public distribution, run the actual installer on clean Windows x64 machines with a standard account, including a username with spaces. Confirm shortcuts, dashboard, pause/resume, 125% scaling, native logs, opt-in notifications, local export and uninstall. Compare the same network adapter and physical drive in Task Manager. Verify uninstall leaves unrelated files intact. Review third-party source and license distribution requirements and sign the executable before broad public distribution. Do not work around operating system security warnings.
