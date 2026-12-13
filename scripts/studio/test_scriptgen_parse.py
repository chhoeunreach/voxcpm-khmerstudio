"""Tests for scriptgen._parse (AI script JSON / loose-form parsing). Run: python studio/test_scriptgen_parse.py"""
import scriptgen


def test_valid_json_scenes():
    raw = ('{"title": "Test", "scenes": ['
           '{"title": "One", "text": "First line.", "visual": "sun"},'
           '{"title": "Two", "text": "Second line.", "visual": "moon"}]}')
    out = scriptgen._parse(raw)
    assert out["title"] == "Test"
    assert [s["title"] for s in out["scenes"]] == ["One", "Two"]
    assert out["scenes"][1]["visual"] == "moon"


def test_loose_labelled_scenes():
    raw = ("title: My Video, scenes: "
           "title: One, text: First line., visual: sun, "
           "title: Two, text: Second line., visual: moon")
    out = scriptgen._parse(raw)
    assert out["title"] == "My Video"
    assert [s["title"] for s in out["scenes"]] == ["One", "Two"]
    assert out["scenes"][0]["text"] == "First line."


def test_json_then_loose_hybrid_scenes():
    # what the small model actually emits: it starts as JSON then drops the quoting/braces
    raw = ('{"title": "The History of Phnom Penh", "scenes": [{"title": "Hook", "text": "Discover how Phnom Penh '
           'rose to become the capital., visual: Phnom Penh skyline, '
           'title: "Scene 1", text: A monk built a pagoda here., visual: Pagoda on hill, '
           'title: Conclusion, text: It is a vibrant city today., visual: Street view')
    out = scriptgen._parse(raw)
    assert out["title"] == "The History of Phnom Penh"
    assert len(out["scenes"]) == 3, out
    assert [s["title"] for s in out["scenes"]] == ["Hook", "Scene 1", "Conclusion"]
    assert out["scenes"][1]["text"] == "A monk built a pagoda here."
    assert out["scenes"][2]["visual"] == "Street view"


def test_paragraph_fallback():
    raw = "Just one paragraph of plain narration without any field labels.\n\nA second paragraph follows here."
    out = scriptgen._parse(raw)
    assert len(out["scenes"]) == 2
    assert out["scenes"][0]["text"].startswith("Just one paragraph")
    assert out["scenes"][0]["title"] == ""


def test_empty_text_is_dropped():
    raw = '{"title": "T", "scenes": [{"title": "A", "text": ""}, {"title": "B", "text": "Real."}]}'
    out = scriptgen._parse(raw)
    assert [s["title"] for s in out["scenes"]] == ["B"]


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} tests passed")


if __name__ == "__main__":
    main()
