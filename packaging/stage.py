"""Stage official x64 Windows wheels and embeddable CPython for offline installation."""

import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

base = Path(__file__).resolve().parents[1]
libs = Path(sys.argv[1]).resolve()
dest = Path(sys.argv[2]).resolve()
if dest.exists():
    raise FileExistsError("Choose a new staging path")
rt = dest / "runtime"
pin = json.loads((base / "packaging/hashes.json").read_text())
for name, sha in pin.items():
    archive = libs / name
    if hashlib.sha256(archive.read_bytes()).hexdigest() != sha:
        raise ValueError(name)
    with zipfile.ZipFile(archive) as z:
        for member in z.namelist():
            path = Path(member)
            if ".." in path.parts or path.is_absolute():
                raise ValueError(member)
            if member.startswith("PySide6/"):
                tail = member[8:]
                if tail.lower() in ("pyside6qml.abi3.dll", "plugins/imageformats/qpdf.dll"):
                    continue
                if tail.startswith("plugins/") and not tail.startswith(
                    (
                        "plugins/platforms/",
                        "plugins/styles/",
                        "plugins/imageformats/",
                        "plugins/iconengines/",
                    )
                ):
                    continue
                if tail.startswith(
                    (
                        "qml/",
                        "translations/",
                        "include/",
                        "typesystems/",
                        "scripts/",
                        "glue/",
                        "doc/",
                        "examples/",
                    )
                ):
                    continue
                if tail.lower().endswith(".exe"):
                    continue
                if (
                    tail.startswith("Qt")
                    and tail.endswith((".pyd", ".dll"))
                    and tail
                    not in (
                        "Qt6Core.dll",
                        "Qt6Gui.dll",
                        "Qt6Widgets.dll",
                        "Qt6Svg.dll",
                        "QtCore.pyd",
                        "QtGui.pyd",
                        "QtWidgets.pyd",
                        "QtSvg.pyd",
                    )
                ):
                    continue
            if path.parts[0] in ("sklearn", "scipy", "numpy", "joblib") and (
                "tests" in path.parts or "benchmarks" in path.parts
            ):
                continue
            if name.startswith("pywin32-") and path.parts[0] in (
                "pythonwin",
                "win32comext",
                "win32com",
                "adodbapi",
                "isapi",
                "pywin32_scripts",
            ):
                continue
            if (
                name.startswith("pywin32-")
                and member.startswith("win32/")
                and path.name
                not in (
                    "win32evtlog.pyd",
                    "_win32sysloader.pyd",
                    "win32event.pyd",
                    "pywintypes.py",
                    "pywin32_bootstrap.py",
                    "win32api.pyd",
                    "win32con.py",
                    "win32security.pyd",
                    "win32timezone.py",
                )
            ):
                continue
            z.extract(member, rt if name == "python.zip" else rt / "Lib" / "site-packages")
# Win32 extension paths and application directory are relative to this file.
(rt / "python314._pth").write_text(
    "python314.zip\n.\nLib/site-packages\nLib/site-packages/win32\nLib/site-packages/win32/lib\nLib/site-packages/pywin32_system32\n../app\nimport site\n",
    encoding="ascii",
)
site = rt / "Lib/site-packages"
for dll in (site / "PySide6").glob("msvcp*.dll"):
    shutil.copy2(dll, rt / dll.name)
for dll in (site / "pywin32_system32").glob("pywintypes*.dll"):
    shutil.copy2(dll, rt / dll.name)
for directory in ("tracelens", "docs", "examples"):
    shutil.copytree(
        base / directory,
        dest / "app" / directory,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
for f in ("run.py", "README.md", "requirements.txt"):
    shutil.copy2(base / f, dest / "app" / f)
shutil.copytree(base / "packaging/licenses", dest / "notices", dirs_exist_ok=True)
for f in ("THIRD_PARTY.txt", "TraceLens.ico", "desktop.py"):
    if (base / "packaging" / f).exists():
        shutil.copy2(base / "packaging" / f, dest / f)
print("Staged", dest)
# Generate an uninstall manifest for the packaged files only.
with Path(str(dest) + ".nsh").open("w", encoding="utf-8-sig") as manifest:
    for entry in sorted(dest.rglob("*"), key=lambda p: -len(p.parts)):
        name = str(entry.relative_to(dest)).replace("/", "\\").replace("$", "$$")
        action = "RMDir" if entry.is_dir() else "Delete"
        print(f'{action} "$INSTDIR\\{name}"', file=manifest)
