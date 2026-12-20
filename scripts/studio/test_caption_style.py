import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import docvideo
from aistudio.content import clean_caption_style, normalize_scenes, split_scene
from render import CAP_ANIMS, build_ass


class CaptionStyleTests(unittest.TestCase):
    def test_clean_caption_style(self):
        raw = {"font": " Family ", "size": 400, "letterSpacing": -11, "outline": -1,
               "boxPad": 100, "boxOpacity": 3, "color": "#Aa123F", "boxColor": "#123456",
               "outlineColor": "#123", "hlColor": "#abcdef\n", "bold": False, "shadow": "false",
               "box": True, "position": "middle", "anim": "pill", "unknown": "ignored"}
        self.assertEqual(clean_caption_style(raw), {
            "font": "Family", "size": 200, "letterSpacing": -10, "outline": 0, "boxPad": 80,
            "boxOpacity": 1, "color": "#Aa123F", "boxColor": "#123456", "bold": False,
            "box": True, "position": "middle", "anim": "pill",
        })
        self.assertEqual(clean_caption_style({"size": None}), {"size": None})
        self.assertEqual(clean_caption_style({"size": 0, "letterSpacing": 100, "outline": 30,
                                              "boxPad": -1, "boxOpacity": -1}),
                         {"size": 12, "letterSpacing": 40, "outline": 20, "boxPad": 0, "boxOpacity": 0})
        self.assertEqual(clean_caption_style({"size": True, "letterSpacing": "4", "outline": float("inf"),
                                              "boxOpacity": float("nan"), "position": [], "anim": "slide"}), {})
        self.assertEqual(clean_caption_style(["invalid"]), {})
        for anim in CAP_ANIMS:
            self.assertEqual(clean_caption_style({"anim": anim}), {"anim": anim})

    def test_normalize_and_split_keep_style(self):
        scene, unstyled = normalize_scenes([
            {"text": "First. Second.", "style": {"color": "#123456", "size": 250, "track": "bad"}},
            {"text": "Third."},
        ])
        self.assertEqual(scene["style"], {"color": "#123456", "size": 200})
        self.assertEqual(unstyled["style"], {})
        first, second = split_scene(scene)
        self.assertEqual(first["style"], second["style"])
        first["style"]["size"] = 12
        self.assertEqual(second["style"], scene["style"])

    def test_legacy_props(self):
        lay = docvideo.layout(1920, 1080)
        self.assertEqual(docvideo.caption_props({}, lay, "Fallback"), {
            "font": "Fallback", "size": 60, "color": "#ffffff", "bold": True, "capAnim": "karaoke",
            "hlColor": "#ffd60a", "outline": 4, "outlineColor": "#000000", "shadow": True,
            "kf": {"scale": [[0, 0.8], [0.12, 1.06], [0.22, 1]]}, "kfEase": True,
        })
        self.assertEqual(docvideo.caption_props({"cap_style": "box", "cap_color": "#123456",
                                                "cap_anim": "pop", "hl_color": "#654321",
                                                "cap_entrance": "fade"}, lay, "Fallback"), {
            "font": "Fallback", "size": 60, "color": "#123456", "bold": True, "capAnim": "pop",
            "hlColor": "#654321", "box": True, "boxColor": "#000000", "boxPad": 14,
            "boxOpacity": 0.6, "fadeIn": 0.15, "fadeOut": 0.1,
        })

    def test_caption_props_mapping_and_font_fallback(self):
        lay = docvideo.layout(540, 960)
        caption = {"font": "Installed", "size": 80, "color": "#123456", "letterSpacing": 1.5,
                   "bold": False, "shadow": False, "outline": 0, "outlineColor": "#112233",
                   "box": True, "boxColor": "#aabbcc", "boxOpacity": 0, "boxPad": 4,
                   "anim": "none", "hlColor": "#aabb00"}
        opts = {"caption": caption, "cap_entrance": "none"}
        # size, letterSpacing, outline and boxPad are px at 1080p: scaled by k = 540/1080
        expected = {**caption, "size": 40, "letterSpacing": 0.75, "outline": 0, "boxPad": 2,
                    "y": lay["cap_y"], "capAnim": "none"}
        del expected["anim"]
        self.assertEqual(docvideo.caption_props(opts, lay, "Fallback", fonts={"Installed": {}}), expected)
        self.assertEqual(docvideo.caption_props(opts, lay, "Fallback", fonts={})["font"], "Fallback")
        self.assertEqual(docvideo.caption_props({"caption": {"size": None}}, lay, "Fallback")["size"], 32)

    def test_position_mapping(self):
        for width, height, top in ((960, 540, 0.14), (540, 540, 0.14), (540, 960, 0.2)):
            lay = docvideo.layout(width, height)
            for position, expected in (("top", height * top), ("middle", height * 0.5), ("bottom", lay["cap_y"])):
                with self.subTest(width=width, height=height, position=position):
                    props = docvideo.caption_props({"caption": {"position": position}}, lay, "Fallback")
                    self.assertAlmostEqual(props["y"], expected)

    def test_build_ass_letter_spacing(self):
        clip = docvideo.text_clip("T1", 0, 1, "Hello", 200, 100, font="Family", scale=2)
        project = {"width": 400, "height": 200, "tracks": [{"id": "T1", "kind": "text"}], "clips": [clip]}
        ratios = {"Family": 1.25}
        baseline = build_ass(project, ratios)
        self.assertNotIn("\\fsp", baseline)
        clip["letterSpacing"] = 0
        self.assertEqual(build_ass(project, ratios), baseline)
        for spacing, tag in ((2.5, "\\fsp5"), (-2, "\\fsp-4")):
            clip["letterSpacing"] = spacing
            self.assertIn(tag, build_ass(project, ratios))

    def test_build_ass_khmer_spacing_widens_word_gaps(self):
        # \\fsp breaks Khmer shaping in libass, so joined scripts get extra spaces between words.
        clip = docvideo.text_clip("T1", 0, 1, "\u179f\u17bd\u179f\u17d2\u178f\u17b8 \u1781\u17d2\u1798\u17c2\u179a", 40, 100)
        project = {"width": 400, "height": 200, "tracks": [{"id": "T1", "kind": "text"}], "clips": [clip]}
        for spacing in (4, -2):
            clip["letterSpacing"] = spacing
            ass = build_ass(project, {})
            self.assertNotIn("\\fsp", ass)
            gap = "  " if spacing > 0 else " \u1781"
            self.assertIn("\u17b8" + gap, ass)


class CaptionBuilderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        stubs = {
            "aistudio.providers": SimpleNamespace(ProviderRegistry=object),
            "aistudio.store": SimpleNamespace(StudioStore=object, now=Mock(), _atomic_json=Mock()),
        }
        with patch.dict(sys.modules, stubs):
            cls.service_class = importlib.import_module("aistudio.services").StudioService

    def make_service(self, data):
        service = self.service_class({"jobs": {}}, Mock(), Mock())
        service.project = Mock(return_value=data)
        service.checkpoint = Mock()
        service.snapshot = Mock()
        service.set_stage = Mock()
        return service

    def test_story_empty_and_blank_line_scenes_keep_styles_aligned(self):
        # an empty scene and a blank line inside a scene must not shift the later scenes' styles
        scenes = normalize_scenes([
            {"title": "One", "text": "Para one.\n\nPara two."},
            {"title": "", "text": "   "},
            {"title": "Three", "text": "Third.", "style": {"position": "top"}},
        ])
        service = self.make_service({"settings": {}, "script": {"scenes": scenes}})
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as workspace:
            root = Path(workspace)
            (root / "cache").mkdir()
            service.ctx["new_project"] = Mock(return_value=("editor", root, {}))
            service.ctx["run_docvideo"] = Mock()
            service._spawn = lambda kind, sid, target, **extra: target("job")
            service.build_story("story", {"width": 960, "height": 540})
            _, _, doc, opts, _, _ = service.ctx["run_docvideo"].call_args.args
            with patch.dict(sys.modules, {"khunicode": SimpleNamespace(normalize=lambda text: text)}):
                blocks = docvideo.txt_scenes(Path(doc))
        self.assertEqual(len(blocks), len(opts["scene_styles"]))
        self.assertEqual(opts["scene_styles"], [{}, {"position": "top"}])
        self.assertEqual([b["title"] for b in blocks], ["One", "Three"])

    def test_story_scene_overrides_and_slide_entrance(self):
        scenes = normalize_scenes([
            {"title": "First", "text": "First paragraph.\n\nSecond paragraph."},
            {"title": "Second", "text": "Second scene.", "style": {"size": None, "position": "top", "anim": "pill"}},
            {"title": "Third", "text": "Third scene."},
        ])
        data = {"settings": {"caption": {"color": "#123456", "size": 80, "position": "middle"}},
                "script": {"scenes": scenes}}
        service = self.make_service(data)
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as workspace:
            root = Path(workspace)
            (root / "cache").mkdir()
            (root / "media").mkdir()
            service.ctx["new_project"] = Mock(return_value=("editor", root, {}))
            service.ctx["run_docvideo"] = Mock()
            service._spawn = lambda kind, sid, target, **extra: target("job")
            service.build_story("story", {"width": 960, "height": 540})
            _, _, doc, opts, _, _ = service.ctx["run_docvideo"].call_args.args
            self.assertEqual(opts["scene_styles"], [{}, scenes[1]["style"], {}])
            opts["scene_styles"][0] = None
            opts["cap_entrance"] = "slide"

            def card(path, width, height, theme):
                path.write_bytes(b"placeholder")
                return path

            def analyze(path, label):
                return {"id": label, "kind": "image" if path.suffix == ".png" else "audio", "duration": 1}

            fonts = {"Kantumruy Pro": {}}
            with patch.object(docvideo, "make_card_background", card), patch.dict(
                sys.modules, {"khunicode": SimpleNamespace(normalize=lambda text: text)}
            ):
                project = docvideo.build_project(
                    doc_path=doc, pdir=root, project={"width": 960, "height": 540, "media": {}},
                    opts=opts, synth=lambda text, chars: (root / "voice.wav", [{"text": "Caption", "start": 0, "end": 1}]),
                    analyze=analyze, fonts=fonts, job={},
                )
        captions = [clip for clip in project["clips"] if clip["track"] == "T1"]
        self.assertEqual([clip["size"] for clip in captions], [40, 30, 40])
        self.assertEqual([clip["capAnim"] for clip in captions], ["karaoke", "pill", "karaoke"])
        self.assertAlmostEqual(captions[1]["y"], 540 * 0.14)
        for clip in captions:
            self.assertEqual(clip["color"], "#123456")
            self.assertEqual(clip["kf"]["y"], [[0, clip["y"] + 30], [0.2, clip["y"]]])
            self.assertNotIn("_slide", clip)
        self.assertEqual(captions[0]["y"], 270)
        self.assertEqual(captions[2]["y"], 270)
        duplicated = service.duplicate_scene("story", 1)["script"]["scenes"]
        self.assertEqual(duplicated[1]["style"], duplicated[2]["style"])
        self.assertIsNot(duplicated[1]["style"], duplicated[2]["style"])

    def test_autoedit_and_dubbing_use_caption_without_adding_entrance(self):
        segments = [{"text": "Caption", "start": 0, "end": 1}]
        caption = {"font": "Installed", "size": 80, "color": "#aabbcc", "position": "middle", "shadow": False}
        for builder in ("assemble_autoedit", "assemble_dubbing"):
            for settings in ({}, {"caption": caption}):
                with self.subTest(builder=builder, settings=settings):
                    data = {"editor_pid": "editor", "media_id": "source", "settings": settings,
                            "transcript": {"segments": segments}, "translation": {"subtitle_segments": segments},
                            "audio": {"dubs": [{"start": 0}]}}
                    project = {"width": 960, "height": 540, "tracks": [], "clips": [],
                               "media": {"source": {"id": "source", "kind": "video", "duration": 1}}}
                    service = self.make_service(data)
                    service.ctx.update(project_dir=Mock(), read_project=Mock(return_value=project),
                                       write_project=Mock(), font_info=lambda: {"Installed": {}})
                    getattr(service, builder)("project", {"caption_style": "box", "keep_original": "low"})
                    clip = next(clip for clip in project["clips"] if clip["type"] == "text")
                    self.assertEqual(clip["kf"], {})
                    self.assertEqual(clip["box"], builder == "assemble_autoedit")
                    if settings:
                        self.assertEqual((clip["font"], clip["size"], clip["color"], clip["y"], clip["shadow"]),
                                         ("Installed", 40, "#aabbcc", 270, False))
                    else:
                        self.assertEqual((clip["font"], clip["size"], clip["color"], clip["y"], clip["shadow"]),
                                         ("Khmer OS Battambang", 30, "#ffffff", 540 * 0.87, True))


if __name__ == "__main__":
    unittest.main()
