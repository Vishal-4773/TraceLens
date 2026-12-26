"""Windows installer gate. The isolated scan process has no launch operation."""

import ctypes as ct
import hashlib
import json
import os
import stat
import subprocess
import sys
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from pathlib import Path

MAX_SIZE = 128 * 1024 * 1024
DEMO_DIGEST = "ea7781b9716b2525a8cb57b2296e3f8783eb35e5def6d0db03e17b9894026cac"
DEMO_FILE = Path(__file__).resolve().parents[1] / "examples" / "blocked-demo.txt"
REQUIRED = (
    "AMServiceEnabled",
    "AntivirusEnabled",
    "RealTimeProtectionEnabled",
    "OnAccessProtectionEnabled",
)
# The PowerShell program is constant. The file path is data in the environment.
SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$m = Get-MpComputerStatus -ErrorAction Stop
$info = [ordered]@{
 AMServiceEnabled = $m.AMServiceEnabled
 AntivirusEnabled = $m.AntivirusEnabled
 RealTimeProtectionEnabled = $m.RealTimeProtectionEnabled
 OnAccessProtectionEnabled = $m.OnAccessProtectionEnabled
 AMRunningMode = [string]$m.AMRunningMode
 DefenderSignaturesOutOfDate = $m.DefenderSignaturesOutOfDate
 Signature = ''
 Publisher = ''
}
if ($env:TRACELENS_SELECTED_FILE) {
 $sig = Get-AuthenticodeSignature -LiteralPath $env:TRACELENS_SELECTED_FILE -ErrorAction Stop
 $info.Signature = [string]$sig.Status
 if ($sig.SignerCertificate) { $info.Publisher = [string]$sig.SignerCertificate.Subject }
}
$info | ConvertTo-Json -Compress
"""


class Refused(Exception):
    """An incomplete check must keep the installer closed."""


def system_folder():
    buf = ct.create_unicode_buffer(32768)
    n = ct.WinDLL("kernel32.dll", winmode=0x800).GetSystemDirectoryW(buf, len(buf))
    if not 0 < n < len(buf):
        raise Refused("Windows system folder unavailable.")
    return Path(buf.value)


def protection(path=None):
    sysdir = system_folder()
    ps = sysdir / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    env = os.environ.copy()
    env["TRACELENS_SELECTED_FILE"] = str(path) if path else ""
    env["PSModulePath"] = str(ps.parent / "Modules")
    env["Path"] = os.pathsep.join(map(str, [sysdir, ps.parent, sysdir / "Wbem"]))
    response = subprocess.run(
        [str(ps), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", SCRIPT],
        cwd=sysdir,
        env=env,
        capture_output=True,
        timeout=22,
        creationflags=0x08000000,
        check=True,
    )
    info = json.loads(response.stdout.decode("utf-8-sig"))
    if not isinstance(info, dict):
        raise Refused("Windows returned incomplete protection details.")
    return info


def is_active(info):
    return (
        info.get("AMRunningMode") == "Normal"
        and all(info.get(k) is True for k in REQUIRED)
        and info.get("DefenderSignaturesOutOfDate") is False
    )


def amsi_scan(raw, name, lib=None):
    """Send the full bounded byte buffer to the installed Windows AMSI provider."""
    if lib is None:
        lib = ct.WinDLL("amsi.dll", winmode=0x800)
        lib.AmsiInitialize.argtypes = [ct.c_wchar_p, ct.POINTER(ct.c_void_p)]
        lib.AmsiInitialize.restype = ct.c_int32
        lib.AmsiScanBuffer.argtypes = [
            ct.c_void_p,
            ct.c_void_p,
            ct.c_uint32,
            ct.c_wchar_p,
            ct.c_void_p,
            ct.POINTER(ct.c_uint32),
        ]
        lib.AmsiScanBuffer.restype = ct.c_int32
        lib.AmsiUninitialize.argtypes = [ct.c_void_p]
        lib.AmsiUninitialize.restype = None
    ctx = ct.c_void_p()
    result = ct.c_uint32(0xFFFFFFFF)
    if lib.AmsiInitialize("TraceLens/1.0", ct.byref(ctx)) != 0 or not ctx.value:
        raise Refused("AMSI could not initialize. No scan result.")
    try:
        hr = lib.AmsiScanBuffer(ctx, ct.c_char_p(raw), len(raw), name, None, ct.byref(result))
        if hr != 0 or result.value == 0xFFFFFFFF:
            raise Refused("Windows did not return a usable scan result.")
        return result.value
    finally:
        lib.AmsiUninitialize(ctx)


def validate_path(path):
    if os.name != "nt":
        raise Refused("Live installer checks require Windows.")
    if (
        not path.is_absolute()
        or len(path.drive) != 2
        or path.suffix.casefold() not in {".exe", ".msi"}
        or ":" in str(path)[2:]
        or any(x in (".", "..") or x.endswith((".", " ")) for x in path.parts)
        or any(not c.isprintable() for c in str(path))
    ):
        raise Refused("Choose a direct local EXE or MSI on a fixed drive.")
    lib = ct.WinDLL("kernel32.dll", winmode=0x800)
    if lib.GetDriveTypeW(ct.c_wchar_p(path.anchor)) != 3:
        raise Refused("Use a local fixed drive.")
    for part in [*reversed(path.parents), path]:
        meta = part.lstat()
        if getattr(meta, "st_file_attributes", 0) & 0x400 or stat.S_ISLNK(meta.st_mode):
            raise Refused("Links, junctions and cloud placeholders are unsupported.")
    if not stat.S_ISREG(meta.st_mode) or not 0 < meta.st_size <= MAX_SIZE:
        raise Refused("Choose a regular installer between 1 byte and 128 MiB.")


@contextmanager
def pinned(path):
    """Hold ancestors against rename and the selected file against writes during verification."""
    validate_path(path)
    import msvcrt

    win = ct.WinDLL("kernel32.dll", use_last_error=True, winmode=0x800)
    create = win.CreateFileW
    create.argtypes = [
        ct.c_wchar_p,
        ct.c_uint32,
        ct.c_uint32,
        ct.c_void_p,
        ct.c_uint32,
        ct.c_uint32,
        ct.c_void_p,
    ]
    create.restype = ct.c_void_p
    win.CloseHandle.argtypes = [ct.c_void_p]
    with ExitStack() as stack:
        for part in [*reversed(path.parents[:-1]), path]:
            is_file = part == path
            # OPEN_EXISTING, OPEN_REPARSE_POINT, BACKUP_SEMANTICS for directory handles.
            handle = create(
                str(part),
                0x80000000 if is_file else 0,
                1 if is_file else 3,
                None,
                3,
                0x00200000 | (0 if is_file else 0x02000000),
                None,
            )
            if handle in (None, ct.c_void_p(-1).value):
                raise Refused(
                    "Windows refused a stable file handle. Close other writers or check Protection history."
                )
            if is_file:
                try:
                    fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
                except Exception:
                    win.CloseHandle(handle)
                    raise
                stream = stack.enter_context(os.fdopen(fd, "rb"))
            else:
                stack.callback(win.CloseHandle, handle)
        validate_path(path)
        yield stream


def decide(digest, info, scan):
    if digest == DEMO_DIGEST:
        return "BLOCKED", "A harmless training marker matched the local deny rule."
    if type(scan) is not int or not 0 <= scan < 0xFFFFFFFF:
        return "HELD", "The scan returned no trusted decision."
    if scan >= 32768:
        return (
            "BLOCKED",
            "The Windows antimalware provider detected a threat. Check Windows Security.",
        )
    if 16384 <= scan <= 20479:
        return "BLOCKED", "Windows antimalware policy denied the file."
    if scan not in (0, 1):
        return "HELD", "The provider returned a risk value that needs review."
    if not is_active(info):
        return "HELD", "Active, up-to-date Defender real-time protection could not be confirmed."
    if info.get("Signature") != "Valid" or not str(info.get("Publisher") or "").strip():
        return "HELD", "A valid Windows signature and named publisher are required."
    return (
        "REVIEW",
        "No threat reported in this scan. Verify the publisher and source before opening.",
    )


def report(state, reason, **data):
    return dict(
        state=state,
        reason=reason,
        utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        **data,
    )


def demo():
    raw = DEMO_FILE.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != DEMO_DIGEST:
        return report("HELD", "The training file differs from the packaged sample.", demo=True)
    return report(*decide(digest, {}, None), digest=digest, size=len(raw), demo=True)


def read_installer(stream):
    """Allocate only the size of the file already held open."""
    size = os.fstat(stream.fileno()).st_size
    if not 0 < size <= MAX_SIZE:
        raise Refused("Installer outside the 128 MiB limit.")
    raw = stream.read(size)
    if len(raw) != size or stream.read(1):
        raise Refused("The file size changed during verification.")
    return raw


def inspect(path):
    if os.name != "nt":
        raise Refused("Live checks require Windows. You can still run the harmless demo.")
    if not path:
        info = protection()
        return report(
            "ACTIVE" if is_active(info) else "CHECK",
            "Defender status read from Windows.",
            info=info,
        )
    path = Path(path)
    with pinned(path) as stream:
        raw = read_installer(stream)
        digest = hashlib.sha256(raw).hexdigest()
        data = {"digest": digest, "size": len(raw)}
        if digest == DEMO_DIGEST:
            return report(*decide(digest, {}, None), **data)
        result = amsi_scan(raw, str(path))
        data["amsi"] = result
        info = protection(path) if result in (0, 1) else {}
        return report(*decide(digest, info, result), info=info, **data)


def scan_process(path=None):
    """Only a child scan can supply evidence. It receives no launch command."""
    try:
        exe = Path(sys.executable)
        if exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").is_file():
            exe = exe.with_name("python.exe")
        proc = subprocess.run(
            [str(exe), "-I", "-S", str(Path(__file__).resolve()), str(path or "")],
            capture_output=True,
            timeout=48,
            check=True,
            creationflags=0x08000000 if os.name == "nt" else 0,
        )
        result = json.loads(proc.stdout.decode("ascii"))
        if isinstance(result, dict) and "state" in result and "reason" in result:
            return result
    except subprocess.TimeoutExpired:
        return report("HELD", "Verification timed out. The file remains closed.")
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return report("HELD", "The scan did not finish reliably. The file remains closed.")


def may_review(item):
    return (
        not item.get("demo")
        and item.get("state") == "REVIEW"
        and isinstance(item.get("digest"), str)
        and len(item["digest"]) == 64
        and decide(item["digest"], item.get("info", {}), item.get("amsi"))[0] == "REVIEW"
    )


def verified_open(path, previous, fresh):
    """Called only after the user confirms and a second complete scan finishes."""
    if not (may_review(previous) and may_review(fresh)):
        raise Refused("Checks did not pass. The file remains closed.")
    if (
        previous["digest"] != fresh["digest"]
        or previous["info"]["Publisher"] != fresh["info"]["Publisher"]
    ):
        raise Refused("The installer changed after review. Select it again.")
    with pinned(path) as stream:
        digest = hashlib.sha256()
        count = 0
        while block := stream.read(1024 * 1024):
            count += len(block)
            if count > MAX_SIZE:
                raise Refused("The file is too large.")
            digest.update(block)
        if not count or digest.hexdigest() != fresh["digest"]:
            raise Refused("The bytes changed after the scan. Launch refused.")
        os.startfile(str(path), "open", cwd=str(system_folder()))


if __name__ == "__main__":
    try:
        output = inspect(sys.argv[1])
    except Refused as exc:
        output = report("HELD", str(exc))
    except Exception as exc:
        output = report(
            "HELD", f"Windows verification failed ({type(exc).__name__}). Check Windows Security."
        )
    print(json.dumps(output, ensure_ascii=True))
