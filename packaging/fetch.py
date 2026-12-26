"""Download the pinned upstream archives into a local build cache."""

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

cache = Path(sys.argv[1])
cache.mkdir(parents=True, exist_ok=True)
for name, sha in json.loads(Path(__file__).with_name("hashes.json").read_text()).items():
    dst = cache / name
    if dst.exists():
        if hashlib.sha256(dst.read_bytes()).hexdigest() != sha:
            raise ValueError(name)
        continue
    if name == "python.zip":
        url = "https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip"
    else:
        package, version, *_ = name.split("-")
        with urllib.request.urlopen(
            f"https://pypi.org/pypi/{package}/{version}/json", timeout=60
        ) as meta:
            url = next(
                a["url"]
                for a in json.load(meta)["urls"]
                if a["filename"] == name and a["digests"]["sha256"] == sha
            )
        if not url.startswith("https://files.pythonhosted.org/"):
            raise ValueError(url)
    print("Downloading", name, flush=True)
    with urllib.request.urlopen(url, timeout=120) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != sha:
        raise ValueError(name)
    with dst.open("xb") as out:
        out.write(data)
