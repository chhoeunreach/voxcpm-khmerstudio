"""Tests for topics.groups() (Text → វីដេអូ idea suggestions). Run: python studio/test_topic_ideas.py"""
import topics


def test_trending_is_first():
    res = topics.groups()
    assert res["groups"], "no idea groups loaded"
    assert res["groups"][0]["id"] == "trending"
    items = res["groups"][0]["items"]
    assert items and all(i["trend"] >= topics.TREND_MIN for i in items)
    scores = [i["trend"] for i in items]
    assert scores == sorted(scores, reverse=True), scores


def test_sale_and_funny_lead_trending():
    items = topics.groups()["groups"][0]["items"]
    # the request: sale + funny shows on top
    assert {i["cat"] for i in items[:4]} <= {"sale", "funny"}
    assert len(items) <= topics.TREND_MAX


def test_sale_group_before_funny():
    ids = [g["id"] for g in topics.groups()["groups"]]
    assert ids[1] == "sale" and ids[2] == "funny", ids


def test_every_idea_is_in_its_group_with_a_valid_tone():
    res = topics.groups()
    seen = set()
    for g in res["groups"]:
        assert g["count"] == len(g["items"])
        if g["id"] == "trending":
            continue
        for it in g["items"]:
            assert it["cat"] == g["id"], it
            assert it["tone"] in topics.TONES, it
            assert it["topic"] and it["topic"] not in seen, it
            seen.add(it["topic"])
    assert len(seen) >= 30, len(seen)


def test_ideas_are_khmer_and_have_notes():
    for g in topics.groups()["groups"]:
        for it in g["items"]:
            assert any("\u1780" <= c <= "\u17ff" for c in it["topic"]), it
            assert it["note"], it


def test_missing_file_is_safe():
    # point the loader at a missing path; groups() must return an empty list, not crash
    old = topics.PATH
    try:
        topics.PATH = old.with_name("__missing_topic_ideas__.json")
        topics._CACHE.update(mtime=None, data={})
        assert topics.groups()["groups"] == []
    finally:
        topics.PATH = old
        topics._CACHE.update(mtime=None, data={})


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} tests passed")


if __name__ == "__main__":
    main()
