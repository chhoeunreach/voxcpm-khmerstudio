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


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} tests passed")


if __name__ == "__main__":
    main()
