"""Tests for native Khmer speech normalization (international words + grammar cleanup).

Run:  python test_khmer_norm.py      (from scripts/, or with scripts/ on PYTHONPATH)
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import khmer_norm as N
import khprosody as K
import lexicon


def test_known_foreign_words():
    assert N.prepare("ខ្ញុំលេង Facebook") == "ខ្ញុំលេង ហ្វេសប៊ុក"
    assert N.prepare("ប្រើ TikTok និង WiFi") == "ប្រើ ធីកតុក និង វៃហ្វាយ"
    assert N.prepare("ទិញ iPhone") == "ទិញ អាយហ្វូន"


def test_case_insensitive():
    assert N.prepare("ចុច download") == "ចុច ដាវឡូដ"
    assert N.prepare("ចុច DOWNLOAD") == "ចុច ដាវឡូដ"


def test_acronyms_are_spelled():
    assert N.prepare("ពាក្យ SEO") == "ពាក្យ អេសអ៊ីអូ"
    assert N.prepare("ក្រុមហ៊ុន CEO") == "ក្រុមហ៊ុន ស៊ីអ៊ីអូ"


def test_fallback_keeps_khmer_sounds():
    # not in the library: still becomes Khmer script, never English letters
    got = N.prepare("ខ្ញុំចូល Lazada")
    assert got == "ខ្ញុំចូល ឡាហ្សាដា", got


def test_pure_english_untouched():
    text = "This is an English sentence only, do not change it."
    assert N.prepare(text) == text


def test_urls_emails_files_units_untouched():
    assert "https://facebook.com" in N.prepare("មើល https://facebook.com ផង")
    # ? and , inside a link must survive the punctuation cleanup and the foreign-word pass
    link = "https://x.com/a?b=1&c=2"
    assert link in N.prepare(f"មើល {link} ផង")
    assert "admin@example.com" in N.prepare("ទំនាក់ទំនង admin@example.com បាន")
    assert "report_2026.pdf" in N.prepare("ឯកសារ report_2026.pdf នៅទីនេះ")
    assert "5km" in N.prepare("ដើរ 5km")
    assert "10kg" in N.prepare("ទម្ងន់ 10kg")
    assert "5G" not in N.prepare("មាន 5G")  # 5G is a name, not a unit after a number
    assert "ហ្វាយជី" in N.prepare("មាន 5G")


def test_grammar_fixes():
    assert N.prepare("សំរាប់អ្នក") == "សម្រាប់អ្នក"
    assert N.prepare("អោយខ្ញុំ") == "ឱ្យខ្ញុំ"
    assert N.prepare("ថ្ងែនេះ") == "ថ្ងៃនេះ"
    assert N.prepare("ស្រលាញ់") == "ស្រឡាញ់"


def test_spacing_and_zero_width():
    assert N.prepare("សួស្តី !ខ្ញុំ") == "សួស្តី! ខ្ញុំ"
    assert N.prepare("សួស្តី\u200bពិភពលោក") == "សួស្តីពិភពលោក"


def test_thousands_separator_kept():
    assert N.prepare("តម្លៃ 10,000 រៀល") == "តម្លៃ 10,000 រៀល"


def test_units_are_read_khmer():
    text = "ទិញ 5kg អង្ករ 2m និង 512MB និង 3GHz និង 10ml"
    said = "".join(K.speakable(u["text"], u["brk"], lexicon.apply) for u in K.plan(text, 160))
    for word in ("គីឡូក្រាម", "ម៉ែត្រ", "មេកាបៃ", "ជីហឺត", "មីលីលីត្រ"):
        assert word in said, (word, said)


def test_lexicon_integration_and_hits():
    hits: list[dict[str, str]] = []
    got = lexicon.apply("សំរាប់អ្នកប្រើ Facebook", hits)
    assert got == "សម្រាប់អ្នកប្រើ ហ្វេសប៊ុក", got
    notes = {h.get("note") for h in hits}
    assert "grammar" in notes and "international" in notes, hits


def test_prosody_reads_native_khmer():
    text = "ថ្ងៃនេះខ្ញុំលេង Facebook និង TikTok ជាមួយ WiFi។"
    units = K.plan(text, 160)
    said = "".join(K.speakable(u["text"], u["brk"], lexicon.apply) for u in units)
    assert not any("A" <= c <= "Z" or "a" <= c <= "z" for c in said), said
    assert "ហ្វេសប៊ុក" in said and "ធីកតុក" in said


def test_empty():
    assert N.prepare("") == ""
    assert lexicon.apply("") == ""


if __name__ == "__main__":
    total = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok  ", name)
            total += 1
    print(f"\n{total} tests passed")
