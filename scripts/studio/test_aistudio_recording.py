"""Website -> Video: recorded steps in the service, and the zoom / box / pointer clips. Fake recorder, no browser.

Run:  python scripts/studio/test_aistudio_recording.py
"""
from __future__ import annotations

import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import spotlight  # noqa: E402
from docvideo import visual_clip  # noqa: E402
from test_aistudio_website import WebsiteFlow  # noqa: E402

PASSWORD = {"rect": [0.8, 0.8, 0.1, 0.1], "why": "password", "on": True}


def step(i, kind, **kw):
    return {"id": f"s{i}", "kind": kind, "label": "", "role": "button", "title": "Customers", "url": "http://x/customers",
            "rect": [0.1, 0.1, 0.1, 0.05], "masks": [], "raw": f"{i}.png", **kw}


def fake_record(url, out, *, width, height, stopped, on_step, **kw):
    Path(out).mkdir(parents=True)
    steps = [step(0, "page", rect=None), step(1, "click", label="Save", masks=[
        {"rect": [0.5, 0.5, 0.2, 0.2], "why": "phone", "on": True}, PASSWORD]), step(2, "page", rect=None)]
    for s in steps:
        im = Image.new("RGB", (width, height), "white")
        im.paste((0, 0, 255), (width // 2, height // 2, width * 3 // 5, height * 7 // 10))
        im.save(Path(out) / s["raw"])
    on_step(3)
    while not stopped():
        if kw["cancelled"]():
            return {}
        time.sleep(0.005)
    return {"title": "Customers", "site": "Shop", "url": url, "steps": steps, "warnings": []}


class RecordingFlow(WebsiteFlow):
    """Adds to the website tests' setUp; its own tests only."""

    def record(self):
        with mock.patch.dict(sys.modules, {"aistudio.recorder": types.SimpleNamespace(record=fake_record)}), \
                mock.patch("aistudio.recorder", types.SimpleNamespace(record=fake_record), create=True):
            res = self.svc.start_recording(self.sid, {"url": "http://localhost:9/", "aspect": "16:9"})
            job = self.ctx["jobs"][res["job"]]
            while job.get("steps") != 3:
                time.sleep(0.005)
            self.assertTrue(job["recording"])
            self.svc.stop_recording(self.sid, res["job"])
            self.assertEqual(self.wait(res)["status"], "done", job)
        return self.svc.project(self.sid)["source"]["recording"]

    def colour(self, hidden, at=(0.55, 0.6)):
        with Image.open(self.svc.recording_image(self.sid, "s1", hidden)) as im:
            return im.convert("RGB").getpixel((int(at[0] * im.width), int(at[1] * im.height)))

    def test_pictures_are_blurred_and_password_always(self):
        self.record()
        self.assertEqual(self.colour(False), (0, 0, 255))
        self.assertNotEqual(self.colour(True), (0, 0, 255))
        self.assertNotEqual(self.colour(False, (0.85, 0.85)), (255, 255, 255))

    def test_edit_order_labels_and_masks(self):
        self.record()
        p = self.svc.save_recording(self.sid, [
            {"id": "s1", "label": "Keep\nthis", "masks": [{"rect": [0.9, 0.9, 5, 5], "why": "manual", "on": True}, {"rect": "x"}]},
            {"id": "s0"}, {"id": "nope"}])
        steps = p["source"]["recording"]["steps"]
        self.assertEqual([s["id"] for s in steps], ["s1", "s0"])
        self.assertEqual(steps[0]["label"], "Keep this")
        self.assertEqual([m["why"] for m in steps[0]["masks"]], ["password", "manual"])
        self.assertEqual(steps[0]["masks"][1]["rect"], [0.9, 0.9, 0.1, 0.1])

    def test_script_uses_blurred_pictures_and_build_gets_focus(self):
        self.record()
        p = self.svc.script_from_recording(self.sid, {"seconds_per_step": 6, "lang": "km"})
        frames = p["storyboard"]["frames"]
        self.assertEqual(len(p["script"]["scenes"]), 3)
        self.assertEqual([bool(f["rect"]) for f in frames], [False, True, False])
        with Image.open(frames[1]["file"]) as im:
            self.assertNotEqual(im.convert("RGB").getpixel((int(.55 * im.width), int(.6 * im.height))), (0, 0, 255))
        self.wait(self.svc.build_story(self.sid, {}))
        opts = self.built[-1]
        self.assertEqual(opts["focus"], {"1": {"rect": [0.1, 0.1, 0.1, 0.05], "click": True}})
        self.assertEqual(opts["min_scene"], 6)

    def test_later_blur_also_reaches_the_script_pictures(self):
        self.record()
        p = self.svc.script_from_recording(self.sid, {"title": "របៀបរក្សាទុក"})
        self.assertIn("របៀបរក្សាទុក", p["script"]["scenes"][0]["text"])
        self.svc.save_recording(self.sid, [{"id": s["id"], "masks": [{"rect": [0, 0, 0.3, 0.3], "why": "manual"}]}
                                           for s in p["source"]["recording"]["steps"]])
        with Image.open(p["storyboard"]["frames"][1]["file"]) as im:
            self.assertEqual(im.convert("RGB").getpixel((int(.55 * im.width), int(.6 * im.height))), (0, 0, 255))

    def test_unblurred_pictures_are_not_exported(self):
        import zipfile
        self.record()
        self.svc.script_from_recording(self.sid, {})
        names = zipfile.ZipFile(self.store.export_bundle(self.sid)[0]).namelist()
        self.assertFalse([n for n in names if "cache" in n])
        self.assertTrue([n for n in names if "storyboard/rec_" in n])

    def test_new_recording_replaces_old_pictures(self):
        first = self.record()["dir"]
        second = self.record()["dir"]
        cache = self.store.project_dir(self.sid) / "cache"
        self.assertNotEqual(first, second)
        self.assertEqual([x.name for x in cache.glob("rec_*")], [second])

    def test_nothing_recorded_yet(self):
        with self.assertRaises(ValueError):
            self.svc.script_from_recording(self.sid, {})
        with self.assertRaises(ValueError):
            self.svc.stop_recording(self.sid, "job0")


for name in [n for n in dir(WebsiteFlow) if n.startswith("test_")]:  # already run by their own file
    setattr(RecordingFlow, name, None)
del WebsiteFlow


class Spotlight(unittest.TestCase):
    W, H = 1920, 1080

    def test_view_never_shows_the_edge(self):
        for rect in ([0, 0, .05, .03], [.95, .97, .05, .03], [.4, .4, .1, .1], [0, 0, 1, 1], [.5, 0, .0, .0]):
            s, x, y = spotlight.view(rect, self.W, self.H)
            self.assertTrue(1 <= s <= spotlight.MAX_ZOOM)
            self.assertLessEqual(x - s * self.W / 2, 0.01)
            self.assertGreaterEqual(x + s * self.W / 2, self.W - 0.01)
            self.assertLessEqual(y - s * self.H / 2, 0.01)
            self.assertGreaterEqual(y + s * self.H / 2, self.H - 0.01)

    def test_box_stays_on_the_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            made = {}

            def media(path, name):
                with Image.open(path) as im:
                    return made.setdefault(str(path), {"id": str(path), "kind": "image", "width": im.width, "height": im.height})
            pic = visual_clip({"id": "a", "kind": "image"}, "V1", 10, 6, self.W, self.H, "fit")
            clips, rect = [pic], [.7, .2, .1, .05]
            spotlight.add(clips, {"0": {"rect": rect, "click": True}}, self.W, self.H, work=Path(tmp), add_media=media,
                          visual_clip=visual_clip)
            box, hand = (next(c for c in clips if c["track"] == t) for t in ("V2", "V3"))
            view = [pic["kf"][a][1][1] for a in ("scale", "x", "y")]
            for got, want in zip((box["x"], box["y"]), spotlight.place((.75, .225), view, self.W, self.H)):
                self.assertAlmostEqual(got, want, places=3)
            self.assertGreaterEqual(box["start"], pic["start"] + pic["kf"]["x"][1][0])
            for c in (box, hand):
                self.assertAlmostEqual(c["start"] + c["dur"], 16)
            tip = spotlight.place((.75, .23), [pic["kf"][a][1][1] for a in ("scale", "x", "y")], self.W, self.H)
            self.assertAlmostEqual(hand["kf"]["x"][1][1], tip[0])
            self.assertAlmostEqual(hand["kf"]["y"][1][1], tip[1])


if __name__ == "__main__":
    unittest.main()
