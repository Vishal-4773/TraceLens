"""Loopback web monitor checks using local fixtures only."""

import threading
from http.client import HTTPConnection
from types import SimpleNamespace
from unittest import TestCase

from live_dashboard import Handler, ThreadingHTTPServer, rate


class DashboardTests(TestCase):
    def test_aggregate_rates_require_valid_monotone_counters(self):
        a = SimpleNamespace(sent=0, received=1_000_000)
        b = SimpleNamespace(sent=1_000_000, received=2_000_000)
        keys = ("sent", "received")
        self.assertEqual(rate(a, b, keys, 2, 8e-6), 8.0)
        for start, end, duration in [(b, a, 1), (a, None, 2), (a, b, 0)]:
            self.assertIsNone(rate(start, end, keys, duration, 8e-6))

    def test_local_session_rejects_unrelated_requests(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as srv:
            srv.host = f"127.0.0.1:{srv.server_port}"
            srv.origin = "http://" + srv.host
            srv.base = "/session/example/"
            srv.pages = {srv.base: b"page"}
            srv.ready = threading.Event()
            srv.sample = b'{"x":[15,42,1,2]}'
            srv.ready.set()
            worker = threading.Thread(target=srv.serve_forever, daemon=True)
            worker.start()
            try:
                checks = [
                    (srv.base, {}, 200),
                    (srv.base + "metrics", {}, 200),
                    ("/metrics", {}, 404),
                    (srv.base + "../README.md", {}, 404),
                    (srv.base + "metrics", {"Origin": "https://example.com"}, 403),
                    (srv.base + "metrics", {"Host": "example.com"}, 403),
                    (srv.base + "metrics", {"Sec-Fetch-Site": "cross-site"}, 403),
                ]
                for path, headers, status in checks:
                    conn = HTTPConnection("127.0.0.1", srv.server_port, timeout=5)
                    try:
                        conn.request("GET", path, headers=headers)
                        reply = conn.getresponse()
                        self.assertEqual(reply.status, status)
                        self.assertIsNone(reply.getheader("Access-Control-Allow-Origin"))
                        body = reply.read()
                        if status == 200:
                            self.assertEqual(reply.getheader("Cache-Control"), "no-store")
                            self.assertIn(body, (srv.sample, b"page"))
                    finally:
                        conn.close()
            finally:
                srv.shutdown()
                worker.join(timeout=3)
