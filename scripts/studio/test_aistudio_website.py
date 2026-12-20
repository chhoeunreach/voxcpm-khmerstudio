"""Website -> Video: the project workflow with a fake browser and fake models.

Run:  python scripts/studio/test_aistudio_website.py
"""

from __future__ import annotations

import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from aistudio import webscript, website  # noqa: E402
from aistudio.providers import ProviderRegistry  # noqa: E402
from aistudio.routes import router  # noqa: E402
from aistudio.services import StudioService  # noqa: E402
from aistudio.store import StudioStore  # noqa: E402


def fake_capture(url, out_dir, **kw):
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    secs = []
    for i in range(4):
        f = Path(out_dir) / f"s{i}.png"
        f.write_bytes(b"png%d" % i)
        secs.append({"title": f"Part {i}", "text": f"Text {i}.", "image": str(f), "url": url})
    return {"url": url, "final_url": url, "title": "Site", "site": "example.com", "description": "", "lang": "en",
            "pages": 1, "warnings": ["w1"], "sections": secs}


def fake_write(site, **kw):
    return {"title": "ចំណងជើង", "words": 6, "method": "ai", "warnings": [],
            "scenes": [{"title": f"T{i}", "text": f"អត្ថបទ {i}។ ប្រយោគ។", "en": f"Text {i}.", "visual": "v", "section": i}
                       for i in (0, 2, 3)]}


class WebsiteFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.built: list[dict] = []
        self.unloaded: list[str] = []
        ids = iter(range(1000))

        def new_project(name, w, h, fps):
            d = root / "projects" / "p1"
            (d / "cache").mkdir(parents=True, exist_ok=True)
            return "p1", d, {}

        self.ctx = {"root": root, "jobs": {}, "new_id": lambda: f"job{next(ids)}", "new_project": new_project,
                    "project_dir": lambda pid: root / "projects" / pid, "read_project": lambda pid: {"clips": []},
                    "list_voices": lambda: [], "unload": lambda *n: self.unloaded.extend(n),
                    "run_docvideo": lambda jid, pid, doc, opts, ref, bgm: self.built.append(
                        {**opts, "doc": doc.read_text(encoding="utf-8")})}
        self.store = StudioStore(root)
        self.svc = StudioService(self.ctx, self.store, ProviderRegistry(self.store.dir))
        self.sid = self.svc.create({"type": "website", "title": "example.com"})["id"]
        models = {"dubfit": types.SimpleNamespace(chat=None), "translate": types.SimpleNamespace()}
        for patch in (mock.patch.dict(sys.modules, models), mock.patch.object(website, "capture", fake_capture),
                      mock.patch.object(webscript, "write", fake_write)):
            patch.start()
            self.addCleanup(patch.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def wait(self, res):
        for _ in range(500):
            recs = {j["id"]: j for j in self.store.jobs(100)}
            if recs[res["job"]].get("status") in ("done", "error", "cancelled") and \
                    self.ctx["jobs"][res["job"]]["status"] != "running":
                time.sleep(0.05)
                return self.ctx["jobs"][res["job"]]
            time.sleep(0.01)
        self.fail("job did not finish")

    def analyze(self, **body):
        return self.wait(self.svc.analyze_website(self.sid, {"url": "https://example.com/a", "aspect": "9:16", **body}))

    def test_analyze_fills_script_and_storyboard(self):
        job = self.analyze(seconds=30)
        self.assertEqual(job["status"], "done", job)
        self.assertNotIn("result", job)
        p = self.svc.project(self.sid)
        self.assertEqual(len(p["script"]["scenes"]), 3)
        self.assertEqual([Path(f["file"]).name for f in p["storyboard"]["frames"]], ["s0.png", "s2.png", "s3.png"])
        self.assertEqual([f["scene_id"] for f in p["storyboard"]["frames"]], [s["id"] for s in p["script"]["scenes"]])
        self.assertTrue(p["storyboard"]["approved"])
        self.assertEqual((p["settings"]["width"], p["settings"]["height"], p["settings"]["duration"]), (1080, 1920, 30))
        self.assertEqual(p["source"]["website"]["warnings"], ["w1"])
        self.assertEqual(self.unloaded, ["llm", "mt"])

    def test_pictures_follow_their_scene_after_edits(self):
        self.analyze()
        scenes = self.svc.project(self.sid)["script"]["scenes"]
        self.svc.save_script(self.sid, {"scenes": [scenes[2], scenes[1]]})  # one removed, the rest swapped
        self.svc.split_scene(self.sid, 0, None)
        self.wait(self.svc.build_story(self.sid, {}))
        opts = self.built[0]
        self.assertEqual([Path(opts["storyboard_images"][str(i)]).name for i in range(3)], ["s3.png", "s3.png", "s2.png"])
        self.assertFalse(opts["read_titles"])
        self.assertEqual((opts["width"], opts["height"]), (1080, 1920))
        self.assertEqual(len(opts["doc"].split("\n\n")), 3)

    def test_site_error_reaches_the_user(self):
        def fail(*a, **k):
            raise website.WebsiteError("បើក Website មិនបាន")
        with mock.patch.object(website, "capture", fail):
            job = self.analyze()
        self.assertEqual((job["status"], job["error"]), ("error", "បើក Website មិនបាន"))
        p = self.svc.project(self.sid)
        self.assertEqual(p["status"], "failed")
        self.assertEqual(p["stages"][0]["status"], "error")

    def test_cancel_keeps_the_old_script(self):
        self.analyze()

        def stop(*a, **k):
            self.svc.cancel_job(list(self.ctx["jobs"])[-1])
            raise website.Cancelled()
        with mock.patch.object(website, "capture", stop):
            job = self.analyze()
        self.assertEqual(job["status"], "cancelled")
        p = self.svc.project(self.sid)
        self.assertEqual(len(p["script"]["scenes"]), 3)
        self.assertFalse(any(s["status"] == "running" for s in p["stages"]))

    def test_bad_input(self):
        for url in ("", "file:///c:/x", "javascript:alert(1)", "https://user:pw@example.com"):
            with self.assertRaises(ValueError, msg=url):
                self.svc.analyze_website(self.sid, {"url": url})
        with self.assertRaises(ValueError):
            self.svc.analyze_website(self.sid, {"url": "https://example.com", "seconds": "x"})
        story = self.svc.create({"type": "story"})["id"]
        with self.assertRaises(ValueError):
            self.svc.analyze_website(story, {"url": "https://example.com"})

    # ---- the user's own system: login, menu scan, chosen pages
    def test_login_waits_for_the_user_and_is_saved_per_site(self):
        def login(url, state_path, *, confirmed, progress=None, cancelled=None):
            while not confirmed():
                time.sleep(0.01)
            state_path.parent.mkdir(parents=True, exist_ok=True)
            state_path.write_text("{}")
        self.svc.set_status(self.sid, "completed")
        with mock.patch.object(website, "login", login, create=True):
            res = self.svc.website_login(self.sid, {"url": "http://localhost:8000/admin"})
            for _ in range(200):
                if self.ctx["jobs"][res["job"]].get("waiting_login"):
                    break
                time.sleep(0.01)
            self.assertFalse(self.svc.website_login_state(self.sid, "http://localhost:8000")["saved"])
            with self.assertRaises(RuntimeError):  # one job at a time
                self.svc.discover_website(self.sid, {"url": "http://localhost:8000"})
            with self.assertRaises(ValueError):
                self.svc.website_login_confirm(self.sid, "other")
            self.svc.website_login_confirm(self.sid, res["job"])
            self.assertEqual(self.wait(res)["status"], "done")
        self.assertTrue(self.svc.website_login_state(self.sid, "http://localhost:8000/x")["saved"])
        self.assertFalse(self.svc.website_login_state(self.sid, "http://localhost:9000")["saved"])
        self.assertFalse(self.svc.website_login_state(self.sid, "htt")["saved"])
        self.assertEqual(self.svc.project(self.sid)["status"], "completed")
        path, _ = self.store.export_bundle(self.sid)
        import zipfile
        with zipfile.ZipFile(path) as z:
            self.assertFalse([n for n in z.namelist() if "login" in n])
        self.svc.website_forget_login(self.sid, "http://localhost:8000")
        self.assertFalse(self.svc.website_login_state(self.sid, "http://localhost:8000")["saved"])

    def test_typed_password_is_used_once_and_kept_nowhere(self):
        seen = {}

        def sign_in(url, state_path, **kw):
            seen.update(kw)
            if kw["user"] == "bad":
                raise website.WebsiteError("no")
            state_path.parent.mkdir(parents=True, exist_ok=True)
            state_path.write_text("{}")
        body = {"url": "http://localhost:8000", "user": " admin ", "password": " Pa55-word "}
        with mock.patch.object(website, "sign_in", sign_in):
            with self.assertRaises(ValueError):
                self.svc.website_login(self.sid, {**body, "password": ""})
            self.assertEqual(self.wait(self.svc.website_login(self.sid, {**body, "user": "bad"}))["status"], "error")
            self.assertFalse(self.svc.website_login_state(self.sid, body["url"])["saved"])
            job = self.wait(self.svc.website_login(self.sid, body))
        self.assertEqual(job["status"], "done")
        self.assertEqual((seen["user"], seen["password"]), ("admin", " Pa55-word "))
        self.assertTrue(self.svc.website_login_state(self.sid, body["url"])["saved"])
        self.assertNotIn("Pa55", repr(self.ctx["jobs"]))
        for f in Path(self.tmp.name).rglob("*"):
            if f.is_file():
                self.assertNotIn(b"Pa55", f.read_bytes(), f)

    def test_scan_then_video_from_chosen_pages(self):
        home = "http://pos.local/"
        found = {"url": home, "final_url": "https://pos.local/home", "title": "POS", "site": "POS", "login_page": False,
                 "warnings": [], "pages": [{"url": "https://pos.local/sales", "title": "Sales", "group": "Sell"}]}
        seen = {}

        def capture_pages(pages, out, **kw):
            seen.update(pages=pages, **kw)
            return fake_capture(home, out)
        with mock.patch.object(website, "discover", lambda *a, **k: found, create=True):
            self.assertEqual(self.wait(self.svc.discover_website(self.sid, {"url": home}))["status"], "done")
        self.assertEqual(self.svc.project(self.sid)["source"]["system"]["pages"][0]["title"], "Sales")
        chosen = [{"url": "https://pos.local/stock", "title": "Stock"}, found["pages"][0]]
        with mock.patch.object(website, "capture_pages", capture_pages, create=True):
            job = self.analyze(url=home, pages=chosen)
        self.assertEqual(job["status"], "done", job)
        self.assertEqual([p["title"] for p in seen["pages"]], ["Stock", "Sales"])
        self.assertEqual(seen["state_path"], self.svc._login_file(home))
        src = self.svc.project(self.sid)["source"]
        self.assertEqual(src["website"]["selected"], ["https://pos.local/stock", "https://pos.local/sales"])
        self.assertIn("system", src)

    def test_chosen_pages_stay_on_the_system(self):
        for pages in ([{"url": "https://evil.example/x"}], [{"url": "https://example.com.evil/x"}], ["x"],
                      [{"url": f"https://example.com/{i}"} for i in range(31)]):
            with self.assertRaises(ValueError):
                self.svc.analyze_website(self.sid, {"url": "https://example.com", "pages": pages})

    def test_route(self):
        self.assertIn("/api/video-studio/projects/{sid}/website/analyze", {getattr(r, "path", "") for r in router.routes})


if __name__ == "__main__":
    unittest.main(verbosity=2)
