"""Serve the TraceLens web monitor to this computer only. No metrics are stored."""

import json
import secrets
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import psutil

DOCS = Path(__file__).resolve().parent / "docs"


def read(fn):
    try:
        return fn()
    except (psutil.Error, OSError, NotImplementedError, RuntimeError):
        return None


def rate(before, after, keys, seconds, scale):
    if before is None or after is None or seconds <= 0:
        return None
    diff = [getattr(after, key) - getattr(before, key) for key in keys]
    if min(diff) < 0:
        return None
    return round(sum(diff) * scale / seconds, 3)


def collect(server, stop):
    def counters():
        return time.monotonic(), read(psutil.disk_io_counters), read(psutil.net_io_counters)

    then, disk, net = counters()
    read(psutil.cpu_percent)
    while not stop.wait(1):
        now, new_disk, new_net = counters()
        values = [
            read(psutil.cpu_percent),
            read(lambda: psutil.virtual_memory().percent),
            rate(disk, new_disk, ("read_bytes", "write_bytes"), now - then, 1e-6),
            rate(net, new_net, ("bytes_sent", "bytes_recv"), now - then, 8e-6),
        ]
        then, disk, net = now, new_disk, new_net
        server.sample = json.dumps(
            {"t": int(time.time() * 1000), "x": values}, allow_nan=False
        ).encode()
        server.ready.set()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Avoid writing the private session URL to access logs.

    def do_GET(self):
        srv = self.server
        if (
            self.headers.get("Host") != srv.host
            or self.headers.get("Origin", srv.origin) != srv.origin
            or self.headers.get("Sec-Fetch-Site", "none") not in ("none", "same-origin")
        ):
            self.send_error(403)
            return
        if self.path == srv.base + "metrics":
            if not srv.ready.wait(2):
                self.send_error(503)
                return
            content, mime = srv.sample, "application/json"
        elif self.path in srv.pages:
            content, mime = srv.pages[self.path], "text/html; charset=utf-8"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'unsafe-inline'; "
            "style-src 'unsafe-inline'; connect-src 'self'; img-src data:; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        self.end_headers()
        self.wfile.write(content)


def main():
    stop = threading.Event()
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as srv:
        srv.host = f"127.0.0.1:{srv.server_port}"
        srv.origin = "http://" + srv.host
        srv.base = "/session/" + secrets.token_hex(16) + "/"
        srv.ready = threading.Event()
        srv.pages = {srv.base: (DOCS / "index.html").read_bytes()}
        for name in ("alert-quality.html", "release-review.html"):
            srv.pages[srv.base + name] = (DOCS / name).read_bytes()
        worker = threading.Thread(target=collect, args=(srv, stop), daemon=True)
        worker.start()
        url = srv.origin + srv.base
        print("TraceLens is running locally. Keep this window open. Press Ctrl+C to stop.")
        print("Private dashboard URL (do not share):", url, flush=True)
        try:
            threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            worker.join(timeout=2)


if __name__ == "__main__":
    main()
