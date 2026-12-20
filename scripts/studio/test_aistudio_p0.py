"""P0 tests for AI Studio (store + scriptwriter). Run: python studio/test_aistudio_p0.py"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import scriptwriter as SW
import studio_store as SS


VOICE_LIB = [
    {"id": "f_sophea", "name": "Sophea", "gender": "female", "age": "young"},
    {"id": "f_chanthy", "name": "Chanthy", "gender": "female", "age": "adult"},
    {"id": "m_dara", "name": "Dara", "gender": "male", "age": "young"},
    {"id": "m_vichet", "name": "Vichet", "gender": "male", "age": "adult"},
    {"id": "m_ta_sok", "name": "Ta Sok", "gender": "male", "age": "senior"},
]


def test_split_scenes_from_text():
    text = "This is scene one. It has two sentences.\n\nThis is scene two. Another sentence."
    scenes = SW.split_scenes_from_text(text)
    assert len(scenes) == 2
    assert "scene one" in scenes[0].lower()


def test_parse_dialogue_lines():
    lines = SW.parse_dialogue_lines("Narrator: Once upon a time.\nSophea: Hello there!\nJust narration")
    assert lines[0]["speaker"] == "Narrator"
    assert lines[1]["speaker"] == "Sophea"
    assert lines[2]["speaker"] == "Narrator"


def test_detect_characters_from_dialogue():
    scenes = [{"dialogue": [
        {"speaker": "អ្នកនិទាន", "text": "មានរឿងមួយ..."},
        {"speaker": "Sophea", "text": "សួស្តី"},
        {"speaker": "Dara", "text": "ជម្រាបសួរ"},
    ]}]
    chars = SW.detect_characters(scenes)
    names = [c["name"] for c in chars]
    assert any("និទាន" in n for n in names)
    assert "Sophea" in names
    assert "Dara" in names
    narrator = [c for c in chars if c["role"] == "narrator"][0]
    assert narrator["name"]


def test_auto_assign_voices_respects_gender_age_role():
    chars = [
        {"id": "c1", "name": "អ្នកនិទាន", "gender": "neutral", "age_group": "adult", "role": "narrator"},
        {"id": "c2", "name": "Sophea", "gender": "female", "age_group": "young_adult", "role": "main"},
        {"id": "c3", "name": "Dara", "gender": "male", "age_group": "young_adult", "role": "supporting"},
    ]
    asg = SW.auto_assign_voices(chars, VOICE_LIB, language="km")
    by = {a["character_id"]: a for a in asg}
    assert by["c1"]["voice_id"] in {"m_vichet", "m_ta_sok", "m_dara"}  # narrator prefers senior/adult male
    assert by["c2"]["voice_id"].startswith("f_")
    assert by["c3"]["voice_id"].startswith("m_")
    # no duplicate voices when enough available
    assert len({a["voice_id"] for a in asg}) == 3


def test_manual_assignment_override():
    auto = [{"character_id": "c1", "voice_id": "m_dara", "mode": "auto"}, {"character_id": "c2", "voice_id": "f_sophea", "mode": "auto"}]
    merged = SW.apply_manual_assignments(auto, {"c2": "f_chanthy"})
    assert merged[0]["mode"] == "auto"
    assert merged[1]["voice_id"] == "f_chanthy"
    assert merged[1]["mode"] == "manual"


def test_structure_from_text_deterministic():
    out = SW.structure_from_text("សួស្តី។ នេះជារឿងសាកល្បង។\n\nចប់ហើយ។", title="Test", topic="Test", tone="story", duration_sec=30)
    assert out["title"] == "Test"
    assert len(out["scenes"]) >= 2
    assert out["scenes"][0]["narration"]
    assert out["meta"]["provider"] == "deterministic"


def test_store_crud():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        p = SS.default_project("My Story", "story_to_video")
        SS.save(root, p)
        loaded = SS.load(root, p["id"])
        assert loaded["name"] == "My Story"
        assert loaded["schema_version"] == 1
        listed = SS.list_projects(root)
        assert listed and listed[0]["id"] == p["id"]
        loaded["name"] = "Renamed"
        SS.save(root, loaded)
        assert SS.load(root, p["id"])["name"] == "Renamed"
        assert SS.delete_project(root, p["id"]) is True
        assert SS.list_projects(root) == []


def test_scenes_from_source_keeps_dialogue_and_fits_length():
    text = ("កាលពីព្រេងនាយ មានកសិករម្នាក់។ ថ្ងៃមួយ គាត់រកឃើញពស់។ គាត់យកវាទៅកំដៅ។ ពស់ចឹកគាត់។"
            "\nកសិករ: ជួយខ្ញុំផង!\nកូនស្រី: ប៉ា!")
    blocks = SW.scenes_from_source(text, duration_sec=36)
    assert 3 <= len(blocks) <= 4
    assert blocks[-1].endswith("ពស់ចឹកគាត់។\nកសិករ: ជួយខ្ញុំផង!\nកូនស្រី: ប៉ា!")
    out = SW.structure_from_text(text, duration_sec=36)
    speakers = {d["speaker"] for sc in out["scenes"] for d in sc["dialogue"]}
    assert {"កសិករ", "កូនស្រី"} <= speakers
    # blank-line blocks win over the length rule
    assert SW.scenes_from_source("A.\n\nB.\n\nC.", duration_sec=200) == ["A.", "B.", "C."]


def test_suggest_setup_and_languages():
    d = SW.suggest_setup("កសិករកំសត់\nមានកសិករម្នាក់រស់នៅក្នុងភូមិ។ គាត់ធ្វើស្រែ។")
    assert d["title"] == "កសិករកំសត់" and d["topic"].startswith("មានកសិករ") and d["language"] == "km"
    mixed = SW.suggest_setup("Hello តើអ្នកសុខសប្បាយជាទេ? 你好 ថ្ងៃនេះយើងរៀន។")
    assert mixed["language"] == "auto" and set(mixed["languages"]) == {"km", "en", "zh"}
    subs = SW.suggest_setup("1\n00:00:01,000 --> 00:00:02,000\nHello there.\n")
    assert subs["project_type"] == "dubbing" and subs["title"] == "Hello there"
    assert SW.resolve_language("auto", "មានកសិករ USA") == "km"
    assert SW.resolve_language("auto", "A farmer") == "en"
    assert SW.resolve_language("en", "មានកសិករ") == "en"


def test_a_web_link_is_not_a_character():
    import scriptwriter as SW
    got = SW.parse_dialogue_lines("សូមមើល https://example.com ។\nhttp://a.b\nសុខ: មើល https://example.com")
    assert [x["speaker"] for x in got] == ["Narrator", "Narrator", "សុខ"], got


def test_one_narrator_in_a_mixed_story():
    import scriptwriter as SW
    scenes = SW.build_scenes_from_scriptgen({"scenes": [
        {"text": "មានកសិករម្នាក់។\nកសិករ: សួស្តី។"}, {"text": "ពួកគេសប្បាយ។"}]})
    chars = SW.detect_characters(scenes)
    assert [c["name"] for c in chars if c["role"] == "narrator"] == ["អ្នកនិទាន"], chars
    assert not any(c["name"] == "Narrator" for c in chars)
    assert scenes[0]["dialogue"][0]["speaker"] == scenes[1]["dialogue"][0]["speaker"] == "អ្នកនិទាន"
    merged = SW.merge_characters(chars, [{"name": "Narrator", "gender": "male"}])
    assert len(merged) == len(chars)


def test_merge_characters_adds_ai_details():
    found = SW.detect_characters([{"dialogue": [{"speaker": "កសិករ", "text": "ជួយ!"}]}])
    merged = SW.merge_characters(found, [
        {"name": "កសិករ", "gender": "male", "age_group": "adult", "role": "main", "description_prompt": "thin farmer"},
        {"name": "ពស់", "gender": "neutral", "age_group": "adult", "role": "antagonist", "description_prompt": "cobra"},
    ])
    names = [c["name"] for c in merged]
    assert names[0] == "អ្នកនិទាន" and "ពស់" in names
    farmer = next(c for c in merged if c["name"] == "កសិករ")
    assert farmer["gender"] == "male" and farmer["description_prompt"] == "thin farmer"


def test_khmer_project_name_saves():
    # a Khmer name used to make an id the store itself refused ("invalid project id")
    with tempfile.TemporaryDirectory() as d:
        for name in ("កសិករក្រីក្រនិងពស់", "Hello តើអ្នក", "", "!!!"):
            p = SS.default_project(name=name)
            SS.save(Path(d), p)
            assert SS.load(Path(d), p["id"])["name"] == (name or "Untitled AI Studio Project")


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} tests passed")


if __name__ == "__main__":
    main()
