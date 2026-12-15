import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageChops

from aistudio import privacy
from aistudio import recorder


_HOME = """<!doctype html><meta charset=utf-8><title>Workshop</title>
<style>
body { margin: 16px; background: white; font: 18px Arial }
table { border-collapse: collapse } td,th { padding: 8px 20px; text-align: left }
#signal { width: 65px; height: 35px; background: #e00000 }
dialog { margin: auto; border: 1px solid black }
iframe { width: 280px; height: 80px }
</style>
<h1>Workshop</h1>
<table><thead><tr><th>Customer name</th><th>ទូរស័ព្ទ</th></tr></thead>
<tbody><tr><td><a id=customer href="#details">Sok PrivateName</a></td><td>០១២ ៣៤៥ ៦៧៨</td></tr></tbody></table>
<dl><dt>Address</dt><dd>Unlisted Lane</dd></dl>
<div id=signal></div>
<button id=apply><i class="fa fa-trash"></i> Apply <span class=badge>19</span></button>
<button id=pop>Open modal</button>
<dialog><button id=dismiss>Close modal</button></dialog>
<form id=edit method=post>
<label>Note <input name=note placeholder="Enter note"></label>
<label>Area <select name=area><option>North</option><option>South</option></select></label>
<label><input type=checkbox> Confirmed</label>
<label><input type=radio name=option> Choice</label>
<button type=submit>Save</button>
</form>
<a id=tab href=/popup target=_blank>New tab</a>
<iframe title="Embedded" src=/frame></iframe>
<div id=shadow></div>
<script>
apply.onclick = () => signal.style.background = '#007000';
pop.onclick = () => document.querySelector('dialog').showModal();
dismiss.onclick = () => document.querySelector('dialog').close();
shadow.attachShadow({mode:'open'}).innerHTML = '<button>Shadow action</button><span> shadow@example.test</span>';
</script>"""
_FRAME = """<!doctype html><meta charset=utf-8><button>Frame action</button><p>Phone +855 12 345 678</p>"""
_POPUP = """<!doctype html><meta charset=utf-8><title>Popup</title>
<button onclick="this.textContent='Done'">Popup action</button>
<dialog><button onclick="this.parentElement.close()">Dismiss</button></dialog>"""
_LOGIN = """<!doctype html><meta charset=utf-8><title>Sign in</title>
<form action=/ method=post><label>Login account <input name=user></label>
<label>Password <input name=pass type=password></label><button>Sign in</button></form>"""
_SCROLL = """<!doctype html><meta charset=utf-8><title>Long page</title>
<style>body {{ margin:0 }} iframe {{ margin:12px; width:300px; height:100px }}</style>
<div style="height:1000px"></div><iframe src="http://localhost:{port}/frame"></iframe>
<h2>Heading one@example.test</h2><button>Button two@example.test</button>
<p id=split><span>three@</span><b>example.test</b></p><div style="height:1000px"></div>"""
_DIALOG = """<!doctype html><meta charset=utf-8><title>Native confirmation</title>
<button onclick="result.textContent = confirm('Proceed?') ? 'Accepted' : 'Dismissed'">Confirm</button>
<output id=result></output>"""


_PAGES = {}


class _Site(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        body = {"/": _HOME, "/frame": _FRAME, "/popup": _POPUP, "/login": _LOGIN, "/dialog": _DIALOG,
                "/scroll": _SCROLL.format(port=self.server.server_port), **_PAGES}.get(self.path, _HOME)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body.encode())

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(303)
        self.send_header("Location", "/")
        self.end_headers()


class RecorderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _Site)
        cls.worker = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.worker.start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.worker.join()
        cls.server.server_close()

    def test_actions_and_privacy(self):
        counts = []
        done = False
        observed = {}

        def drive(page):
            nonlocal done
            page.wait_for_load_state()
            self.assertEqual(page.evaluate("sessionStorage.getItem('saved')"), "yes")
            self.assertEqual(page.evaluate("localStorage.getItem('saved')"), "yes")
            page.evaluate("sessionStorage.setItem('saved', 'changed')")
            observed["target"] = page.locator("#apply").bounding_box()
            observed["signal"] = page.locator("#signal").bounding_box()
            observed["frame"] = page.frame_locator("iframe").get_by_text("Frame action").bounding_box()
            observed["masks"] = page.evaluate(privacy.MASKS_JS)
            page.locator("#apply").dblclick()
            page.locator("#apply").click()
            page.locator("#customer").click()
            page.get_by_label("Note").click()
            page.get_by_label("Note").press_sequentially("NeverReturnThisTypedValue")
            page.get_by_label("Area").press("ArrowDown")
            self.assertEqual(page.get_by_label("Area").input_value(), "South")
            page.get_by_label("Confirmed").check()
            page.get_by_label("Choice").check()
            page.get_by_text("Open modal").click()
            page.get_by_text("Close modal").click()
            page.frame_locator("iframe").get_by_text("Frame action").click()
            page.get_by_text("Shadow action").click()
            with page.expect_navigation():
                page.get_by_label("Note").press("Enter")
            with page.expect_popup() as opened:
                page.locator("#tab").click()
            popup = opened.value
            popup.wait_for_load_state()
            popup.get_by_text("Popup action").click()
            done = True

        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            state = directory / "state.json"
            state.write_text(json.dumps({"cookies": [], "origins": [{"origin": self.url,
                "localStorage": [{"name": "saved", "value": "yes"}]}],
                "sessionStorage": {"origin": self.url, "entries": {"saved": "yes"}}}), encoding="utf-8")
            saved = state.read_bytes()
            result = recorder.record(self.url, directory, width=640, height=360, state_path=state,
                                     stopped=lambda: done, on_step=counts.append, _headless=True, _hook=drive)
            self.assertEqual(state.read_bytes(), saved)
            steps = result["steps"]
            self.assertEqual(counts, list(range(1, len(steps) + 1)))
            self.assertEqual([step["kind"] for step in steps if step["kind"] == "page"], ["page", "page"])
            self.assertEqual(steps[-1]["title"], "Popup")
            items = [(step["kind"], step["label"]) for step in steps]
            self.assertEqual(items.count(("click", "Apply")), 1, items)
            self.assertEqual(items.count(("input", "Note")), 1, items)
            self.assertEqual(items.count(("select", "Area")), 1, items)
            for item in (("click", "Customer name"), ("check", "Confirmed"), ("check", "Choice"), ("click", "Open modal"),
                         ("click", "Close modal"), ("click", "Frame action"), ("click", "Shadow action"),
                         ("key", "Note"), ("click", "New tab"), ("click", "Popup action")):
                self.assertIn(item, items)
            serialized = json.dumps(result, ensure_ascii=False)
            for secret in ("Sok PrivateName", "Unlisted Lane", "NeverReturnThisTypedValue", "shadow@example.test",
                           "០១២ ៣៤៥ ៦៧៨", "South"):
                self.assertNotIn(secret, serialized)
            self.assertTrue({"email", "phone", "cell", "field"} <= {item["why"] for item in observed["masks"]})
            apply_step = next(step for step in steps if step["label"] == "Apply")
            self.assertIsNotNone(apply_step["raw"], result["warnings"])
            for label, box in (("Apply", observed["target"]), ("Frame action", observed["frame"])):
                step = next(step for step in steps if step["label"] == label)
                for got, want in zip(step["rect"], (box["x"] / 1280, box["y"] / 720, box["width"] / 1280, box["height"] / 720)):
                    self.assertAlmostEqual(got, want, delta=.002)
            src, dst = directory / apply_step["raw"], directory / "masked.png"
            privacy.apply(src, dst, apply_step["masks"], keep=apply_step["rect"])
            with Image.open(src) as before, Image.open(dst) as after:
                self.assertEqual(before.size, (640, 360))
                signal = observed["signal"]
                pixel = (int((signal["x"] + 10) / 2), int((signal["y"] + 10) / 2))
                self.assertEqual(before.getpixel(pixel), (224, 0, 0))
                self.assertEqual(after.getpixel(pixel), before.getpixel(pixel))
                difference = ImageChops.difference(before, after)
                self.assertIsNotNone(difference.getbbox())
                self.assertIsNone(difference.crop((400, 0, 640, 360)).getbbox())

    def test_login_excluded_and_close_is_normal(self):
        def drive(page):
            page.get_by_label("Login account").press_sequentially("PrivateLogin")
            page.get_by_label("Password").press_sequentially("PrivatePassword")
            page.get_by_role("button", name="Sign in").click()
            page.get_by_text("Apply").click()
            page.wait_for_timeout(150)
            page.close()

        with tempfile.TemporaryDirectory() as folder:
            result = recorder.record(self.url + "/login", Path(folder), width=400, height=400,
                                     stopped=lambda: False, _headless=True, _hook=drive)
        self.assertEqual([step["kind"] for step in result["steps"]], ["page", "click", "page"])
        self.assertEqual(result["steps"][1]["label"], "Apply")
        self.assertNotIn("Sign in", json.dumps(result))

    def test_password_solid_disabled_mask_unchanged_and_cancel(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            src, dst = directory / "src.png", directory / "dst.png"
            Image.new("RGB", (100, 100), "white").save(src)
            privacy.apply(src, dst, [{"rect": [.2, .2, .3, .3], "why": "password"},
                                     {"rect": [.7, .7, .2, .2], "on": False}], keep=[.25, .25, .2, .2])
            with Image.open(dst) as image:
                self.assertEqual(image.getpixel((25, 25)), (25, 25, 25))
                self.assertEqual(image.getpixel((75, 75)), (255, 255, 255))
            with self.assertRaises(recorder.Cancelled):
                recorder.record(self.url, directory, width=400, height=400,
                                stopped=lambda: False, cancelled=lambda: True, _headless=True)

    def test_scrolled_cross_origin_frame_and_protected_text(self):
        done = False
        observed = {}

        def drive(page):
            nonlocal done
            page.wait_for_load_state()
            page.evaluate("scrollTo(0, 950)")
            page.wait_for_timeout(160)
            self.assertIsNone(page.locator("iframe").evaluate("node => node.contentDocument"))
            viewport = page.evaluate("() => [innerWidth, innerHeight]")
            button = page.frame_locator("iframe").get_by_text("Frame action")
            box = button.bounding_box()
            observed["rect"] = [box["x"] / viewport[0], box["y"] / viewport[1],
                                box["width"] / viewport[0], box["height"] / viewport[1]]
            masks = page.evaluate(privacy.MASKS_JS)
            self.assertTrue(masks)
            self.assertTrue(all(mask["why"] == "email" for mask in masks), masks)
            split = page.locator("#split").bounding_box()
            for box in (split, page.locator("h2").bounding_box(), page.locator("button").bounding_box()):
                self.assertTrue(any(box["y"] <= mask["rect"][1] * viewport[1] <= box["y"] + box["height"]
                                    for mask in masks), masks)
            button.click()
            done = True

        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            result = recorder.record(self.url + "/scroll", directory, width=640, height=360,
                                     stopped=lambda: done, _headless=True, _hook=drive)
            step = next(step for step in result["steps"] if step["label"] == "Frame action")
            self.assertIsNotNone(step["raw"], result["warnings"])
            self.assertIn("phone", {mask["why"] for mask in step["masks"]})
            for got, expected in zip(step["rect"], observed["rect"]):
                self.assertAlmostEqual(got, expected, delta=.002)

    def test_native_dialogs_are_left_unanswered(self):
        done = False

        def drive(page):
            nonlocal done
            answers = iter((True, False))

            def answer(dialog):
                if next(answers):
                    dialog.accept()
                else:
                    dialog.dismiss()

            page.on("dialog", answer)
            page.get_by_role("button", name="Confirm").click()
            self.assertEqual(page.locator("#result").text_content(), "Accepted")
            page.wait_for_timeout(650)
            page.get_by_role("button", name="Confirm").click()
            self.assertEqual(page.locator("#result").text_content(), "Dismissed")
            done = True

        with tempfile.TemporaryDirectory() as folder:
            result = recorder.record(self.url + "/dialog", Path(folder), width=400, height=400,
                                     stopped=lambda: done, _headless=True, _hook=drive)
        self.assertEqual([step["kind"] for step in result["steps"]], ["page", "click", "click", "page"])

    def test_step_limit_reserves_result_at_portrait_size(self):
        calls = 0

        def drive(page):
            nonlocal calls
            calls += 1
            self.assertEqual(calls, 1, "The recorder should stop after reaching the patched limit")
            page.locator("#apply").tap()
            page.get_by_text("Open modal").tap()
            page.get_by_text("Close modal").tap()
            page.get_by_text("Shadow action").tap()

        with tempfile.TemporaryDirectory() as folder, patch.object(recorder, "_STEPS", 4):
            directory = Path(folder)
            result = recorder.record(self.url, directory, width=270, height=480, stopped=lambda: False,
                                     _headless=True, _hook=drive)
            steps = result["steps"]
            self.assertEqual([step["kind"] for step in steps], ["page", "click", "click", "page"])
            self.assertIn(recorder._LIMIT, result["warnings"])
            with Image.open(directory / steps[1]["raw"]) as picture:
                self.assertEqual(picture.size, (270, 480))


_PRIVATE = """<!doctype html><meta charset=utf-8><style>body{margin:0;font:14px Arial}</style>
<header><h1>Shop</h1><ul><li><a id=menu href=#>Customers</a></li></ul><div><img src=x width=20 height=20><span class=secret>Vong Dara</span></div>
<button class=user-menu><b class="user-name secret">Meas Sokha</b></button></header>
<h3>Total <b id=kpi>$1,250.00</b></h3>
<table><tr><td>ឈ្មោះ</td><td>Status</td></tr><tr><td class=secret>សុខ ដារ៉ា</td><td class=open>Active</td></tr></table>
<table><tr><th>Payment status</th><th>Balance</th></tr><tr><td class=open>Paid</td><td class=secret>12</td></tr></table>
<p class=secret>+855 096 123 4567</p>
<div style="overflow:hidden;width:20px;height:20px"><div style="position:fixed;left:300px;top:200px"><span class=secret>other@example.test</span></div></div>
<div style="position:fixed;left:500px;top:300px"><b class=under>under@example.test</b></div><div style="position:fixed;left:480px;top:280px;width:300px;height:90px;background:#fff"></div>
<div style="position:fixed;left:500px;top:450px"><b class=secret>dim@example.test</b></div><div style="position:fixed;left:480px;top:430px;width:300px;height:90px;background:#0005"></div>
<button class=open>Edit customer</button><a class=open>Products</a>"""


class PrivacyRules(unittest.TestCase):
    def test_what_is_covered(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1000, "height": 600})
            page.set_content(_PRIVATE)
            masks = [m["rect"] for m in page.evaluate(privacy.MASKS_JS)]

            def covered(node):
                b = node.bounding_box()
                x, y = (b["x"] + min(b["width"], 30) / 2) / 1000, (b["y"] + b["height"] / 2) / 600
                return any(r[0] <= x <= r[0] + r[2] and r[1] <= y <= r[1] + r[3] for r in masks)
            for node in page.query_selector_all(".secret, #kpi"):
                self.assertTrue(covered(node), node.inner_text())
            for node in page.query_selector_all(".open, .under, h1, #menu"):
                self.assertFalse(covered(node), node.inner_text())
            browser.close()


class Keys(unittest.TestCase):
    def test_enter_without_form_and_date_field(self):
        page_html = """<!doctype html><title>T</title><input id=q aria-label=Find onkeydown="if(event.key=='Enter')event.preventDefault()">
<form onsubmit="return false"><input id=f aria-label=Filter onkeydown="if(event.key=='Enter')event.preventDefault()"><input id=d type=date aria-label=Day></form>"""
        todo = [lambda p: (p.click("#q"), p.keyboard.type("secret words"), p.keyboard.press("Enter")),
                lambda p: (p.click("#f"), p.keyboard.type("hidden"), p.keyboard.press("Enter")),
                lambda p: (p.click("#d"), p.keyboard.type("01022026"))]
        with patch.dict(_PAGES, {"/keys": page_html}), tempfile.TemporaryDirectory() as folder:
            server = ThreadingHTTPServer(("127.0.0.1", 0), _Site)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                def drive(page):
                    page.wait_for_timeout(300)
                    if todo:
                        todo.pop(0)(page)
                result = recorder.record(f"http://127.0.0.1:{server.server_port}/keys", Path(folder), width=640, height=360,
                                         stopped=lambda: not todo, _headless=True, _hook=drive)
            finally:
                server.shutdown()
                server.server_close()
        self.assertEqual([(s["kind"], s["label"]) for s in result["steps"]],
                         [("page", ""), ("input", "Find"), ("key", "Find"), ("input", "Filter"), ("key", "Filter"),
                          ("input", "Day"), ("page", "")])
        self.assertTrue(all(s["raw"] for s in result["steps"]), result["warnings"])
        for secret in ("secret", "hidden", "2026"):
            self.assertNotIn(secret, json.dumps(result))


if __name__ == "__main__":
    unittest.main()
