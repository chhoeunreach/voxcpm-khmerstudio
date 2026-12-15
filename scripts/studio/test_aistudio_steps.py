import unittest

from aistudio.steps import to_scenes


class ToScenesTests(unittest.TestCase):
    def test_intro_uses_title_and_closing(self):
        steps = [
            {"id": "p1", "kind": "page", "label": "", "role": "", "title": "Home", "url": "https://example.com"},
            {"id": "s1", "kind": "click", "label": "Save", "role": "button", "title": "Home", "url": "https://example.com"},
            {"id": "p2", "kind": "page", "label": "", "role": "", "title": "Done", "url": "https://example.com/done"},
        ]
        scenes = to_scenes(steps, lang="km", title="ការគ្រប់គ្រង")

        self.assertEqual(len(scenes), 3)
        # Intro
        self.assertEqual(scenes[0]["title"], "សេចក្តីណែនាំ")
        self.assertIn("សូមស្វាគមន៍!", scenes[0]["text"])
        self.assertIn("ការគ្រប់គ្រង", scenes[0]["text"])
        self.assertTrue(scenes[0]["text"].endswith("។"))
        self.assertEqual(scenes[0]["step_ids"], ["p1"])
        self.assertEqual(scenes[0]["step"], "p1")
        # Action
        self.assertIn("ជំហានទី ១", scenes[1]["title"])
        self.assertIn("«Save» (រក្សាទុក)", scenes[1]["text"])
        self.assertTrue(scenes[1]["text"].endswith("។"))
        self.assertEqual(scenes[1]["step_ids"], ["s1"])
        # Closing
        self.assertEqual(scenes[2]["title"], "បញ្ចប់")
        self.assertIn("បញ្ចប់", scenes[2]["text"])
        self.assertTrue(scenes[2]["text"].endswith("។"))
        # English always present
        self.assertIn("Welcome!", scenes[0]["en"])
        self.assertIn('click the "save" button.', scenes[1]["en"].lower())
        self.assertIn("finished", scenes[2]["en"].lower())

    def test_intro_falls_back_to_page_title(self):
        steps = [
            {"id": "p1", "kind": "page", "label": "", "role": "", "title": "Dashboard", "url": "https://x.test"},
        ]
        scenes = to_scenes(steps, lang="km", title="")
        self.assertEqual(len(scenes), 1)
        self.assertIn("Dashboard", scenes[0]["text"])
        self.assertIn("Welcome!", scenes[0]["en"])

    def test_click_role_variations_km(self):
        steps = [
            {"id": "p1", "kind": "page", "label": "", "role": "", "title": "T", "url": "u"},
            {"id": "1", "kind": "click", "label": "Customers", "role": "link", "title": "T", "url": "u"},
            {"id": "2", "kind": "click", "label": "Save", "role": "button", "title": "T", "url": "u"},
            {"id": "3", "kind": "click", "label": "Info", "role": "tab", "title": "T", "url": "u"},
            {"id": "4", "kind": "click", "label": "More", "role": "menu", "title": "T", "url": "u"},
            {"id": "5", "kind": "click", "label": "Row", "role": "", "title": "T", "url": "u"},
            {"id": "p2", "kind": "page", "label": "", "role": "", "title": "End", "url": "u2"},
        ]
        scenes = to_scenes(steps, lang="km", title="Demo")
        actions = [s for s in scenes if s["step_ids"][0] not in ("p1", "p2")]
        texts = [s["text"] for s in actions]
        self.assertIn("ចូលទៅម៉ឺនុយ «Customers» (អតិថិជន)។", texts[0])
        self.assertIn("ចុចប៊ូតុង «Save» (រក្សាទុក)។", texts[1])
        self.assertIn("បើកផ្ទាំង «Info»។", texts[2])
        self.assertIn("ចូលទៅម៉ឺនុយ «More»។", texts[3])
        self.assertIn("ចុចលើ «Row»។", texts[4])
        # glossary once: Save should not repeat meaning
        self.assertNotIn("(រក្សាទុក)", texts[0])

    def test_english_mode(self):
        steps = [
            {"id": "p1", "kind": "page", "label": "", "role": "", "title": "Home", "url": "u"},
            {"id": "1", "kind": "click", "label": "Save", "role": "button", "title": "Home", "url": "u"},
            {"id": "2", "kind": "input", "label": "Phone", "role": "textbox", "title": "Home", "url": "u"},
            {"id": "3", "kind": "select", "label": "Country", "role": "combobox", "title": "Home", "url": "u/3"},
            {"id": "4", "kind": "check", "label": "Agree", "role": "checkbox", "title": "Home", "url": "u/4"},
            {"id": "5", "kind": "key", "label": "Enter", "role": "", "title": "Home", "url": "u/5"},
            {"id": "p2", "kind": "page", "label": "", "role": "", "title": "Done", "url": "u2"},
        ]
        scenes = to_scenes(steps, lang="en", title="My Task")
        self.assertEqual(scenes[0]["title"], "Introduction")
        self.assertEqual(scenes[0]["text"], scenes[0]["en"])
        self.assertIn("Welcome!", scenes[0]["text"])
        # action titles numbered
        self.assertTrue(scenes[1]["title"].startswith("Step 1:"))
        self.assertIn('click the "save" button.', scenes[1]["en"].lower())
        self.assertIn('fill in "phone".', scenes[2]["en"].lower())
        self.assertIn('select "country".', scenes[3]["en"].lower())
        self.assertIn('check "agree".', scenes[4]["en"].lower())
        self.assertIn("press enter.", scenes[5]["en"].lower())
        self.assertEqual(scenes[-1]["title"], "Conclusion")

    def test_merge_consecutive_form_fields_same_url(self):
        steps = [
            {"id": "p1", "kind": "page", "label": "", "role": "", "title": "Form", "url": "https://a.test"},
            {"id": "1", "kind": "input", "label": "Name", "role": "textbox", "title": "Form", "url": "https://a.test"},
            {"id": "2", "kind": "input", "label": "Phone", "role": "textbox", "title": "Form", "url": "https://a.test"},
            {"id": "3", "kind": "input", "label": "Address", "role": "textbox", "title": "Form", "url": "https://a.test"},
            {"id": "4", "kind": "click", "label": "Save", "role": "button", "title": "Form", "url": "https://a.test"},
        ]
        scenes = to_scenes(steps, lang="km", title="Demo")
        # intro + merged form + click
        self.assertEqual(len(scenes), 3)
        merged = scenes[1]
        self.assertEqual(merged["step_ids"], ["1", "2", "3"])
        self.assertEqual(merged["step"], "3")  # last
        self.assertIn("«Name» (ឈ្មោះ)", merged["text"])
        self.assertIn("«Phone» (ទូរស័ព្ទ)", merged["text"])
        self.assertIn("«Address» (អាសយដ្ឋាន)", merged["text"])
        self.assertIn(" និង ", merged["text"])
        # English
        self.assertIn('"Name"', merged["en"])
        self.assertIn('"Phone"', merged["en"])
        self.assertIn('"Address"', merged["en"])
        self.assertIn(" and ", merged["en"])

    def test_merge_max_four(self):
        steps = [
            {"id": str(i), "kind": "input", "label": f"F{i}", "role": "textbox", "title": "T", "url": "u"}
            for i in range(1, 6)
        ]
        scenes = to_scenes(steps, lang="en", title="T")
        self.assertEqual(len(scenes), 2)
        self.assertEqual(scenes[0]["step_ids"], ["1", "2", "3", "4"])
        self.assertEqual(scenes[0]["step"], "4")
        self.assertEqual(scenes[1]["step_ids"], ["5"])
        self.assertEqual(scenes[1]["step"], "5")

    def test_no_merge_different_url_or_clicks(self):
        steps = [
            {"id": "1", "kind": "input", "label": "A", "role": "textbox", "title": "T", "url": "u1"},
            {"id": "2", "kind": "input", "label": "B", "role": "textbox", "title": "T", "url": "u2"},
            {"id": "3", "kind": "click", "label": "Save", "role": "button", "title": "T", "url": "u2"},
            {"id": "4", "kind": "click", "label": "OK", "role": "button", "title": "T", "url": "u2"},
        ]
        scenes = to_scenes(steps, lang="en", title="T")
        self.assertEqual(len(scenes), 4)
        self.assertEqual([s["step"] for s in scenes], ["1", "2", "3", "4"])

    def test_empty_label_generic(self):
        steps = [
            {"id": "1", "kind": "click", "label": "", "role": "button", "title": "T", "url": "u"},
            {"id": "2", "kind": "click", "label": "", "role": "link", "title": "T", "url": "u"},
            {"id": "3", "kind": "input", "label": "", "role": "textbox", "title": "T", "url": "u3"},
            {"id": "4", "kind": "select", "label": "", "role": "combobox", "title": "T", "url": "u4"},
            {"id": "5", "kind": "check", "label": "", "role": "checkbox", "title": "T", "url": "u5"},
            {"id": "6", "kind": "key", "label": "", "role": "", "title": "T", "url": "u"},
        ]
        scenes = to_scenes(steps, lang="km", title="T")
        texts = [s["text"] for s in scenes]
        self.assertIn("ចុចលើប៊ូតុងដែលបានគូសប្រអប់ក្រហម។", texts[0])
        self.assertIn("ចូលទៅម៉ឺនុយដែលបានគូសប្រអប់ក្រហម។", texts[1])
        self.assertIn("បំពេញវាលដែលបានគូសប្រអប់ក្រហម។", texts[2])
        self.assertIn("ជ្រើសរើសជម្រើសនៅក្នុងវាលដែលបានគូសប្រអប់ក្រហម។", texts[3])
        self.assertIn("ធីកប្រអប់ដែលបានគូសប្រអប់ក្រហម។", texts[4])
        self.assertIn("ចុចគ្រាប់ចុចដែលបានបង្ហាញ។", texts[5])
        # English equivalents present
        self.assertIn("click the button outlined in red.", scenes[0]["en"].lower())
        self.assertIn("open the menu item outlined in red.", scenes[1]["en"].lower())

    def test_label_sanitization(self):
        steps = [
            {"id": "1", "kind": "click", "label": "  Save «now»  \n https://evil.test  a@b.com  ", "role": "button", "title": "T", "url": "u"},
        ]
        scenes = to_scenes(steps, lang="en", title="T")
        # label should be cleaned
        self.assertNotIn("https://", scenes[0]["en"])
        self.assertNotIn("a@b.com", scenes[0]["en"])
        self.assertNotIn("«", scenes[0]["en"])
        self.assertNotIn("»", scenes[0]["en"])
        self.assertIn("Save now", scenes[0]["en"])

    def test_label_cut_at_word_end(self):
        long_label = "This is a very long label that should be cut at a word boundary somewhere before sixty chars total"
        steps = [
            {"id": "1", "kind": "click", "label": long_label, "role": "button", "title": "T", "url": "u"},
        ]
        scenes = to_scenes(steps, lang="en", title="T")
        # Extract label from title (after ": ")
        title_label = scenes[0]["title"].split(": ", 1)[1]
        self.assertLessEqual(len(title_label), 60)
        # should not end mid-word (rough check: no trailing partial word from original split)
        self.assertFalse(title_label.endswith(" "))

    def test_connectors_vary_and_no_repeat(self):
        steps = [
            {"id": str(i), "kind": "click", "label": f"B{i}", "role": "button", "title": "T", "url": "u"}
            for i in range(5)
        ]
        scenes = to_scenes(steps, lang="km", title="T")
        texts = [s["text"] for s in scenes]
        # all should start with a connector
        connectors = ["ដំបូង, ", "បន្ទាប់មក, ", "រួច, ", "ចុងក្រោយ, "]
        found = []
        for t in texts:
            match = None
            for c in connectors:
                if t.startswith(c):
                    match = c
                    break
            self.assertIsNotNone(match, f"no connector in: {t}")
            found.append(match)
        # no adjacent repeats
        for a, b in zip(found, found[1:]):
            self.assertNotEqual(a, b)
        # last is final
        self.assertEqual(found[-1], "ចុងក្រោយ, ")
        # not all the same
        self.assertGreater(len(set(found)), 1)

    def test_english_connectors_vary(self):
        steps = [
            {"id": str(i), "kind": "click", "label": f"B{i}", "role": "button", "title": "T", "url": "u"}
            for i in range(4)
        ]
        scenes = to_scenes(steps, lang="en", title="T")
        texts = [s["text"] for s in scenes]
        connectors = ["First, ", "Next, ", "Then, ", "Finally, "]
        found = []
        for t in texts:
            match = None
            for c in connectors:
                if t.startswith(c):
                    match = c
                    break
            self.assertIsNotNone(match, f"no connector in: {t}")
            found.append(match)
        for a, b in zip(found, found[1:]):
            self.assertNotEqual(a, b)
        self.assertEqual(found[-1], "Finally, ")

    def test_glossary_once_across_scenes(self):
        steps = [
            {"id": "1", "kind": "click", "label": "Save", "role": "button", "title": "T", "url": "u"},
            {"id": "2", "kind": "click", "label": "Save", "role": "button", "title": "T", "url": "u"},
        ]
        scenes = to_scenes(steps, lang="km", title="T")
        self.assertIn("(រក្សាទុក)", scenes[0]["text"])
        self.assertNotIn("(រក្សាទុក)", scenes[1]["text"])

    def test_action_title_numbering_skips_page_scenes(self):
        steps = [
            {"id": "p1", "kind": "page", "label": "", "role": "", "title": "Home", "url": "u"},
            {"id": "1", "kind": "click", "label": "Save", "role": "button", "title": "Home", "url": "u"},
            {"id": "p2", "kind": "page", "label": "", "role": "", "title": "Next", "url": "u2"},
        ]
        scenes = to_scenes(steps, lang="km", title="Demo")
        self.assertEqual(scenes[0]["title"], "សេចក្តីណែនាំ")
        self.assertTrue(scenes[1]["title"].startswith("ជំហានទី ១"))
        self.assertEqual(scenes[2]["title"], "បញ្ចប់")

    def test_no_blank_lines(self):
        steps = [
            {"id": "1", "kind": "click", "label": "Save\nNow", "role": "button", "title": "T", "url": "u"},
        ]
        scenes = to_scenes(steps, lang="km", title="T")
        for key in ("title", "text", "en", "visual"):
            self.assertNotIn("\n", scenes[0][key])
            self.assertNotIn("\r", scenes[0][key])

    def test_key_step(self):
        steps = [
            {"id": "1", "kind": "key", "label": "Enter", "role": "", "title": "T", "url": "u"},
        ]
        scenes = to_scenes(steps, lang="km", title="T")
        self.assertIn("ចុចគ្រាប់ចុច Enter។", scenes[0]["text"])
        self.assertIn("press Enter.", scenes[0]["en"])

    def test_empty_steps(self):
        self.assertEqual(to_scenes([], lang="km", title="X"), [])

    def test_visual_short_english(self):
        steps = [
            {"id": "1", "kind": "click", "label": "Save", "role": "button", "title": "T", "url": "u"},
        ]
        scenes = to_scenes(steps, lang="en", title="T")
        self.assertEqual(scenes[0]["visual"], "Click button: Save")

    def test_scene_title_max_70(self):
        long = "A" * 200
        steps = [
            {"id": "1", "kind": "click", "label": long, "role": "button", "title": "T", "url": "u"},
        ]
        scenes = to_scenes(steps, lang="en", title="T")
        self.assertLessEqual(len(scenes[0]["title"]), 70)
        self.assertNotIn("\n", scenes[0]["title"])


if __name__ == "__main__":
    unittest.main()
