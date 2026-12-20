"""Tests for language-aware reading (langmix): script detection + reading policy per mode.

Run:  python test_langmix.py      (from scripts/, or with scripts/ on PYTHONPATH)
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

import langmix
import khmer_norm as N
import khprosody as K
import lexicon
from khmer_tts import synthesize_text

MIXED = "ខ្ញុំលេង Facebook និង TikTok ជាមួយ WiFi"


# ------------------------------------------------------------------ detection
def test_script_detection():
    info = langmix.analyze(MIXED)
    assert info["chars"].get("km", 0) > 0
    assert info["chars"].get("en", 0) > 0  # Latin loanwords default to "en"
    assert info["mixed"]
    assert info["dominant"] == "km"


def test_other_scripts_detected():
    info = langmix.analyze("สวัสดี 你好 مرحبا")
    assert info["chars"].get("th", 0) > 0
    assert info["chars"].get("zh", 0) > 0
    assert info["chars"].get("ar", 0) > 0


def test_vietnamese_named():
    assert langmix.latin_lang("Xin chào các bạn") == "vi"


def test_runs_tile_without_overlap():
    text = "Hello ខ្មែរ world"
    rs = langmix.runs(text)
    assert all(s < e for _, s, e in rs)
    assert all(rs[i][1] >= rs[i - 1][1] for i in range(1, len(rs)))  # ordered
    # every strong character is covered exactly once
    covered = [0] * len(text)
    for _, s, e in rs:
        for i in range(s, e):
            covered[i] += 1
    for i, ch in enumerate(text):
        if langmix.script_of(ch) != "neu":
            assert covered[i] == 1


def test_voice_pieces_mixed():
    cases = [
        ("Hello តើអ្នកសុខសប្បាយជាទេ?", [("en", "Hello"), ("km", "តើអ្នកសុខសប្បាយជាទេ?")]),
        ("ខ្ញុំលេង ហ្វេសប៊ុក", [("km", "ខ្ញុំលេង ហ្វេសប៊ុក")]),
        ("Thank you អ្នកទាំងអស់គ្នា!", [("en", "Thank you"), ("km", "អ្នកទាំងអស់គ្នា!")]),
        ("នេះជា English sentence ណាស់", [("km", "នេះជា"), ("en", "English sentence"), ("km", "ណាស់")]),
        ("ខ្មែរ, Hello!", [("km", "ខ្មែរ,"), ("en", "Hello!")]),
        ("(Hello 42!), ខ្មែរ?", [("en", "(Hello 42!),"), ("km", "ខ្មែរ?")]),
        ("សួស្តី Hello អ្នក", [("km", "សួស្តី Hello អ្នក")]),
        ("សួស្តី สวัสดี!", [("km", "សួស្តី"), ("th", "สวัสดี!")]),
    ]
    for spoken, expected in cases:
        assert langmix.voice_pieces(spoken) == [{"lang": lang, "text": text} for lang, text in expected], spoken
    assert [piece["lang"] for piece in langmix.voice_pieces("សួស្តី Hello អ្នក", min_words=1)] == ["km", "en", "km"]


def test_voice_pieces_single_language_and_empty():
    assert langmix.voice_pieces("  This is English.  ") == [{"lang": "en", "text": "This is English."}]
    assert langmix.voice_pieces("ខ្ញុំសុខសប្បាយ។") == [{"lang": "km", "text": "ខ្ញុំសុខសប្បាយ។"}]
    assert langmix.voice_pieces("") == []
    assert langmix.voice_pieces(" \n\t") == []


def test_synthesize_language_pieces():
    tone = np.array([0.25, -0.25], dtype=np.float32)
    raw_wave = np.pad(tone, 64)

    class FakeModel:
        tts_model = SimpleNamespace(sample_rate=1000)

        def __init__(self):
            self.calls = []

        def generate(self, **kwargs):
            self.calls.append(kwargs)
            return raw_wave[None, :]

    written = "Hello ខ្ញុំលេង Facebook!"
    spoken = "Hello ខ្ញុំលេង ហ្វេសប៊ុក!"
    options = dict(style="calm", reference_wav="reference.wav", prompt_wav="prompt.wav",
                   prompt_text="reference", cfg_value=1.5, inference_timesteps=12, prosody=False)
    gen_options = dict(reference_wav_path="reference.wav", prompt_wav_path="prompt.wav",
                       prompt_text="reference", cfg_value=1.5, inference_timesteps=12)
    model = FakeModel()
    with patch.object(lexicon, "apply", return_value=spoken) as prepare:
        wave, rate = synthesize_text(model, written, lang_split=True, **options)
        prepare.assert_called_once_with(written)
    assert model.calls == [
        {"text": "(calm) Hello", **gen_options},
        {"text": "(calm) ខ្ញុំលេង ហ្វេសប៊ុក!", **gen_options},
    ]
    assert rate == 1000 and wave.dtype == np.float32
    np.testing.assert_array_equal(wave, np.concatenate([tone, np.zeros(60), tone]))

    for split_options in ({}, {"lang_split": False}):
        model = FakeModel()
        with patch.object(lexicon, "apply", return_value=spoken):
            wave, rate = synthesize_text(model, written, **options, **split_options)
        assert model.calls == [{"text": f"(calm) {spoken}", **gen_options}]
        assert rate == 1000 and wave.dtype == np.float32
        assert wave.tobytes() == raw_wave[4:-4].tobytes()


# ------------------------------------------------------------------ reading policy
def test_auto_single_loanword_gets_khmer_sound():
    hits: list = []
    out = langmix.read_by_lang("ខ្ញុំលេង Facebook", "auto", hits)
    assert "ហ្វេសប៊ុក" in out
    assert "Facebook" not in out


def test_auto_multiword_english_stays_native():
    text = "នេះជា English sentence ត្រង់ៗ"
    out = langmix.read_by_lang(text, "auto")
    assert "English sentence" in out  # the model reads it as English


def test_auto_pure_english_untouched():
    text = "This is an English sentence only, do not change it."
    assert langmix.read_by_lang(text, "auto") == text


def test_native_keeps_latin():
    assert langmix.read_by_lang(MIXED, "native") == MIXED


def test_khmer_mode_is_traditional():
    assert langmix.read_by_lang("ប្រើ TikTok និង WiFi", "khmer") == "ប្រើ ធីកតុក និង វៃហ្វាយ"
    assert N.prepare("ខ្ញុំលេង Facebook", lang_mode="khmer") == "ខ្ញុំលេង ហ្វេសប៊ុក"


def test_auto_acronym_still_spelled():
    out = langmix.read_by_lang("ក្រុមហ៊ុន CEO", "auto")
    assert "CEO" not in out  # read letter by letter, the Khmer way


def test_unknown_mode_falls_back_to_auto():
    assert langmix.read_by_lang("ខ្ញុំលេង Facebook", "bogus") == langmix.read_by_lang("ខ្ញុំលេង Facebook", "auto")


# ------------------------------------------------------------------ numbers
def test_numbers_run_aware():
    auto = langmix.numbers("លេខ 2026", "auto")
    assert "2026" not in auto and "ពីរពាន់" in auto
    eng = langmix.numbers("He was born in 1990", "auto")
    assert "1990" in eng  # English digits stay digits (read in English)
    trad = langmix.numbers("born in 1990", "khmer")
    assert "1990" not in trad  # traditional mode: everything becomes Khmer words


def test_numbers_khmer_digits():
    out = langmix.numbers("ឆ្នាំ ២០២៦", "auto")
    assert "២០២៦" not in out


# ------------------------------------------------------------------ sentence splitting
def test_english_sentences_split():
    units = K.plan("Hello world. This is a test. ខ្ញុំសួក្ខុ!")
    texts = [u["text"].strip() for u in units]
    assert any(t.startswith("Hello world") for t in texts)
    assert any(t.startswith("This is a test") for t in texts)


def test_decimal_not_split():
    units = K.plan("The price is 3.14 dollars ត្រឹមត្រូវ")
    texts = [u["text"].strip() for u in units]
    assert any("3.14" in t for t in texts)


try:
    from khmer_tts import split_khmer_sentences

    def test_split_khmer_sentences_english():
        parts = split_khmer_sentences("Hello world. This is a test.", max_chars=20)
        assert len(parts) >= 2

except ImportError:  # numpy/torch missing — skip
    pass


# ------------------------------------------------------------------ mixed Khmer + English (auto)
def _auto(text):
    return N.prepare(text, lang_mode="auto")


def test_auto_greeting_stays_english():
    assert _auto("Hello តើអ្នកសុខសប្បាយជាទេ?") == "Hello តើអ្នកសុខសប្បាយជាទេ?"
    assert _auto("សួស្ដី Hello!").endswith("Hello!")
    assert _auto("Thank you អ្នកទាំងអស់គ្នា").startswith("Thank you")
    assert _auto("Yes, I agree ខ្ញុំយល់ព្រម").startswith("Yes, I agree")


def test_auto_loanwords_and_acronyms_khmer_even_at_sentence_start():
    assert _auto("Facebook គឺជាបណ្តាញសង្គម។").startswith("ហ្វេសប៊ុក")
    assert _auto("AI គឺជាបច្ចេកវិទ្យាថ្មី។").startswith("អេអាយ")
    assert "អូខេ" in _auto("អ្វីៗ OK ទេ?")


def test_auto_unknown_word_opening_sentence_stays_english():
    assert _auto("Superb ការងារល្អ").startswith("Superb")


def test_auto_loanword_lists_split():
    assert _auto("ខ្ញុំលេង Facebook, TikTok និង YouTube") == "ខ្ញុំលេង ហ្វេសប៊ុក, ធីកតុក និង យូធូប"
    assert _auto("Hello, Facebook មានអ្វីថ្មី?") == "Hello, ហ្វេសប៊ុក មានអ្វីថ្មី?"
    assert _auto("ចុច link https://example.com ឥឡូវ") == "ចុច លីង https://example.com ឥឡូវ"
    assert "ធីកតុក" in _auto("បញ្ជី៖\n- Facebook\n- TikTok")


def test_decimal_point_is_not_sentence_end():
    assert "ប្រូ" in _auto("កំណែ 2.0 Pro ល្អណាស់")


# ------------------------------------------------------------------ only Khmer / English / Chinese automatic
def test_thai_and_others_never_read_automatically():
    for mode in ("auto", "khmer"):
        hits: list = []
        assert N.prepare("สวัสดี ខ្ញុំសុខសប្បាយ", hits, lang_mode=mode) == "ខ្ញុំសុខសប្បាយ"
        assert any(h.get("note") == "th_skipped" for h in hits)
    assert N.prepare("안녕하세요 សួស្ដី", lang_mode="auto") == "សួស្ដី"
    assert N.prepare("สวัสดี ខ្ញុំ", lang_mode="native") == "สวัสดี ខ្ញុំ"  # the user chose it


def test_chinese_and_english_read_automatically():
    assert "中文" in _auto("ខ្ញុំរៀន 中文 ជារៀងរាល់ថ្ងៃ")
    assert langmix.ask_first_langs("Hello 你好 ខ្មែរ") == []
    assert langmix.ask_first_langs("สวัสดี Xin chào các bạn") == ["th", "vi"]
    assert langmix.analyze("こんにちは 日本語")["ask_first"] == ["ja"]


# ------------------------------------------------------------------ integration
def test_lexicon_apply_lang_mode():
    assert "ហ្វេសប៊ុក" in lexicon.apply("ខ្ញុំលេង Facebook", lang_mode="auto")
    assert "English sentence" in lexicon.apply("នេះជា English sentence", lang_mode="auto")


def test_existing_khmer_norm_tests_still_hold():
    # the traditional single-word behaviour is preserved through lexicon.apply
    assert lexicon.apply("ខ្ញុំលេង Facebook", lang_mode="khmer") == "ខ្ញុំលេង ហ្វេសប៊ុក"
    assert lexicon.apply("ចុច download", lang_mode="khmer") == "ចុច ដាវឡូដ"


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    passed = 0
    for fn in fns:
        try:
            fn()
            print(f"  ✓ {fn.__name__}")
            passed += 1
        except AssertionError as exc:
            print(f"  ✗ {fn.__name__}: {exc}")
            sys.exit(1)
    print(f"{passed}/{len(fns)} tests passed")
