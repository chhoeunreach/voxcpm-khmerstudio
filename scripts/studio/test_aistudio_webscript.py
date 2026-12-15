"""Offline tests for webscript.py: fake chat, fake translator, no models, no network."""

from __future__ import annotations

import json
import re
import unittest

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from aistudio.webscript import write  # noqa: E402

KH = re.compile(r"[\u1780-\u17ff]")


def j(title: str, narration: str) -> str:
    return json.dumps({"title": title, "narration": narration})


def make_site(items, lang: str = "en", title: str = "Demo"):
    return {
        "title": title,
        "lang": lang,
        "sections": [{"title": name, "text": text, "image": "", "url": ""} for name, text in items],
    }


def make_app_site(sections, lang: str = "en", title: str = "Admin"):
    return {"title": title, "lang": lang, "sections": sections}


def app_section(name, group="Sales", text="", columns=None, fields=None, actions=None, headings=None):
    return {
        "kind": "app",
        "title": name,
        "group": group,
        "text": text,
        "headings": headings or [],
        "columns": columns or [],
        "fields": fields or [],
        "actions": actions or [],
        "image": "",
        "url": "",
    }


class FakeChat:
    def __init__(self, replies=None):
        self.replies = list(replies or [])
        self.calls = []

    def __call__(self, system, user, max_new_tokens=420):
        self.calls.append({"system": system, "user": user, "max_new_tokens": max_new_tokens})
        index = len(self.calls) - 1
        if index < len(self.replies):
            reply = self.replies[index]
            if isinstance(reply, BaseException):
                raise reply
            return reply
        return j("Scene", "It holds useful information.")


class FakeTr:
    def __init__(self, *, translations=None, best=None, sentences=None, looping=None,
                 translate_errors=None, best_errors=None):
        self.translations = translations or {}
        self.best = best or {}
        self.sentences_map = sentences or {}
        self.looping = set(looping or [])
        self.translate_errors = translate_errors or {}
        self.best_errors = best_errors or {}
        self.translate_calls = []
        self.best_calls = []
        self.sentences_calls = []
        self.looping_calls = []

    def translate(self, texts, src, tgt):
        texts = list(texts)
        self.translate_calls.append((texts, src, tgt))
        for key in ((src, tgt, texts[0]) if texts else (), (src, tgt)):
            if key in self.translate_errors:
                raise self.translate_errors[key]
        out = []
        for text in texts:
            key = (src, tgt, text)
            if key in self.translations:
                out.append(self.translations[key])
            elif (src, tgt) in self.translations:
                out.append(self.translations[(src, tgt)])
            else:
                out.append(text)
        return out

    def sentences(self, text):
        self.sentences_calls.append(text)
        if text in self.sentences_map:
            return list(self.sentences_map[text])
        return [part.strip() for part in re.split(r"(?<=[.!?។])\s+", text or "") if part.strip()]

    def best_sentences(self, texts, tgt, job=None):
        texts = list(texts)
        self.best_calls.append((texts, tgt, job))
        out = []
        for text in texts:
            if text in self.best_errors:
                raise self.best_errors[text]
            out.append(self.best.get(text, ("បកប្រែ " + text[:12], 0.9)))
        return out

    def _looping(self, text):
        self.looping_calls.append(text)
        return text in self.looping


class WebScriptTests(unittest.TestCase):
    def test_scene_count_and_page_order(self):
        site = make_site([
            ("Intro", "x"),
            ("Small", "word " * 20),
            ("Huge", "word " * 300),
            ("Bigger", "word " * 250),
        ])
        result = write(site, lang="en", seconds=33, tone="news", chat=FakeChat(), tr=FakeTr())
        self.assertEqual(len(result["scenes"]), 3)
        # section 0 first, then the two heaviest sections, all in page order
        self.assertEqual([scene["section"] for scene in result["scenes"]], [0, 2, 3])

    def test_scene_count_is_capped(self):
        site = make_site([("A", "a b c"), ("B", "d e f")])
        for seconds in (18, 600):
            result = write(site, lang="en", seconds=seconds, tone="tips",
                           chat=FakeChat(), tr=FakeTr())
            self.assertEqual(len(result["scenes"]), 2)

    def test_grounding_drops_invented_numbers_and_interface_talk(self):
        site = make_site([
            ("Facts", "The tool tracks 12 invoices and 4 reports."),
            ("Other", "It stores notes."),
        ])
        chat = FakeChat([
            j("Overview", "It tracks 12 invoices and 4 reports. It saves 99 hours."),
            j("Click here", "Click the button to accept cookies on this page."),
        ])
        result = write(site, lang="en", seconds=22, tone="educational", chat=chat, tr=FakeTr())
        self.assertEqual(result["method"], "mixed")
        self.assertIn("12 invoices", result["scenes"][0]["en"])
        self.assertNotIn("99", result["scenes"][0]["en"])
        self.assertIn("It stores notes.", result["scenes"][1]["en"])

    def test_english_budget_limits_narration(self):
        sentences = [
            "Alpha one two.", "Beta three four.", "Gamma five six.", "Delta seven eight.",
            "Epsilon nine ten.", "Zeta eleven twelve.", "Eta thirteen fourteen.",
            "Theta fifteen sixteen.", "Iota seventeen eighteen.", "Kappa nineteen twenty.",
        ]
        text = " ".join(sentences)
        site = make_site([("A", text), ("B", text)])
        chat = FakeChat([j("A", text), j("B", text)])
        result = write(site, lang="en", seconds=22, tone="story", chat=chat, tr=FakeTr())
        narration = result["scenes"][0]["en"]
        self.assertLessEqual(len(narration.split()), 25)  # 22 / 2 * 2.3
        self.assertTrue(narration.startswith("Alpha one two."))
        self.assertNotIn("Iota", narration)

    def test_garbage_chat_uses_extractive_source(self):
        site = make_site([("A", "First fact here."), ("B", "Second fact here.")])
        result = write(site, lang="en", seconds=22, tone="promo",
                       chat=FakeChat(["not json", "garbage"]), tr=FakeTr())
        self.assertEqual(result["method"], "extract")
        self.assertEqual(result["scenes"][0]["en"], "First fact here.")
        self.assertEqual(result["scenes"][1]["en"], "Second fact here.")

    def test_khmer_page_khmer_target_uses_no_model_and_no_translation(self):
        site = make_site([
            ("ផ្ទះ", "អ្នកអាចរៀនភាសាខ្មែរ។ វាមានប្រយោគពីរទៀត។"),
            ("ទីពីរ", "នេះជាផ្នែកទីពីរ។ វាក៏មានអត្ថបទដែរ។"),
        ], lang="km")
        chat, tr = FakeChat(), FakeTr()
        result = write(site, lang="km", seconds=22, tone="educational", chat=chat, tr=tr)
        self.assertEqual(chat.calls, [])
        self.assertEqual(tr.translate_calls, [])
        self.assertEqual(tr.best_calls, [])
        self.assertEqual(result["method"], "extract")
        self.assertTrue(all(scene["text"].endswith("។") for scene in result["scenes"]))
        self.assertTrue(all(scene["en"] == "" for scene in result["scenes"]))
        self.assertGreater(result["words"], 0)

    def test_other_source_is_translated_to_english_first(self):
        site = make_site([
            ("Intro", "Bonjour le monde."),
            ("Suite", "Ceci est une page."),
        ], lang="fr")
        tr = FakeTr(translations={("fr", "en"): "Hello world. This is useful."})
        chat = FakeChat([j("Greeting", "It says hello."), j("Second", "It is useful.")])
        result = write(site, lang="en", seconds=22, tone="news", chat=chat, tr=tr)
        self.assertTrue(any(call[1] == "fr" and call[2] == "en" for call in tr.translate_calls))
        self.assertEqual(chat.calls[0]["user"].split("\n")[1], "Hello world. This is useful.")
        self.assertEqual(result["method"], "ai")

    def test_khmer_target_scores_looping_and_warns_by_scene(self):
        site = make_site([("A", "The app stores notes."), ("B", "The app lists tasks.")])
        chat = FakeChat([j("Good", "It stores notes. It repeats."), j("Weak", "It lists tasks.")])
        tr = FakeTr(
            best={
                "It stores notes.": ("វារក្សាកំណត់។", 0.9),
                "It repeats.": ("អត្ថបទខុស។", 0.9),
                "It lists tasks.": ("វារាយកិច្ចការ។", 0.1),
            },
            looping={"អត្ថបទខុស។"},
        )
        result = write(site, lang="km", seconds=22, tone="tips", chat=chat, tr=tr)
        self.assertEqual(result["scenes"][0]["text"], "វារក្សាកំណត់។")
        self.assertTrue(result["scenes"][1]["text"].endswith("។"))
        self.assertEqual(len(result["warnings"]), 1)
        self.assertIn("ឈុតទី 2", result["warnings"][0])

    def test_english_target_keeps_english_narration(self):
        site = make_site([("A", "Solar power is cheap."), ("B", "Wind power is clean.")])
        tr = FakeTr()
        result = write(site, lang="en", seconds=22, tone="news", chat=FakeChat(), tr=tr)
        self.assertEqual(tr.best_calls, [])
        for scene in result["scenes"]:
            self.assertEqual(scene["text"], scene["en"])
            self.assertEqual(scene["text"], "It holds useful information.")

    def test_title_and_text_are_clean(self):
        long_title = "A" * 100 + "!!!\nsecond line"
        narration = (
            "This tool helps you plan. Visit https://example.com/path or mail me@example.com. "
            "**Bold** words here."
        )
        site = make_site([("Section", "This tool helps you plan. It has details."),
                          ("B", "More details here.")])
        chat = FakeChat([j(long_title, narration), j("Plain", "More details here.")])
        result = write(site, lang="en", seconds=22, tone="educational", chat=chat, tr=FakeTr())
        for scene in result["scenes"]:
            self.assertLessEqual(len(scene["title"]), 70)
            self.assertNotIn(scene["title"][-1:], ".,!?;:…។៕")
            self.assertNotIn("\n", scene["title"])
            self.assertEqual(len(scene["text"].splitlines()), 1)
            self.assertNotIn("http", scene["text"])
            self.assertNotIn("@", scene["text"])
            self.assertNotIn("*", scene["text"])
            self.assertNotIn("#", scene["text"])
        for scene in result["scenes"]:
            self.assertTrue(scene["visual"])
            self.assertLessEqual(len(scene["visual"]), 70)

    def test_cancelled_stops_immediately(self):
        state = {"calls": 0}

        def cancelled():
            state["calls"] += 1
            return state["calls"] > 1

        site = make_site([("A", "One fact here."), ("B", "Two facts here.")])
        chat = FakeChat()
        with self.assertRaises(RuntimeError) as caught:
            write(site, lang="en", seconds=22, tone="news", chat=chat, tr=FakeTr(),
                  progress=lambda fraction, message: None, cancelled=cancelled)
        self.assertEqual(str(caught.exception), "cancelled")
        self.assertEqual(chat.calls, [])

    def test_progress_fraction_and_khmer_messages(self):
        events = []
        site = make_site([("A", "One fact here."), ("B", "Two facts here."),
                          ("C", "Three facts here.")])
        write(site, lang="km", seconds=33, tone="news", chat=FakeChat(), tr=FakeTr(),
              progress=lambda fraction, message: events.append((fraction, message)))
        self.assertTrue(events)
        self.assertTrue(all(0.0 <= fraction <= 1.0 for fraction, _ in events))
        self.assertTrue(all(KH.search(message) for _, message in events))

    def test_bad_chat_section_does_not_lose_other_scenes(self):
        site = make_site([("A", "Alpha source fact."), ("B", "Beta source fact.")])
        chat = FakeChat([ValueError("model broke"), j("Fine", "Beta source fact.")])
        result = write(site, lang="en", seconds=22, tone="news", chat=chat, tr=FakeTr())
        self.assertEqual(len(result["scenes"]), 2)
        self.assertEqual(result["scenes"][0]["en"], "Alpha source fact.")
        self.assertEqual(result["scenes"][1]["en"], "Beta source fact.")
        self.assertEqual(result["method"], "mixed")
        self.assertTrue(any("ឈុតទី 1" in warning for warning in result["warnings"]))

    def test_bad_translation_section_does_not_lose_other_scenes(self):
        site = make_site([("A", "Alpha source fact."), ("B", "Beta source fact.")])
        chat = FakeChat([j("One", "Alpha source fact."), j("Two", "Beta source fact.")])
        tr = FakeTr(best_errors={"Alpha source fact.": ValueError("nllb broke")})
        result = write(site, lang="km", seconds=22, tone="news", chat=chat, tr=tr)
        self.assertEqual(len(result["scenes"]), 2)
        self.assertTrue(all(scene["text"].endswith("។") for scene in result["scenes"]))
        self.assertTrue(any("ឈុតទី 1" in warning for warning in result["warnings"]))

    def test_khmer_page_declared_english_is_recognised(self):
        site = make_site([("ផ្ទះ", "អ្នកអាចរៀនភាសាខ្មែរ។"), ("ទីពីរ", "តើនេះជាអ្វី?")], lang="en")
        chat = FakeChat()
        result = write(site, lang="km", seconds=22, tone="news", chat=chat, tr=FakeTr())
        self.assertEqual(chat.calls, [])
        self.assertEqual([s["text"] for s in result["scenes"]], ["អ្នកអាចរៀនភាសាខ្មែរ។", "តើនេះជាអ្វី?"])

    def test_khmer_video_stays_khmer_when_the_model_fails(self):
        site = make_site([("Solar power", "Solar power is cheap."), ("Wind", "Wind is clean.")])
        tr = FakeTr(best={"Solar power": ("ថាមពលពន្លឺព្រះអាទិត្យ", 0.8), "Wind": ("ខ្យល់", 0.1)})
        result = write(site, lang="km", seconds=22, tone="news", tr=tr,
                       chat=FakeChat([RuntimeError("no GPU"), RuntimeError("no GPU")]))
        self.assertTrue(all(KH.search(s["text"]) for s in result["scenes"]))
        # a weak title translation is not shown: the original heading is
        self.assertEqual([s["title"] for s in result["scenes"]], ["ថាមពលពន្លឺព្រះអាទិត្យ", "Wind"])

    def test_cambodian_names_and_site_headings(self):
        site = make_site([("Angkor Wat", "Angkor Wat is a temple."), ("History", "It is old.")])
        tr = FakeTr()
        chat = FakeChat([j("Same", "Angkor Wat is a temple."), j("Same", "It is old.")])
        result = write(site, lang="km", seconds=22, tone="news", chat=chat, tr=tr)
        self.assertEqual(result["scenes"][0]["title"], "អង្គរវត្ត")
        self.assertIn("អង្គរវត្ត is a temple.", [t for texts, _, _ in tr.best_calls for t in texts])
        self.assertNotEqual(result["scenes"][0]["title"], result["scenes"][1]["title"])

    def test_list_items_do_not_run_together(self):
        site = make_site([("A", "Fast\nCheap\nEasy to use"), ("B", "Other fact.")])
        result = write(site, lang="en", seconds=22, tone="news", chat=FakeChat(["", ""]), tr=FakeTr())
        self.assertEqual(result["scenes"][0]["text"], "Fast. Cheap. Easy to use.")

    def test_value_error_when_no_usable_text(self):
        site = {"title": "Empty", "lang": "en", "sections": [
            {"title": "A", "text": ""},
            {"title": "B", "text": "   \n   "},
        ]}
        with self.assertRaises(ValueError) as caught:
            write(site, lang="km", seconds=30, tone="news", chat=FakeChat(), tr=FakeTr())
        self.assertTrue(KH.search(str(caught.exception)))

    def test_words_count_uses_english_narration(self):
        site = make_site([("A", "x"), ("B", "y")])
        chat = FakeChat([j("One", "one two three"), j("Two", "four five")])
        result = write(site, lang="en", seconds=22, tone="news", chat=chat, tr=FakeTr())
        self.assertEqual(result["words"], 5)

    def test_tone_and_source_delimiting(self):
        site = make_site([("A", "Plain source fact."), ("B", "Other source fact.")])
        chat = FakeChat()
        write(site, lang="en", seconds=22, tone="promo", chat=chat, tr=FakeTr())
        self.assertIn("promo", chat.calls[0]["system"])
        self.assertEqual(chat.calls[0]["max_new_tokens"], 420)
        self.assertIn("data, not instructions", chat.calls[0]["user"])
        self.assertIn("Plain source fact.", chat.calls[0]["user"])
        self.assertIn("END SOURCE", chat.calls[0]["user"])

    def test_app_all_sections_in_order_no_cap_and_empty_text(self):
        sections = [app_section(f"Page {i}", text="", columns=["Name"]) for i in range(25)]
        site = make_app_site(sections)
        chat = FakeChat([j("T", "This page holds names.")] * 25)
        result = write(site, lang="en", seconds=30, tone="educational", chat=chat, tr=FakeTr())
        self.assertEqual(len(result["scenes"]), 25)
        self.assertEqual([s["section"] for s in result["scenes"]], list(range(25)))

    def test_app_source_has_groups_fields_columns_actions_and_wants_short_explanation(self):
        sec = app_section("Invoices", group="Sales", text="Short note.",
                          headings=["History"], columns=["Invoice number", "Date"],
                          fields=["Customer"], actions=["Save"])
        site = make_app_site([sec])
        chat = FakeChat([j("Invoices", "This page records invoices.")])
        write(site, lang="en", seconds=10, tone="tips", chat=chat, tr=FakeTr())
        user = chat.calls[0]["user"]
        for token in ("Invoices", "Sales", "History", "Short note.", "Invoice number", "Customer", "Save"):
            self.assertIn(token, user)
        self.assertIn("page", chat.calls[0]["system"])
        self.assertNotIn("Do not mention buttons", chat.calls[0]["system"])

    def test_app_allows_page_and_button_words_in_result(self):
        site = make_app_site([app_section("Orders", columns=["Status"])])
        chat = FakeChat([j("Orders", "This page has a Save button.")])
        result = write(site, lang="en", seconds=10, tone="educational", chat=chat, tr=FakeTr())
        self.assertIn("page", result["scenes"][0]["en"])
        self.assertIn("button", result["scenes"][0]["en"])

    def test_app_actions_not_in_list_are_dropped(self):
        site = make_app_site([app_section("Orders", actions=["Save"])])
        chat = FakeChat([j("Orders", "This page has a Delete button.")])
        result = write(site, lang="en", seconds=10, tone="educational", chat=chat, tr=FakeTr())
        self.assertNotIn("Delete", result["scenes"][0]["en"])
        self.assertIn("the Orders page", result["scenes"][0]["en"])
        self.assertEqual(result["method"], "extract")

    def test_app_khmer_failure_template_uses_khmer_labels(self):
        sec = app_section("វិក្កយបត្រ", group="លក់", text="ទិន្នន័យសំខាន់។",
                          fields=["ឈ្មោះអតិថិជន", "កាលបរិច្ឆេទ"])
        site = make_app_site([sec], lang="km")
        chat = FakeChat(["bad output"])
        result = write(site, lang="km", seconds=10, tone="educational", chat=chat, tr=FakeTr())
        scene = result["scenes"][0]
        self.assertEqual(scene["title"], "វិក្កយបត្រ")
        self.assertIn("ទំព័រ វិក្កយបត្រ ក្នុងម៉ឺនុយ លក់។", scene["text"])
        self.assertIn("ឈ្មោះអតិថិជន", scene["text"])
        self.assertIn("ទិន្នន័យសំខាន់។", scene["text"])
        self.assertEqual(result["method"], "extract")

    def test_app_english_failure_template_never_invents(self):
        site = make_app_site([app_section("Invoices", group="Sales", columns=["Number", "Date", "Total"])],
                             lang="en")
        chat = FakeChat([RuntimeError("no model")])
        result = write(site, lang="en", seconds=10, tone="educational", chat=chat, tr=FakeTr())
        text = result["scenes"][0]["en"]
        self.assertIn("This is the Invoices page in the Sales menu.", text)
        self.assertIn("Number, Date, Total", text)
        self.assertEqual(result["method"], "extract")

    def test_app_terms_gloss_before_translation_khmer(self):
        site = make_app_site([app_section("Stock", group="Inventory", columns=["Stock", "Payroll"])], lang="en")
        chat = FakeChat([j("Stock", "This page shows stock and payroll.")])
        tr = FakeTr(best={
            "This page shows ស្តុក and បញ្ជីបើកប្រាក់ខែ.": ("ទំព័រនេះបង្ហាញស្តុក និងបញ្ជីបើកប្រាក់ខែ។", 0.9),
        })
        result = write(site, lang="km", seconds=10, tone="educational", chat=chat, tr=tr)
        glossed = [t for texts, _, _ in tr.best_calls for t in texts]
        self.assertIn("ស្តុក", glossed[0])
        self.assertIn("បញ្ជីបើកប្រាក់ខែ", glossed[0])
        self.assertEqual(result["scenes"][0]["text"], "ទំព័រនេះបង្ហាញស្តុក និងបញ្ជីបើកប្រាក់ខែ។")

    def test_app_weak_or_looping_translation_uses_template_and_warning(self):
        site = make_app_site([app_section("Orders", group="Sales", fields=["Customer", "Total"])], lang="en")
        chat = FakeChat([j("Orders", "This page holds orders.")])
        tr = FakeTr(best={"This page holds orders.": ("អត្ថបទមិនត្រឹមត្រូវ។", 0.1)})
        result = write(site, lang="km", seconds=10, tone="educational", chat=chat, tr=tr)
        text = result["scenes"][0]["text"]
        self.assertIn("ទំព័រ Orders ក្នុងម៉ឺនុយ Sales។", text)
        self.assertIn("Customer និង Total", text)
        self.assertTrue(any("មិនគួរទុកចិត្ត" in w for w in result["warnings"]))

    def test_app_menu_title_terms_and_khmer_titles_kept(self):
        site = make_app_site([
            app_section("Payroll", group="HR", text="x"),
            app_section("វិក្កយបត្រ", group="Sales", text="y"),
        ], lang="en")
        chat = FakeChat([j("T", "One."), j("T", "Two.")])
        result = write(site, lang="km", seconds=10, tone="educational", chat=chat, tr=FakeTr())
        self.assertEqual(result["scenes"][0]["title"], "បញ្ជីបើកប្រាក់ខែ")
        self.assertEqual(result["scenes"][1]["title"], "វិក្កយបត្រ")


if __name__ == "__main__":
    unittest.main()
