import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from own_site_probe import probe, validate_limits, validate_target


class Handler(BaseHTTPRequestHandler):
    hits = []

    def do_GET(self):
        self.hits.append(self.path)
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/should-not-follow")
        elif self.path == "/error":
            self.send_response(503)
        else:
            self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *_):
        pass


class ProbeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.origin = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        Handler.hits = []

    def test_rejects_off_origin_paths_and_non_loopback_http(self):
        for path in ("https://other.test/", "//other.test/", "/good#fragment", "/\\other"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                validate_target(self.origin, [path])
        with self.assertRaises(ValueError):
            validate_target("http://example.com", ["/"])

    def test_enforces_load_limits(self):
        for values in ((21, 1, 1, 1), (1, 21, 1, 1), (1, 1, 121, 1), (1, 1, 1, 2001)):
            with self.subTest(values=values), self.assertRaises(ValueError):
                validate_limits(*values)

    def test_obeys_request_budget_and_does_not_follow_redirect(self):
        urls = validate_target(self.origin, ["/", "/redirect"])
        result = probe(urls, rate=20, concurrency=2, duration=2, max_requests=4)
        self.assertEqual(result["completed"], 4)
        self.assertEqual(result["status_counts"], {"200": 2, "302": 2})
        self.assertNotIn("/should-not-follow", Handler.hits)

    def test_stops_scheduling_on_server_failure(self):
        result = probe(validate_target(self.origin, ["/error"]),
                       rate=20, concurrency=2, duration=5, max_requests=100)
        self.assertTrue(result["stopped_for_server_errors"])
        self.assertLess(result["submitted"], 100)
        self.assertEqual(result["status_counts"].get("503"), result["completed"])

    def test_cli_writes_summary(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "summary.json"
            run = subprocess.run([
                sys.executable, str(Path(__file__).with_name("own_site_probe.py")),
                "--origin", self.origin, "--path", "/", "--rate", "20",
                "--duration", "1", "--max-requests", "3", "--json-out", str(output),
            ], capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(run.stdout), json.loads(output.read_text()))
            self.assertEqual(json.loads(run.stdout)["status_counts"], {"200": 3})


if __name__ == "__main__":
    unittest.main()
