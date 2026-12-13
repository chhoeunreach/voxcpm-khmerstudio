"""Tests for animated captions and document -> video helpers.

Run:  python studio/test_captions.py      (needs `node` on PATH for the JS parity test)
"""

import json
import shutil
import subprocess
from pathlib import Path

import docvideo
import render

STATIC = Path(__file__).resolve().parent / "static"
SAMPLES = [
    "សួស្តីអ្នកទាំងអស់គ្នា! ភាសាខ្មែរ",
    "ថ្ងៃនេះយើងនឹងស្វែងយល់ពីរបៀបប្រើប្រាស់បញ្ញាសិប្បនិម្មិត។",
    "ឆ្នាំ ២០២៦ មាន 100% AI។",
    "ចំណងជើង\nបន្ទាត់ទីពីរ ធម៌ ការប្រកួតប្រជែង",
    "👉 ចុច Subscribe!",
    "  leading space, then English words.",
    "",
]


def test_units_cover_text():
    for s in SAMPLES:
        units = render.caption_units(s)
        lines = s.split("\n")
        for li, line in enumerate(lines):
            joined = "".join(u["text"] for u in units if u["line"] == li)
            assert joined == line or (not line.strip() and joined == ""), (line, joined)


def test_khmer_syllables():
    got = [u["text"].strip() for u in render.caption_units("សួស្តីអ្នកទាំងអស់គ្នា ខ្មែរ ប្រើប្រាស់")]
    assert got == ["សួ", "ស្តី", "អ្នក", "ទាំង", "អស់", "គ្នា", "ខ្មែរ", "ប្រើ", "ប្រាស់"], got


def test_times_and_states():
    c = {"dur": 2.0}
    units = render.caption_units("ក ខ គ ឃ")
    times = render.caption_times(c, units)
    assert times[0] == 0 and all(a < b for a, b in zip(times, times[1:]))
    assert times[-1] < 2.0 * render.CAP_SPAN
    st = render.caption_unit_states("karaoke", times, times[2])
    assert [h for _, h in st] == [True, True, True, False]
    st = render.caption_unit_states("highlight", times, times[2])
    assert [h for _, h in st] == [False, False, True, False]
    st = render.caption_unit_states("reveal", times, times[1])
    assert [v for v, _ in st] == [True, True, False, False]
    # anchored timing survives a head cut (export of an In/Out range)
    c2 = {"dur": 2.0, "capAnim": "karaoke"}
    p = {"width": 1920, "height": 1080, "fps": 30, "tracks": [],
         "clips": [{"id": "a", "track": "T1", "type": "text", "start": 1.0, **c2}]}
    cut = render.slice_project(p, 1.5, 3.0)["clips"][0]
    assert cut["capT0"] == -0.5 and cut["capLen"] == 2.0
    t_cut = render.caption_times(cut, units)
    assert all(abs((a - 0.5) - b) < 1e-9 for a, b in zip(times, t_cut))


def test_ass_has_word_lines():
    p = {
        "width": 1920, "height": 1080, "fps": 30,
        "tracks": [{"id": "T1", "kind": "text", "name": "Subs", "subtitle": True}],
        "clips": [{"id": "c", "track": "T1", "type": "text", "start": 0, "dur": 2, "text": "សួស្តី ខ្មែរ",
                   "x": 960, "y": 900, "size": 60, "color": "#ffffff", "capAnim": "reveal", "hlColor": "#ff0000"}],
    }
    ass = render.build_ass(p, {})
    lines = [ln for ln in ass.splitlines() if ln.startswith("Dialogue:")]
    assert len(lines) == 3, lines  # one per word change
    assert "\\1a&HFF&" in lines[0] and "\\1a&HFF&" not in lines[-1]
    p["clips"][0]["capAnim"] = "karaoke"
    ass = render.build_ass(p, {})
    assert "&H0000FF&" in ass  # highlight colour (#ff0000 in ASS BGR)


def test_pop_pill_emphasis():
    units = render.caption_units("ឆ្នាំ ២០២៦ ខ្មែរ 100%")
    times = render.caption_times({"dur": 2.0}, units)
    for mode in ("pop", "pill"):
        st = render.caption_unit_states(mode, times, times[1])
        assert [v for v, _ in st] == [True] * len(units) and [h for _, h in st] == [False, True, False, False], st
    assert render.caption_emph({"capEmph": True}, units) == [False, True, False, True]
    assert render.caption_emph({}, units) == [False] * 4
    p = {
        "width": 1080, "height": 1920, "fps": 30,
        "tracks": [{"id": "T1", "kind": "text", "name": "Subs", "subtitle": True}],
        "clips": [{"id": "c", "track": "T1", "type": "text", "start": 0, "dur": 2, "text": "ឆ្នាំ ២០២៦ ខ្មែរ",
                   "x": 540, "y": 1400, "size": 80, "color": "#ffffff", "outline": 6, "capAnim": "pop",
                   "hlColor": "#00ff00", "capEmph": True}],
    }
    lines = [ln for ln in render.build_ass(p, {}).splitlines() if ln.startswith("Dialogue:")]
    assert len(lines) == 3 and all("\\fscx125" in ln for ln in lines), lines
    assert all(ln.count("&H00FF00&") >= 1 for ln in lines)  # current word or the number
    p["clips"][0]["capAnim"] = "pill"
    lines = [ln for ln in render.build_ass(p, {}).splitlines() if ln.startswith("Dialogue:")]
    boxes = [ln for ln in lines if ",Box," in ln]
    assert len(boxes) == 3 and len(lines) == 6, lines  # a box line under every text line
    assert all(ln.count("\\3a&HFF&") >= 2 for ln in boxes)  # only one word's box is visible


def test_js_parity():
    node = shutil.which("node")
    if not node:
        print("  (skipped: node not found)")
        return
    script = (
        "const fs=require('fs');const vm=require('vm');const ctx={console};vm.createContext(ctx);"
        f"vm.runInContext(fs.readFileSync({json.dumps(str(STATIC / 'core.js'))},'utf8')+"
        "';this.captionUnits=captionUnits;this.captionTimes=captionTimes;"
        "this.captionUnitStates=captionUnitStates;this.captionEmph=captionEmph;',ctx);"
        "const inp=JSON.parse(fs.readFileSync(0,'utf8'));"
        "process.stdout.write(JSON.stringify(inp.map(s=>{const u=ctx.captionUnits(s);const t=ctx.captionTimes({dur:3.3}, u);"
        "return {u, t, e: ctx.captionEmph({capEmph:true}, u), st: ['pop','pill','revealhl'].map(m=>ctx.captionUnitStates(m, t, t[1] ?? 0))};})));"
    )
    out = subprocess.run([node, "-e", script], input=json.dumps(SAMPLES), capture_output=True,
                         text=True, encoding="utf-8", check=True).stdout
    js = json.loads(out)
    for s, r in zip(SAMPLES, js):
        py = render.caption_units(s)
        assert py == r["u"], (s, py, r["u"])
        pt = render.caption_times({"dur": 3.3}, py)
        assert all(abs(a - b) < 1e-9 for a, b in zip(pt, r["t"])), s
        assert render.caption_emph({"capEmph": True}, py) == r["e"], s
        for m, jst in zip(("pop", "pill", "revealhl"), r["st"]):
            pst = render.caption_unit_states(m, pt, pt[1] if len(pt) > 1 else 0)
            assert [list(x) for x in pst] == jst, (m, s)


def test_khmer_numbers():
    assert docvideo.khmer_number(2026) == "ពីរពាន់ម្ភៃប្រាំមួយ"
    assert docvideo.khmer_number(15) == "ដប់ប្រាំ"
    assert docvideo.khmer_number(100) == "មួយរយ"
    assert docvideo.khmer_number(1_500_000) == "មួយលានប្រាំសែន"
    assert docvideo.speak_numbers("ឆ្នាំ ២០២៦ មាន 100% និង 3.5") == "ឆ្នាំ ពីរពាន់ម្ភៃប្រាំមួយ មាន មួយរយភាគរយ និង បីចុចប្រាំ"
    assert docvideo.speak_numbers("1,500 ដុល្លារ") == "មួយពាន់ប្រាំរយ ដុល្លារ"


def test_split_caption_units():
    text = "ថ្ងៃនេះយើងនឹងស្វែងយល់ពីរបៀបប្រើប្រាស់បញ្ញាសិប្បនិម្មិតសម្រាប់ផលិតវីដេអូ។"
    caps = docvideo.split_caption_units(text, 1.0, 5.0, 26)
    assert len(caps) >= 2
    assert "".join(c["text"] for c in caps) == text
    assert all(len(c["text"]) <= 30 for c in caps), caps
    assert caps[0]["start"] == 1.0 and abs(caps[-1]["end"] - 5.0) < 1e-9
    assert all(abs(a["end"] - b["start"]) < 1e-9 for a, b in zip(caps, caps[1:]))
    # no cut inside ក|ម្ពុជា, and a short tail is joined to the caption before (text never lost)
    text = "ចំណងជើងទីមួយ។ ភាសាខ្មែរ គឺជាភាសាជាតិរបស់ប្រទេសកម្ពុជា។"
    caps = docvideo.split_caption_units(text, 0.0, 5.0, 26)
    assert "".join(c["text"] for c in caps).replace(" ", "") == text.replace(" ", ""), caps
    assert all(not c["text"].startswith("ម្ពុ") for c in caps), caps
    assert all(len(c["text"]) >= 26 * 0.4 for c in caps), caps


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok  {name}")
    print("all caption tests passed")
