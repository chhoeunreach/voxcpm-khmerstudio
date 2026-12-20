"""Automatic login with a typed user and password, against small fake systems in a real Chromium.

Run:  python scripts/studio/test_aistudio_signin.py
"""
import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from aistudio.website import Cancelled, WebsiteError, _same_site, discover, sign_in  # noqa: E402

USER, PASSWORD = "sokha@shop.test", "S3cret-ពាក្យ\"'<x>"
FORM = """<form action="/search"><input name="q" placeholder="Search user"><button>Search</button></form>
<form method="post" action="/auth"><label>Email<input type="email" name="email"></label>
<input type="password" name="password"><button type="button" onclick="this.form.password.type='text'">Show</button>
<input type="checkbox" name="remember"><a href="/forgot">Forgot?</a><button type="submit">ចូល</button></form>"""
SPA = """<div id="app">Loading</div><script>setTimeout(() => {
app.innerHTML = '<input id="phone" placeholder="Phone number"><input type="password" id="p"><div class="error"></div>'
  + '<button id="g">Login with Google</button><button id="b">Login</button>';
g.onclick = () => location.href = '/wrong-button';
b.onclick = async () => {
  const r = await fetch('/auth', {method: 'POST', headers: {'Content-Type': 'application/x-www-form-urlencoded'},
    body: new URLSearchParams({email: phone.value, password: p.value})});
  if (r.url.endsWith('/home')) { sessionStorage.setItem('token', 'abc'); app.innerHTML = '<h1>Dashboard</h1>'; }
  else document.querySelector('.error').textContent = 'Wrong account for ' + phone.value;
}; }, 900);</script>"""
TWO = """<form onsubmit="event.preventDefault(); document.body.innerHTML = document.getElementById('t').innerHTML">
<input name="username" autocomplete="username"><button>Next</button></form>
<template id="t"><form method="post" action="/auth?step=2"><input type="password" name="password"><button>Sign in</button></form></template>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def reply(self, body="", status=200, **headers):
        data = ("<!doctype html><meta charset=utf-8>" + body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        form = parse_qs(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode())
        self.server.posts.append((self.path, form))
        if self.path.startswith("/auth-") :
            return self.reply({"/auth-500": "Server error", "/auth-otp": "<input name=otp placeholder='OTP code'><button>Verify</button>",
                               "/auth-echo": "<div class='alert-danger'>No user " + USER + "</div>" + FORM}[self.path],
                              500 if self.path == "/auth-500" else 200)
        good = form.get("password") == [PASSWORD] and ("step=2" in self.path or form.get("email") == [USER])
        if good:
            self.reply(status=303, Location="/home", Set_Cookie="s=1; Path=/; HttpOnly")
        else:
            self.reply(status=303, Location="/login?bad=1")

    def do_GET(self):
        url = urlsplit(self.path)
        signed = "s=1" in self.headers.get("Cookie", "")
        pages = {"/login": ("<div class='alert-danger'>These credentials do not match.</div>" if url.query else "") + FORM,
                 "/spa": SPA, "/two": TWO, "/welcome": "<h1>Hi</h1><a href='/login'>Login</a>", "/plain": "<h1>Hi</h1>",
                 "/captcha": FORM.replace('<input type="checkbox"', '<input name="captcha" placeholder="Captcha"><input type="checkbox"'),
                 "/500": FORM.replace("/auth", "/auth-500"), "/otp": FORM.replace("/auth", "/auth-otp"),
                 "/echo": FORM.replace("/auth", "/auth-echo"),
                 "/home": "<title>Shop</title><nav><a href='/sales'>Sales</a></nav>"}
        if url.path == "/offsite":
            return self.reply(status=302, Location=f"http://localhost:{self.server.server_port}/login")
        if url.path == "/home" and not signed:
            return self.reply(status=302, Location="/login")
        self.reply(pages.get(url.path, "x"))


class SignIn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.server.posts = []
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(cls.server.shutdown)

    def setUp(self):
        self.server.posts.clear()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name) / "auth" / "state.json"

    def go(self, path, user=USER, password=PASSWORD, **kw):
        sign_in(self.base + path, self.state, user=user, password=password, **kw)

    def refused(self, path, pattern, **kw):
        with self.assertRaisesRegex(WebsiteError, pattern) as caught:
            self.go(path, **kw)
        self.assertNotIn(PASSWORD, str(caught.exception))
        self.assertNotIn(USER, str(caught.exception))
        self.assertFalse(self.state.exists())
        return str(caught.exception)

    def test_forms_of_all_kinds(self):
        for path in ("/login", "/home", "/welcome", "/spa", "/two"):
            with self.subTest(path=path):
                self.state.unlink(missing_ok=True)
                messages = []
                self.go(path, progress=lambda f, m: messages.append(m))
                saved = self.state.read_text(encoding="utf-8")
                self.assertNotIn("S3cret", saved)
                self.assertNotIn("S3cret", "".join(messages))
                self.assertEqual(len(self.server.posts), 1)
                self.server.posts.clear()
                found = discover(self.base + "/home", state_path=self.state)
                self.assertFalse(found["login_page"])
                self.assertEqual([p["title"] for p in found["pages"]][:1], ["Sales"])
                if path == "/spa":
                    self.assertEqual(json.loads(saved)["sessionStorage"]["entries"], {"token": "abc"})

    def test_wrong_password_is_tried_once(self):
        self.assertIn("do not match", self.refused("/login", "not accepted", password="nope"))
        self.assertEqual(len(self.server.posts), 1)
        self.server.posts.clear()
        self.refused("/spa", "not accepted", password="nope")
        self.assertEqual(len(self.server.posts), 1)

    def test_what_needs_a_person(self):
        self.refused("/captcha", "browser window")
        self.refused("/plain", "browser window")
        self.refused("/login", "User name", user="")
        self.refused("/offsite", "browser window")
        self.assertEqual(self.server.posts, [])  # nothing was sent anywhere
        self.refused("/otp", "browser window")
        self.refused("/500", "HTTP 500")
        self.refused("/echo", "not accepted")

    def test_cancel(self):
        with self.assertRaises(Cancelled):
            self.go("/login", cancelled=lambda: True)

    def test_password_stays_on_the_typed_site(self):
        for a, b, same in (("http://a.com/x", "https://www.a.com/login", True), ("https://a.com", "http://a.com", False),
                           ("https://a.com", "https://a.com.evil.com", False), ("http://h:8000", "http://h:8000/l", True),
                           ("http://h:8000", "http://h:9000/l", False), ("https://a.com", "https://sso.b.com", False)):
            self.assertEqual(_same_site(a, b), same, (a, b))


if __name__ == "__main__":
    unittest.main()
