"""Stream a model file through SHA-256 without interpreting its format.

Run python -m tracelens.guard MODEL --expected DIGEST for a CI-friendly check.
Exit 0 = exact match, 1 = mismatch, 2 = invalid reference or incomplete check.
"""

import argparse
import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path

_WINDOWS = os.name == "nt"
MAX_BYTES = 512 * 1024 * 1024


def digest_ref(value):
    text = value.strip().lower()
    if not re.fullmatch("[a-f0-9]{64}", text):
        raise ValueError("Enter a trusted SHA-256 digest with 64 hexadecimal characters.")
    return text


def identity(st):
    # On Windows, lstat and fstat can represent different clocks in st_ctime.
    # Compare birth times across APIs, then check each ctime against its own baseline.
    stamp = getattr(st, "st_birthtime_ns", st.st_ctime_ns) if _WINDOWS else st.st_ctime_ns
    return (st.st_dev, st.st_ino, st.st_mtime_ns, stamp, st.st_size)


def fingerprint(path, cancelled=lambda: False):
    """Check the leaf and both file identities. Avoid following final symlinks."""
    path = Path(path)
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or getattr(before, "st_file_attributes", 0) & 0x400:
        raise ValueError(
            "Only direct, regular files are supported. Links and reparse points are skipped."
        )
    if before.st_size > MAX_BYTES:
        raise ValueError("File exceeds the 512 MiB limit.")
    flags = (
        os.O_RDONLY
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
    )
    digest = hashlib.sha256()
    size = 0
    with os.fdopen(os.open(path, flags), "rb") as handle:
        opened = os.fstat(handle.fileno())
        if not stat.S_ISREG(opened.st_mode) or identity(opened) != identity(before):
            raise ValueError("File changed while opening. Check again.")
        while True:
            if cancelled():
                raise InterruptedError("Scan cancelled.")
            block = handle.read(1024 * 1024)
            if not block:
                break
            size += len(block)
            if size > MAX_BYTES:
                raise ValueError("File grew beyond the 512 MiB limit.")
            digest.update(block)
        after = os.fstat(handle.fileno())
    final = path.lstat()
    if (
        size != before.st_size
        or identity(before) != identity(after)
        or not stat.S_ISREG(final.st_mode)
        or getattr(final, "st_file_attributes", 0) & 0x400
        or opened.st_ctime_ns != after.st_ctime_ns
        or before.st_ctime_ns != final.st_ctime_ns
        or identity(final) != identity(before)
    ):
        raise ValueError("File changed while reading. Check again.")
    return digest.hexdigest(), size


def check(path, expected, cancelled=lambda: False):
    expected = digest_ref(expected)
    result = dict(expected=expected, observed=None, size=None, status="Unavailable")
    try:
        current, size = fingerprint(path, cancelled)
        result.update(
            observed=current, size=size, status="Match" if expected == current else "Changed"
        )
    except FileNotFoundError:
        result["status"] = "Missing"
    except InterruptedError:
        raise
    except (ValueError, OSError) as exc:
        result["reason"] = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model", type=Path)
    p.add_argument(
        "--expected", required=True, help="SHA-256 digest from an independent trusted source"
    )
    args = p.parse_args(argv)
    try:
        result = check(args.model, args.expected)
    except ValueError as exc:
        p.error(str(exc))
    print(json.dumps(result, indent=2))
    return {"Match": 0, "Changed": 1}.get(result["status"], 2)


if __name__ == "__main__":
    sys.exit(main())
