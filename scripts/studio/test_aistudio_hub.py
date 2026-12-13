"""Unit tests for the AI Video Studio backend.

Run from the repository root:
    python scripts/studio/test_aistudio_hub.py
or:
    python -m unittest scripts.studio.test_aistudio_hub   (with repo root on sys.path)
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from aistudio import content  # noqa: E402
from aistudio.providers import ProviderRegistry  # noqa: E402
from aistudio.routes import router  # noqa: E402
from aistudio.store import StudioStore  # noqa: E402


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = StudioStore(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_create_update_soft_delete_restore(self):
        p = self.store.create_project("Test project", "story")
        self.assertEqual(p["type"], "story")
        self.assertEqual(p["status"], "draft")
        self.assertEqual(p["settings"]["aspect"], "16:9")

        updated = self.store.update_project(p["id"], {"script": {"title": "Hello", "scenes": [{"num": 1}]}})
        self.assertEqual(updated["script"]["title"], "Hello")
        self.assertEqual(len(updated["script"]["scenes"]), 1)
        # merged, not replaced
        self.assertIn("moods", updated["script"])
        self.assertGreater(updated["updated"], 0)

        self.store.delete_project(p["id"])
        self.assertNotIn(p["id"], [x["id"] for x in self.store.list_projects()])
        self.assertIn(p["id"], [x["id"] for x in self.store.list_projects(include_deleted=True)])

        restored = self.store.restore_project(p["id"])
        self.assertFalse(restored["deleted"])
        self.assertIn(p["id"], [x["id"] for x in self.store.list_projects()])

    def test_duplicate_is_independent(self):
        p = self.store.create_project("Original", "dubbing")
        copy = self.store.duplicate_project(p["id"], "Copy")
        self.assertNotEqual(copy["id"], p["id"])
        self.assertEqual(copy["title"], "Copy")
        self.assertIsNone(copy["editor_pid"])

    def test_activity_settings_usage_media(self):
        p = self.store.create_project("Media test", "autoedit")
        self.assertTrue(any(a["project"] == p["id"] for a in self.store.activity()))

        settings = self.store.save_settings({"max_upload_mb": 128, "allow_4k": True})
        self.assertEqual(settings["max_upload_mb"], 128)
        self.assertTrue(settings["allow_4k"])

        usage = self.store.add_usage(jobs=1, tts_chars=25)
        self.assertEqual(usage["jobs"], 1)
        self.assertEqual(usage["tts_chars"], 25)

        item = {"id": "m1", "name": "a.png", "kind": "image", "file": "m1.png"}
        self.store.add_media(item)
        self.assertEqual(len(self.store.media_index()), 1)
        self.assertTrue(self.store.remove_media("m1"))
        self.assertEqual(self.store.media_index(), [])

    def test_project_id_is_validated(self):
        with self.assertRaises(ValueError):
            self.store.get_project("../escape")


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.reg = ProviderRegistry(self.dir)

    def tearDown(self):
        self.tmp.cleanup()

    def test_api_key_encrypted_at_rest_and_never_in_view(self):
        secret = "sk-unit-test-secret"
        self.reg.update("openai-llm", {
            "enabled": True,
            "config": {"base_url": "https://example.invalid/v1", "model": "test-model"},
            "api_key": secret,
        })
        raw = (self.dir / "providers.json").read_text(encoding="utf-8")
        self.assertNotIn(secret, raw)
        self.assertEqual(self.reg.key_for("openai-llm"), secret)
        self.assertTrue(self.reg.has_key("openai-llm"))

        view = self.reg.view()
        row = next(p for p in view["providers"] if p["id"] == "openai-llm")
        self.assertTrue(row["has_key"])
        self.assertNotIn("api_key", json.dumps(row))
        self.assertNotIn(secret, json.dumps(view))
        self.assertNotIn("key", row)

    def test_unconfigured_remote_reports_needs_key(self):
        st = self.reg.status("openai-image")
        self.assertEqual(st["status"], "needs_key")
        self.assertFalse(st["has_key"])

    def test_wikimedia_is_always_available_but_requires_network(self):
        st = self.reg.status("wikimedia-stock")
        self.assertEqual(st["status"], "available")
        self.assertTrue(st["enabled"])


class ContentTests(unittest.TestCase):
    def test_normalize_scenes_from_text(self):
        scenes = content.normalize_scenes("Scene One\nFirst sentence. Second sentence.\n\nScene Two\nAnother line.")
        self.assertEqual(len(scenes), 2)
        self.assertEqual(scenes[0]["num"], 1)
        self.assertIn("First sentence", scenes[0]["text"])
        self.assertGreater(scenes[0]["duration"], 0)

    def test_split_and_merge_scene(self):
        a, b = content.split_scene({"text": "One sentence. Two sentence. Three sentence.", "duration": 3})
        self.assertNotEqual(a["id"], b["id"])
        self.assertTrue(a["text"] and b["text"])
        merged = content.merge_scenes(a, b)
        self.assertIn(a["text"], merged["text"])
        self.assertIn(b["text"], merged["text"])

    def test_character_detection_is_transparent(self):
        scenes = [{"num": 1, "text": "Narrator: Once upon a time.\nSophea: Hello!\nDara: Hi there."}]
        chars = content.detect_characters(scenes)
        names = {c["name"] for c in chars}
        self.assertIn("Sophea", names)
        self.assertIn("Dara", names)
        self.assertTrue(any(c["role"] == "narrator" for c in chars))
        # no invented identity fields beyond defaults
        for c in chars:
            self.assertIn("voice", c)
            self.assertIn("lines", c)

    def test_khmer_subtitle_formats(self):
        segs = [{"start": 0, "end": 2.5, "text": "សួស្តីពិភពលោក"}]
        srt = content.to_srt(segs)
        vtt = content.to_vtt(segs)
        ass = content.to_ass(segs)
        self.assertIn("00:00:00,000 --> 00:00:02,500", srt)
        self.assertIn("សួស្តីពិភពលោក", srt)
        self.assertTrue(vtt.startswith("WEBVTT"))
        self.assertIn("Dialogue:", ass)
        self.assertIn("Kantumruy Pro", ass)


class RouteTests(unittest.TestCase):
    def test_expected_endpoints_are_registered(self):
        paths = {getattr(r, "path", "") for r in router.routes}
        for expected in (
            "/api/video-studio/dashboard",
            "/api/video-studio/projects",
            "/api/video-studio/projects/{sid}/script/generate",
            "/api/video-studio/projects/{sid}/storyboard/plan",
            "/api/video-studio/projects/{sid}/upload",
            "/api/video-studio/projects/{sid}/translate",
            "/api/video-studio/projects/{sid}/dub",
            "/api/video-studio/projects/{sid}/render",
            "/api/video-studio/providers",
            "/api/video-studio/jobs",
        ):
            self.assertIn(expected, paths)


if __name__ == "__main__":
    unittest.main(verbosity=2)
