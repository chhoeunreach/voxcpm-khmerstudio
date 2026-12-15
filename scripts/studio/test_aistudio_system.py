import json
import struct
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from aistudio.website import Cancelled, WebsiteError, capture_pages, discover, login


LOGIN = '<form method="post" action="/authenticate"><label>Password<input type="password" name="password"></label><button>Sign in</button></form>'
MENU = """
<p><a href="/ordinary">Ordinary link</a><a href="/table">Duplicate</a></p>
<aside class="main-sidebar" style="position:fixed;left:0;top:0;background:navy;color:white">
  <ul><li><a href="#">Operations <i>icon</i></a><ul style="display:none">
    <li><a href="/table"><svg><title>noisy icon</title></svg>Customers <span class="badge">9000</span></a></li>
    <li><a href="/customers/create" aria-label="Add customer"><i>plus</i></a></li>
  </ul></li></ul>
  <button data-bs-target="#reports">Reporting</button>
  <div class="collapse" id="reports" hidden><a href="/data">Live data</a></div>
  <details><summary>Tools</summary><div><a href="/blank">Blank tool</a></div></details>
  <div class="menu-item"><span class="menu-link"><span class="menu-title">Metronic</span></span>
    <div class="menu-sub" hidden><div class="menu-item"><a class="menu-link" href="/metronic">Options</a></div></div></div>
  <ul><li class="nav-group"><a class="nav-group-toggle" href="#">Core tools</a>
    <ul><li><a href="/coreui">Settings</a></li></ul></li></ul>
  <a href="#/overview">SPA overview</a><a href="#/stats">SPA stats</a><a href="#/">SPA home</a><a href="/admin">Home</a>
  <a href="/customers/17">Record one</a><a href="/customers/28">Record two</a>
  <a href="/orders/0f534c58-f6e7-4ceb-b853-d68cddabba0d">Order one</a>
  <a href="/orders/6ba2d764-0f7d-43d2-8f83-450eae22a244">Order two</a>
  <a href="/logout">Exit</a><a href="/customers/4/delete">Delete</a>
  <a href="/inbox/mark-as-read">Read message</a><a href="/orders/3/approve">Approve</a>
  <a href="/orders/3/cancel">Cancel</a><a href="/set_locale?lang=fr">French</a>
  <a href="/file.pdf">File</a><a href="/opaque" download>Get file</a><a href="javascript:void(0)">Not a page</a>
  <a href="/redirect-one">Unsafe redirect</a><a href="/external">Other origin</a>
</aside>
<header style="position:fixed;top:0;right:0;background:green">Fixed header</header>
<main><h1>Admin</h1><input type="password" hidden></main>
"""
TABLE = """
<main><h1>Customers</h1><p>Manage the customer directory.</p>
<table><thead><tr><th>Customer</th><th>Status</th></tr></thead><tbody>
<tr><th scope="row">Private Name A</th><td><p>Private Name B</p><button>Private Button</button></td></tr>
<tr><td><h2>Private Heading</h2><label>Private Label<input placeholder="Private Placeholder"></label>
<a href="/records/1">Private Link</a></td><td>Private Status</td></tr>
</tbody></table><a href="/advanced">Advanced filters</a></main>
"""
FORM = """
<main><header><h1>Create customer</h1></header><p class="form-text">Enter the account details.</p>
<form action="/submitted" method="get"><label>Display name<input placeholder="Full name" value="Private Value"></label>
<textarea placeholder="Notes">Private Note</textarea><button>Save customer</button></form></main>
<script>document.querySelector('form').submit(); document.querySelector('form').requestSubmit();</script>
"""
DATA = """
<main><h1>Live data</h1><div class="skeleton">Loading data</div></main>
<script>
fetch('/read-data', {method:'POST', body:'report'}).then(response => response.text()).then(text => {
  setTimeout(() => {
    const paragraph = document.createElement('p');
    paragraph.textContent = text;
    document.querySelector('.skeleton').replaceWith(paragraph);
  }, 700);
});
fetch('/read-redirect', {method:'POST'}).catch(() => {});
</script>
"""


class AdminHandler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def reply(self, body="", status=200, **headers):
        payload = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        self.server.requests.append(("POST", self.path))
        self.rfile.read(int(self.headers.get("Content-Length", "0")))
        if self.path == "/authenticate":
            self.reply(status=303, Location="/signed-in", Set_Cookie="admin=allow; Path=/; HttpOnly")
        elif self.path == "/read-data" and "admin=allow" in self.headers.get("Cookie", ""):
            self.reply("Report loaded from the server.")
        elif self.path == "/read-redirect":
            self.reply(status=307, Location="/customers/4/delete")
        else:
            self.reply(status=405)

    def do_GET(self):
        self.server.requests.append(("GET", self.path))
        path = urlsplit(self.path).path
        if path == "/login":
            self.reply(LOGIN)
        elif path == "/popup-login":
            self.reply("<button onclick=\"window.open('/login')\">Open sign-in</button>")
        elif path == "/signed-in":
            self.reply("<h1>Signed in</h1><script>localStorage.setItem('local', 'ready');"
                       "sessionStorage.setItem('session', 'ready');</script>")
        elif path == "/external":
            self.reply(status=302, Location=f"http://localhost:{self.server.server_port}/other-origin")
        elif path == "/redirect-one":
            self.reply(status=302, Location="/redirect-two")
        elif path == "/redirect-two":
            self.reply(status=302, Location="/customers/4/delete")
        elif "admin=allow" not in self.headers.get("Cookie", "") or path == "/expired":
            self.reply(status=302, Location="/login")
        elif path == "/admin":
            self.reply('<html lang="en"><head><title>Admin Portal</title><meta property="og:site_name" content="Test System"></head>'
                       f'<body>{MENU}<script>if (localStorage.getItem("local") !== "ready" || '
                       'sessionStorage.getItem("session") !== "ready") location.replace("/login");</script></body></html>')
        elif path == "/table":
            self.reply(TABLE)
        elif path == "/customers/create":
            self.reply(FORM)
        elif path == "/data":
            self.reply(DATA)
        elif path == "/blank":
            self.reply("<title>Blank tool</title><main></main>")
        elif path == "/missing":
            self.reply(status=404)
        else:
            self.reply("<main><h1>Detail</h1></main>")


class SystemTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), AdminHandler)
        cls.server.requests = []
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

        def stop():
            cls.server.shutdown()
            cls.server.server_close()
            cls.thread.join()

        cls.addClassCleanup(stop)

    def setUp(self):
        self.server.requests.clear()
        working = tempfile.TemporaryDirectory()
        self.addCleanup(working.cleanup)
        self.state = Path(working.name) / "auth" / "state.json"
        self.output = Path(working.name) / "frames"

    def sign_in(self, popup=False):
        done = False

        def drive(page):
            nonlocal done
            if popup:
                with page.expect_popup(timeout=5000) as event:
                    page.get_by_role("button", name="Open sign-in").click()
                page = event.value
            page.locator('input[type="password"]').fill("testing")
            page.get_by_role("button", name="Sign in").click()
            page.wait_for_url("**/signed-in", wait_until="domcontentloaded")
            done = True

        result = login(self.base + ("/popup-login" if popup else "/login"), self.state,
                       confirmed=lambda: done, _headless=True, _hook=drive)
        self.assertIsNone(result)
        self.assertEqual(list(self.state.parent.iterdir()), [self.state])
        self.assertIn(("POST", "/authenticate"), self.server.requests)

    def test_popup_login_and_shallow_menu_discovery(self):
        self.sign_in(popup=True)
        self.server.requests.clear()
        result = discover(self.base + "/admin", state_path=self.state)
        self.assertFalse(result["login_page"])
        self.assertEqual((result["title"], result["site"], result["warnings"]), ("Admin Portal", "Test System", []))
        self.assertEqual([(item["url"].removeprefix(self.base), item["title"], item["group"])
                          for item in result["pages"][:8]], [
            ("/table", "Customers", "Operations"), ("/customers/create", "Add customer", "Operations"),
            ("/data", "Live data", "Reporting"), ("/blank", "Blank tool", "Tools"),
            ("/metronic", "Options", "Metronic"), ("/coreui", "Settings", "Core tools"),
            ("/admin#/overview", "SPA overview", ""), ("/admin#/stats", "SPA stats", ""),
        ])
        self.assertEqual(result["pages"][-1]["title"], "Ordinary link")
        self.assertEqual(result["pages"][-1]["group"], "")
        self.assertEqual(sum(item["url"].endswith("/table") for item in result["pages"]), 1)
        self.assertIn(self.base + "/customers/28", [item["url"] for item in result["pages"]])
        self.assertNotIn(("GET", "/table"), self.server.requests)
        self.assertIn(self.base + "/admin#/", [item["url"] for item in result["pages"]])
        self.assertIn(self.base + "/admin", [item["url"] for item in result["pages"]])

    def test_deep_discovery_denies_actions_and_collapses_records(self):
        self.sign_in()
        result = discover(self.base + "/admin", state_path=self.state, deep=True)
        urls = [item["url"].removeprefix(self.base) for item in result["pages"]]
        self.assertIn("/customers/17", urls)
        self.assertNotIn("/customers/28", urls)
        self.assertEqual(sum(url.startswith("/orders/") for url in urls), 1)
        self.assertIn({"url": self.base + "/advanced", "title": "Advanced filters", "group": "Customers"}, result["pages"])
        self.assertIn(("GET", "/customers/create"), self.server.requests)
        self.assertIn(("POST", "/read-data"), self.server.requests)
        self.assertTrue(any("Redirected off site" in warning for warning in result["warnings"]))
        self.assert_no_mutations()

    def assert_no_mutations(self):
        forbidden = {"/logout", "/customers/4/delete", "/inbox/mark-as-read", "/orders/3/approve",
                     "/orders/3/cancel", "/set_locale?lang=fr", "/file.pdf", "/opaque", "/submitted", "/other-origin"}
        self.assertFalse({path for _, path in self.server.requests} & forbidden)

    def test_capture_pages_filters_data_and_continues_after_failures(self):
        self.sign_in()
        paths = ["/admin", "/table", "/missing", "/customers/create", "/expired", "/data", "/external",
                 "/redirect-one", "/blank", "/logout"]
        paths.extend(f"/blank?frame={index}" for index in range(8))
        pages = [{"url": self.base + path, "title": "Directory" if path == "/table" else "", "group": "Operations"}
                 for path in paths]
        result = capture_pages(pages, self.output, width=700, height=413, state_path=self.state)
        sections = result["sections"]
        self.assertEqual([section["title"] for section in sections],
                         ["Admin", "Directory", "Create customer", "Live data"] + ["Blank tool"] * 9)
        self.assertEqual(result["pages"], 13)
        self.assertEqual(len(result["warnings"]), 5)
        self.assertTrue(any("HTTP 404" in warning for warning in result["warnings"]))
        self.assertTrue(any("Redirected off site" in warning for warning in result["warnings"]))
        self.assertTrue(any("Log in again" in warning for warning in result["warnings"]))
        self.assertEqual(sections[1]["columns"], ["Customer", "Status"])
        self.assertEqual(sections[1]["headings"], ["Customers"])
        self.assertIn("Full name", sections[2]["fields"])
        self.assertIn("Display name", sections[2]["fields"])
        self.assertIn("Notes", sections[2]["fields"])
        self.assertEqual(sections[2]["actions"], ["Save customer"])
        self.assertIn("Report loaded from the server.", sections[3]["text"])
        self.assertEqual(sections[4]["text"], "")
        self.assertNotIn("Private", json.dumps(sections))
        for section in sections:
            self.assertEqual((section["kind"], section["group"]), ("app", "Operations"))
            with Path(section["image"]).open("rb") as stream:
                header = stream.read(24)
            self.assertEqual(header[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", header[16:24]), (700, 413))
        self.assert_no_mutations()

    def test_missing_and_invalid_state_and_all_pages_require_login(self):
        for invalid in (None, "broken", '{"cookies":[{}],"origins":[]}'):
            with self.subTest(invalid=invalid):
                if invalid:
                    self.state.parent.mkdir(exist_ok=True)
                    self.state.write_text(invalid, encoding="utf-8")
                result = discover(self.base + "/admin", state_path=self.state)
                self.assertTrue(result["login_page"])
                self.assertEqual(result["final_url"], self.base + "/login")
                self.assertEqual(result["pages"], [])
        with self.assertRaisesRegex(WebsiteError, "Log in again"):
            capture_pages([{"url": self.base + "/table"}], self.output, width=640, height=360, state_path=self.state)

    def test_login_closes_or_cancels_without_saving(self):
        with self.assertRaisesRegex(WebsiteError, "Login window closed"):
            login(self.base + "/login", self.state, confirmed=lambda: False,
                  _headless=True, _hook=lambda page: page.close())
        with self.assertRaises(Cancelled):
            login(self.base + "/login", self.state, confirmed=lambda: False, cancelled=lambda: True, _headless=True)
        self.assertFalse(self.state.exists())


if __name__ == "__main__":
    unittest.main()
