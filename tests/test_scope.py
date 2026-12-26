import tempfile
import threading
import unittest
from unittest.mock import patch
from looksgood import engine
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from looksgood.engine import check, _origin


class HeaderTests(unittest.TestCase):
    def test_origin(self):
        self.assertEqual(_origin("https://example.org:443"), _origin("https://example.org"))
        self.assertNotEqual(_origin("http://example.org"), _origin("https://example.org"))
        self.assertIsNone(_origin("file:///test"))

    def test_two_ports(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                seen.append((self.server.server_port, self.path, self.headers.get("X-Private")))
                if self.path == "/go":
                    self.send_response(302)
                    self.send_header("Location", external + "/redirect")
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                if self.path == "/":
                    self.wfile.write(f"""<img src="/go"><img src="{external}/pic">
                        <a href="#%">bad</a><a href="/go">go</a><a href="{external}/link">link</a>
                        <script>if(screen.width<500)document.write('<a href="/phone">phone</a>')</script>""".encode())

            do_HEAD = do_GET

        def serve():
            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            return server.server_port

        local, other = serve(), serve()
        external = f"http://127.0.0.1:{other}"
        # Chrome may block cross-port loopback images before they reach the server.
        outgoing = []
        original = engine._route

        def record(route, origin, headers):
            outgoing.append((route.request.url, route.request.headers.get("x-private")))
            return original(route, origin, headers)

        with tempfile.TemporaryDirectory() as tmp, patch.object(engine, "_route", record):
            result = check(f"http://127.0.0.1:{local}/", out_dir=tmp,
                           viewports=["phone", "desktop"], headers={"X-Private": "dummy"})
        self.assertIn((local, "/", "dummy"), seen)
        self.assertIn((local, "/phone", "dummy"), seen)
        self.assertIn((external + "/pic", None), outgoing)
        self.assertTrue({"/redirect", "/link"} <= {path for port, path, _ in seen if port == other}, (seen, [i.message for i in result.issues]))
        self.assertFalse(any(value for port, _, value in seen if port == other))
        self.assertIn("broken-anchor", {i.rule for i in result.issues})

    def test_exports(self):
        from pathlib import Path
        from looksgood.report import write, export
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(__file__).parent / "pages" / "hidden.html"
            report = check(str(page), out_dir=tmp, viewports=["phone"])
            write(report)
            export(report, True, True)
            export(report, False, True)
            self.assertTrue((Path(tmp) / "report.pdf").read_bytes().startswith(b"%PDF"))
            self.assertEqual(len(list(Path(tmp).rglob("*-diff.png"))), 1)
