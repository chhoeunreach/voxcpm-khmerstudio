"""Tests for AI Studio autosave/versions, export/import, render queue, tags
and the offline image adapter.

Run:  python scripts/studio/test_aistudio_features.py
 or:  python -m unittest scripts.studio.test_aistudio_features
"""

from __future__ import annotations

import io
import json
import sys
import tempfile
import time
import unittest
import uuid
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from aistudio.providers import ProviderRegistry  # noqa: E402
from aistudio.routes import router  # noqa: E402
from aistudio.services import StudioService  # noqa: E402
from aistudio.store import StudioStore  # noqa: E402


def _ctx(root: Path) -> dict:
    jobs: dict = {}
    projects_dir = root / "projects"
    projects_dir.mkdir(parents=True, exist_ok=True)

    def project_dir(pid: str) -> Path:
        d = projects_dir / pid
        d.mkdir(parents=True, exist_ok=True)
        return d

    return {
        "jobs": jobs,
        "projects_dir": projects_dir,
        "project_dir": project_dir,
        "new_id": lambda: "job_" + uuid.uuid4().hex[:8],
        "read_project": lambda pid: json.loads((project_dir(pid) / "project.json").read_text(encoding="utf-8")),
        "write_project": lambda pid, data: (project_dir(pid) / "project.json").write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8"),
        "list_voices": lambda: [{"id": "f_sophea", "name": "Sophea", "gender": "female", "age": "young"}],
        "run_export": lambda *a, **k: None,
        "root": root,
    }


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = StudioStore(self.root)
        self.reg = ProviderRegistry(self.store.dir)
        self.ctx = _ctx(self.root)
        self.svc = StudioService(self.ctx, self.store, self.reg)

    def tearDown(self):
        self.tmp.cleanup()


class VersionTests(Base):
    def test_snapshot_dedupe_list_restore_delete(self):
        p = self.store.create_project("Versioned", "story")
        sid = p["id"]
        self.svc.save_script(sid, {"title": "One", "scenes": [{"text": "សួស្តី"}]})
        first = self.store.snapshot_project(sid, "checkpoint")
        self.assertIsNotNone(first)
        # identical content is not snapshotted twice
        self.assertIsNone(self.store.snapshot_project(sid, "checkpoint"))
        versions = self.store.list_versions(sid)
        self.assertTrue(versions)
        self.assertEqual(versions[0]["label"], "checkpoint")

        # change and snapshot again
        self.svc.save_script(sid, {"title": "Two", "scenes": [{"text": "អរគុណ"}]})
        self.store.snapshot_project(sid, "second", force=True)
        self.assertGreaterEqual(len(self.store.list_versions(sid)), 2)

        # restore the first checkpoint -> script title comes back
        self.store.restore_version(sid, first)
        self.assertEqual(self.store.get_project(sid)["script"]["title"], "One")
        # restore itself is undoable
        self.assertTrue(any(v["label"] == "before-restore" for v in self.store.list_versions(sid)))

        self.assertTrue(self.store.delete_version(sid, first))
        self.assertFalse(self.store.delete_version(sid, first))

    def test_autosave_on_save_script_creates_restore_point(self):
        p = self.store.create_project("Autosave", "story")
        sid = p["id"]
        self.svc.save_script(sid, {"title": "A", "scenes": [{"text": "បន្ទាត់មួយ"}]})
        before = len(self.store.list_versions(sid))
        self.svc.save_script(sid, {"title": "B", "scenes": [{"text": "បន្ទាត់ពីរ"}]})
        self.assertGreater(len(self.store.list_versions(sid)), before)


class TagSearchTests(Base):
    def test_tags_filter_and_sort(self):
        a = self.store.create_project("Alpha", "story")
        b = self.store.create_project("Beta", "dubbing")
        self.svc.save_tags(a["id"], ["tutorial", "khmer", "khmer"])
        self.svc.save_tags(b["id"], ["music"])
        self.assertEqual(self.svc.tags(), ["khmer", "music", "tutorial"])

        only = self.svc.list(tag="khmer")
        self.assertEqual([p["id"] for p in only], [a["id"]])
        self.assertEqual(len(self.svc.list(tag="nope")), 0)

        titles = [p["title"] for p in self.svc.list(sort="title", order="asc")]
        self.assertEqual(titles, ["Alpha", "Beta"])

        hit = self.svc.list(q="khmer")
        self.assertEqual([p["id"] for p in hit], [a["id"]])


class ExportImportTests(Base):
    def test_export_then_import_rewrites_paths(self):
        p = self.store.create_project("Bundle", "story")
        sid = p["id"]
        # a real file referenced by an absolute path inside the project folder
        img = self.store.project_dir(sid) / "storyboard" / "001.png"
        img.parent.mkdir(parents=True, exist_ok=True)
        img.write_bytes(b"\x89PNG fake")
        data = self.store.get_project(sid)
        data["storyboard"] = {"frames": [{"num": 1, "file": str(img.resolve()), "approved": True}],
                              "approved": True}
        data["editor_pid"] = "old_editor"
        self.store.save_project(data)

        zip_path, fname = self.store.export_bundle(sid)
        self.assertTrue(zip_path.is_file())
        self.assertTrue(fname.endswith(".zip"))
        with zipfile.ZipFile(zip_path) as zf:
            names = zf.namelist()
            self.assertIn("project.json", names)
            self.assertIn("manifest.json", names)
            self.assertTrue(any(n.startswith("files/storyboard/001.png") for n in names))

        with zip_path.open("rb") as fh:
            new = self.store.import_bundle(fh)
        self.assertNotEqual(new["id"], sid)
        self.assertIsNone(new["editor_pid"])
        self.assertEqual(new["render"]["outputs"], [])
        frame_file = new["storyboard"]["frames"][0]["file"]
        self.assertIn(new["id"], frame_file)
        self.assertTrue(Path(frame_file).is_file())
        self.assertNotIn(sid, frame_file)

    def test_rejects_unsafe_archive(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("../evil.txt", "x")
            zf.writestr("project.json", json.dumps({"title": "x", "type": "story"}))
        buf.seek(0)
        with self.assertRaises(ValueError):
            self.store.import_bundle(buf)


class OfflineImageProviderTests(Base):
    def test_local_sd_is_listed_and_unavailable_until_configured(self):
        ids = {p["id"] for p in self.reg.view()["providers"]}
        self.assertIn("local-sd", ids)
        # disabled by default -> disabled
        self.assertEqual(self.reg.status("local-sd")["status"], "disabled")
        # enabled but no URL -> unavailable (never faked)
        self.reg.update("local-sd", {"enabled": True, "config": {"base_url": ""}})
        st = self.reg.status("local-sd")
        self.assertEqual(st["status"], "unavailable")
        self.assertIn("URL", st["note"])
        # nothing usable for the image category
        self.assertIsNone(self.reg.default_for("image"))

    def test_local_sd_test_connection_without_url_fails(self):
        self.reg.update("local-sd", {"enabled": True, "config": {"base_url": ""}})
        res = self.reg.test("local-sd")
        self.assertFalse(res["ok"])


class QueueTests(Base):
    def _project_with_editor(self):
        p = self.store.create_project("Queued", "story")
        data = self.store.get_project(p["id"])
        data["editor_pid"] = "editor_" + uuid.uuid4().hex[:6]
        self.store.save_project(data)
        return data

    def test_enqueue_runs_and_completes(self):
        data = self._project_with_editor()

        def fake_render(sid, body):
            jid = self.ctx["new_id"]()
            self.svc.jobs[jid] = {"id": jid, "status": "done", "progress": 1.0,
                                  "stage": "render", "project": sid}
            return {"job": jid}

        self.svc.render = fake_render  # avoid real ffmpeg
        item = self.svc.enqueue_render(data["id"], {"format": "mp4"})
        self.assertEqual(item["status"], "queued")
        deadline = time.time() + 10
        while time.time() < deadline:
            items = self.svc.queue_view()
            done = [x for x in items["history"] if x["id"] == item["id"]]
            if done:
                self.assertEqual(done[0]["status"], "done")
                break
            time.sleep(0.1)
        else:
            self.fail("queue item did not finish")
        self.assertTrue((self.store.dir / "queue.json").is_file())

    def test_enqueue_requires_timeline(self):
        p = self.store.create_project("No editor", "story")
        with self.assertRaises(ValueError):
            self.svc.enqueue_render(p["id"], {})

    def test_remove_finished_item_and_cancel_unknown(self):
        data = self._project_with_editor()
        self.svc.render = lambda sid, body: {"job": "job_x"}
        self.svc.jobs["job_x"] = {"id": "job_x", "status": "done", "progress": 1.0}
        item = self.svc.enqueue_render(data["id"], {})
        deadline = time.time() + 10
        while time.time() < deadline and not any(
                x["id"] == item["id"] for x in self.svc.queue_view()["history"]):
            time.sleep(0.05)
        self.svc.remove_queue_item(item["id"])
        self.assertFalse(any(x["id"] == item["id"] for x in self.svc.queue_view()["history"]))
        with self.assertRaises(KeyError):
            self.svc.cancel_queue_item("q_missing")


class RouteTests(unittest.TestCase):
    def test_new_endpoints_registered(self):
        paths = {getattr(r, "path", "") for r in router.routes}
        for expected in (
            "/api/video-studio/projects/{sid}/versions",
            "/api/video-studio/projects/{sid}/versions/{name}/restore",
            "/api/video-studio/projects/{sid}/export",
            "/api/video-studio/import",
            "/api/video-studio/projects/{sid}/queue",
            "/api/video-studio/queue",
            "/api/video-studio/projects/{sid}/tags",
        ):
            self.assertIn(expected, paths)


if __name__ == "__main__":
    unittest.main(verbosity=2)
