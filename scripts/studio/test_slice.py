"""Tests for render.slice_project(). Run: python studio/test_slice.py"""

import copy

import render


def clip(id, start, dur, type="video", **kw):
    c = {"id": id, "track": "V1", "type": type, "start": start, "dur": dur}
    c.update(kw)
    return c


def project(clips, markers=None):
    return {"width": 1920, "height": 1080, "fps": 30, "tracks": [], "clips": clips,
            "markers": markers or []}


def test_head_cut():
    p = project([clip("a", 2.0, 4.0, **{"in": 1.5}, speed=2.0, fadeIn=0.8, fadeOut=0.4,
                      trans={"type": "dissolve", "dur": 0.8},
                      kf={"scale": [[0.0, 1.0], [2.0, 1.5], [4.0, 1.0]]})])
    r = render.slice_project(p, 3.0, 6.0)
    assert len(r["clips"]) == 1
    c = r["clips"][0]
    # d = a - start = 1
    assert c["start"] == 0
    assert c["dur"] == 3
    assert c["in"] == 1.5 + 1 * 2.0, c["in"]           # source offset advances by d * speed
    assert c["kf"]["scale"] == [[-1.0, 1.0], [1.0, 1.5], [3.0, 1.0]], c["kf"]
    assert c["fadeIn"] == 0
    assert c["trans"] == {"type": "none", "dur": 0.5}
    assert c["fadeOut"] == 0.4                          # untouched (clip ends before b)


def test_head_cut_without_in():
    p = project([clip("a", 1.0, 4.0, type="image", kf={"opacity": [[1.0, 1.0]]})])
    r = render.slice_project(p, 2.0, 6.0)
    c = r["clips"][0]
    assert c["start"] == 0
    assert c["dur"] == 3
    assert "in" not in c
    assert c["kf"]["opacity"] == [[0.0, 1.0]]


def test_tail_cut():
    p = project([clip("a", 4.0, 4.0, **{"in": 2.0}, fadeIn=0.25, fadeOut=0.6)])
    r = render.slice_project(p, 3.0, 6.0)
    c = r["clips"][0]
    assert c["start"] == 1                              # shifted by a, no head cut
    assert c["dur"] == 2                                # b - a - start = 3 - 1
    assert c["fadeOut"] == 0
    assert c["fadeIn"] == 0.25
    assert c["in"] == 2.0


def test_fully_inside():
    p = project([clip("a", 4.0, 1.0, **{"in": 3.0}, fadeIn=0.2, fadeOut=0.3,
                      trans={"type": "zoom", "dur": 0.5},
                      kf={"x": [[0.0, 10.0], [1.0, 20.0]]})])
    r = render.slice_project(p, 3.0, 8.0)
    c = r["clips"][0]
    assert c["start"] == 1
    assert c["dur"] == 1
    assert c["in"] == 3.0
    assert c["fadeIn"] == 0.2 and c["fadeOut"] == 0.3
    assert c["trans"] == {"type": "zoom", "dur": 0.5}
    assert c["kf"]["x"] == [[0.0, 10.0], [1.0, 20.0]]


def test_fully_outside():
    p = project([clip("before", 0.0, 2.0, **{"in": 0.0}),
                 clip("edge", 0.0, 3.0, **{"in": 0.0}),
                 clip("after", 8.0, 2.0, **{"in": 0.0})])
    r = render.slice_project(p, 3.0, 8.0)
    assert r["clips"] == []                             # [a, b) is half-open at both ends


def test_spans_whole_range():
    p = project([clip("a", 0.0, 10.0, **{"in": 1.0}, speed=1.5, fadeIn=1.0, fadeOut=1.0,
                      trans={"type": "dip", "dur": 1.0},
                      kf={"y": [[0.0, 0.0], [10.0, 100.0]]})])
    r = render.slice_project(p, 2.0, 5.0)
    c = r["clips"][0]
    assert c["start"] == 0
    assert c["dur"] == 3
    assert c["in"] == 1.0 + 2 * 1.5
    assert c["kf"]["y"] == [[-2.0, 0.0], [8.0, 100.0]]
    assert c["fadeIn"] == 0 and c["fadeOut"] == 0
    assert c["trans"] == {"type": "none", "dur": 0.5}


def test_markers():
    p = project([clip("a", 0.0, 10.0)], [
        {"t": 1.0, "label": "before"}, {"t": 2.0, "label": "start"},
        {"t": 4.5, "label": "mid"}, {"t": 5.0, "label": "end"},
    ])
    r = render.slice_project(p, 2.0, 5.0)
    assert r["markers"] == [{"t": 0.0, "label": "start"}, {"t": 2.5, "label": "mid"}]


def test_does_not_mutate_input():
    p = project([
        clip("a", 2.0, 4.0, **{"in": 1.5}, speed=2.0, fadeIn=0.8, fadeOut=0.4,
             trans={"type": "dissolve", "dur": 0.8},
             kf={"scale": [[0.0, 1.0], [4.0, 1.0]]}),
        clip("b", 4.0, 4.0, **{"in": 2.0}, fadeOut=0.6),
        clip("c", 20.0, 2.0, **{"in": 0.0}),
    ], [{"t": 1.0, "label": "m"}])
    before = copy.deepcopy(p)
    r = render.slice_project(p, 3.0, 6.0)
    assert p == before
    assert r is not p and r["clips"][0] is not p["clips"][0]
    r["clips"][0]["start"] = 99
    assert p == before


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} tests passed")


if __name__ == "__main__":
    main()
