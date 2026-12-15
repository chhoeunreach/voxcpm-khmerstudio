import struct
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import sys
from pathlib import Path as _P

sys.path.insert(0, str(_P(__file__).resolve().parent))

from aistudio.website import Cancelled, WebsiteError, capture, normalize_url


INTRO = "The first paragraph explains what visitors can find on this example website."
DETAILS = "This section describes the second topic and contains enough text to stand alone."
LAST = "The final section provides another independent explanation for interested readers."
HOME = f"""
<!doctype html><html lang="en-US"><head><title>Example title</title>
<meta name="description" content="Example summary"><meta property="og:site_name" content="Example site">
<style>
    .mobile-only {{ display: none }}
    @media (max-width: 600px) {{ .mobile-only {{ display: block }} }}
    .gap {{ height: 850px }}
    .floating {{ position: fixed; top: 0 }}
</style></head><body>
<a href="/body-link">Body link before navigation</a>
<nav><a href="/missing">Broken nav link</a><a href="/logout">Logout</a>
<a href="/delete">Delete</a><a href="/login">Login</a><a href="/cart">Cart</a>
<a href="/file.pdf">File</a><a href="/download-me" download>Save</a>
<a href="/second#intro">Second page</a></nav>
<div class="floating">Floating noise</div><div id="cookie-banner">Cookie noise</div>
<main><header><h1>Welcome</h1></header><p>{INTRO}</p>
<p class="mobile-only">Visible only in the mobile viewport.</p>
<p hidden>Hidden noise</p><details><summary>Summary</summary><p>Collapsed noise</p></details>
<div class="gap"></div><h2>Details</h2><p>{DETAILS}</p><p>{INTRO}</p>
<aside>Aside noise</aside><div class="social-sharing">Share noise</div>
<section class="related-posts"><h2>Related noise</h2></section>
<div class="comments">Comment noise</div><div class="ad-slot">Ad noise</div>
<div class="gap"></div><img loading="lazy" src="/picture.svg" width="400" height="300">
<h3>Small note</h3><p>Brief.</p><h2>Last topic</h2><p>{LAST}</p>
</main><footer>Footer noise</footer>
<form action="/submitted" method="get"></form>
<script>
    document.forms[0].submit();
    fetch('/write', {{ method: 'POST', body: 'not allowed' }}).catch(() => {{}});
    alert('Dismiss without clicking');
</script></body></html>
"""


class FixtureHandler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_POST(self):
        self.server.requests.append(("POST", self.path))
        self.send_error(405)

    def do_GET(self):
        self.server.requests.append(("GET", self.path))
        path = self.path
        if path == "/redirect":
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/home")
            self.end_headers()
            return
        mime = "text/html; charset=utf-8"
        status = 200
        if path == "/home":
            content = HOME
        elif path == "/second":
            content = (f"<header>Header noise</header><p>{DETAILS}</p>"
                       f"<p>{LAST}</p><footer>Footer noise</footer>")
        elif path == "/empty":
            content = "<nav>Menu only</nav><p hidden>Nothing visible</p>"
        elif path == "/infinite":
            content = f"""<main><h1>Feed</h1><p>{INTRO}</p><div style="height:1200px"></div></main>
            <script>
                let count = 0;
                addEventListener('scroll', () => {{
                    if (!scrollY) return;
                    const more = document.createElement('p');
                    more.style.height = '900px';
                    more.textContent = 'Loaded item ' + ++count;
                    document.querySelector('main').append(more);
                }});
            </script>"""
        elif path == "/bot":
            content = "<title>Just a moment...</title><h1>Verify you are human</h1>"
            status = 403
        elif path == "/plain":
            mime, content = "text/plain", INTRO
        elif path == "/attachment":
            mime, content = "application/octet-stream", INTRO
        elif path == "/picture.svg":
            mime = "image/svg+xml"
            content = '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300"><rect width="400" height="300" fill="red"/></svg>'
        else:
            status, content = 404, "<p>Missing</p>"
        payload = content.encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(payload)))
        if path == "/attachment":
            self.send_header("Content-Disposition", 'attachment; filename="test.bin"')
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass


class NormalizeURLTests(unittest.TestCase):
    def test_defaults_and_explicit_urls(self):
        for raw, expected in (
            ("  example.org/help?q=one#two  ", "https://example.org/help?q=one#two"),
            ("//example.org/help", "https://example.org/help"),
            ("example.org:8443", "https://example.org:8443"),
            ("8.8.8.8", "https://8.8.8.8"),
            ("localhost:8000", "http://localhost:8000"),
            ("127.0.0.1:8000", "http://127.0.0.1:8000"),
            ("192.168.1.2", "http://192.168.1.2"),
            ("[::1]:8000", "http://[::1]:8000"),
            ("https://localhost", "https://localhost"),
            ("http://example.org", "http://example.org"),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(normalize_url(raw), expected)

    def test_rejects_invalid_urls(self):
        for raw in ("", "https://", "https:///path", "ftp://example.org", "javascript:alert(1)",
                    "mailto:user@example.org", "https://user:pass@example.org", "https://@example.org",
                    "https://a b.org", "https://host:99999", "https://host:", "https://host\\other",
                    "https://[::1]suffix", "https://%65xample.org", "https://bad..host"):
            with self.subTest(raw=raw), self.assertRaises(WebsiteError):
                normalize_url(raw)


class CaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
        cls.server.requests = []
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

        def stop():
            cls.server.shutdown()
            cls.server.server_close()
            cls.thread.join()

        cls.addClassCleanup(stop)
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    def setUp(self):
        self.server.requests.clear()
        output = tempfile.TemporaryDirectory()
        self.addCleanup(output.cleanup)
        self.output = Path(output.name)

    def capture(self, path, width=1280, height=720, **kwargs):
        return capture(self.base + path, self.output, width=width, height=height, **kwargs)

    def assert_png(self, image, size):
        path = Path(image)
        self.assertTrue(path.is_absolute())
        with path.open("rb") as stream:
            header = stream.read(24)
        self.assertEqual(header[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack(">II", header[16:24]), size)

    def test_sections_and_read_only_capture(self):
        updates = []
        result = self.capture("/home", progress=lambda fraction, message: updates.append((fraction, message)))
        self.assertEqual((result["title"], result["site"], result["description"], result["lang"]),
                         ("Example title", "Example site", "Example summary", "en"))
        self.assertEqual(result["warnings"], [])
        self.assertEqual([item["title"] for item in result["sections"]], ["Welcome", "Details", "Last topic"])
        self.assertEqual(result["sections"][0]["text"], INTRO + "\nSummary")
        self.assertEqual(result["sections"][1]["text"], DETAILS + "\nSmall note\nBrief.")
        self.assertEqual(result["sections"][2]["text"], LAST)
        self.assertEqual([item[0] for item in updates], [0, 1])
        images = []
        for section in result["sections"]:
            self.assert_png(section["image"], (1280, 720))
            images.append(Path(section["image"]).read_bytes())
        self.assertEqual(len(set(images)), 3)
        self.assertIn(("GET", "/picture.svg"), self.server.requests)
        self.assertNotIn(("GET", "/submitted"), self.server.requests)
        self.assertNotIn(("POST", "/write"), self.server.requests)

    def test_video_shapes_and_mobile_layout(self):
        for size in ((1080, 1920), (720, 720), (1080, 1350), (640, 360)):
            with self.subTest(size=size):
                result = self.capture("/home", *size, max_sections=1)
                section = result["sections"][0]
                self.assert_png(section["image"], size)
                self.assertEqual("Visible only in the mobile viewport." in section["text"], size == (1080, 1920))

    def test_navigation_first_after_origin_redirect(self):
        source = f"http://localhost:{self.server.server_port}/redirect"
        result = capture(source, self.output, width=640, height=360, max_pages=2, max_sections=4)
        self.assertEqual(result["final_url"], self.base + "/home")
        self.assertEqual(result["pages"], 2)
        self.assertEqual([item["text"] for item in result["sections"][-2:]], [DETAILS, LAST])
        self.assertEqual(len(result["sections"]), 4)
        self.assertEqual(len(result["warnings"]), 1)
        self.assertIn("HTTP 404", result["warnings"][0])
        requested = [path for _, path in self.server.requests]
        self.assertLess(requested.index("/missing"), requested.index("/second"))
        self.assertFalse(set(requested) & {"/logout", "/delete", "/login", "/cart", "/file.pdf", "/download-me", "/body-link"})

    def test_first_page_errors(self):
        for path, message in (("/missing", "HTTP 404"), ("/plain", "Not an HTML page"),
                              ("/attachment", "Not an HTML page"), ("/empty", "No readable text"),
                              ("/bot", "Bot verification page")):
            with self.subTest(path=path), self.assertRaisesRegex(WebsiteError, message):
                self.capture(path)

    def test_infinite_scroll_stops(self):
        result = self.capture("/infinite", max_sections=1)
        body = result["sections"][0]["text"]
        self.assertGreater(body.count("Loaded item"), 0)
        self.assertLessEqual(body.count("Loaded item"), 12)

    def test_cooperative_cancellation(self):
        checks = iter([False] * 7 + [True])
        with self.assertRaises(Cancelled):
            self.capture("/home", cancelled=lambda: next(checks))
        self.assertEqual(list(self.output.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
