"""Unit tests of aifx (no model): scenes from a project, Khmer tags, rule plan, validation of model answers."""

import json
import sys

import aifx as A

ITEMS = [
    {"ref": "starter/warm", "kind": "effect", "name": "Warm", "tags": ["warm", "cinematic", "memory"], "effect": {"fx": {"sepia": 0.2}}},
    {"ref": "starter/news", "kind": "effect", "name": "Clean", "tags": ["news", "clean"], "effect": {"fx": {"contrast": 1.1}}},
    {"ref": "starter/zoom", "kind": "effect", "name": "Zoom in", "tags": ["calm"], "effect": {"motion": "zoomin"}},
    {"ref": "starter/teal", "kind": "lut", "name": "Teal", "tags": ["cinematic", "night"]},
    {"ref": "starter/leak", "kind": "overlay", "name": "Light leak", "tags": ["warm", "memory", "festive"]},
    {"ref": "starter/dust", "kind": "overlay", "name": "Dust", "tags": ["memory", "vintage"]},
    {"ref": "starter/t1", "kind": "mogrt", "name": "Title", "tags": ["title", "opener"]},
    {"ref": "starter/t2", "kind": "mogrt", "name": "Chapter", "tags": ["chapter"]},
]


def project():
    tracks = [{"id": "T2", "kind": "text"}, {"id": "T1", "kind": "text", "subtitle": True},
              {"id": "V2", "kind": "video"}, {"id": "V1", "kind": "video"}, {"id": "A1", "kind": "audio"}]
    clips = []
    texts = [("ចូលឆ្នាំខ្មែរ", "ពិធីបុណ្យចូលឆ្នាំខ្មែរ សប្បាយណាស់"), ("ប្រវត្តិអង្គរ", "ប្រវត្តិប្រាសាទបុរាណ"),
             ("ធម្មជាតិ", "ទឹកជ្រោះ និងភ្នំ ពេលយប់"), ("ផលិតផលថ្មី", "លក់បញ្ចុះតម្លៃ ៥០ ភាគរយ")]
    for i, (ti, tx) in enumerate(texts):
        s = i * 5.0
        # scene 2 has two pictures
        pics = [(s, 2.5), (s + 2.5, 2.5)] if i == 1 else [(s, 5.0)]
        for k, (a, d) in enumerate(pics):
            clips.append({"id": f"v{i}{k}", "track": "V1", "type": "image", "start": a, "dur": d})
        clips.append({"id": f"t{i}", "track": "T2", "type": "text", "start": s, "dur": 5.0, "text": ti})
        clips.append({"id": f"c{i}", "track": "T1", "type": "text", "start": s + 0.5, "dur": 4.0, "text": tx})
    clips.append({"id": "ov", "track": "V2", "type": "image", "start": 0, "dur": 20})  # not the main track
    return {"tracks": tracks, "clips": clips}


fails = 0


def check(ok, msg):
    global fails
    print(("  ok  " if ok else "  FAIL") + " " + msg)
    fails += 0 if ok else 1


sc = A.scenes_from_project(project())
check(len(sc) == 4, f"4 scenes from V1 (got {len(sc)})")
check(sc[1]["clips"] == ["v10", "v11"], "two pictures under one title = one scene")
check(sc[0]["title"] == "ចូលឆ្នាំខ្មែរ" and "សប្បាយ" in sc[0]["text"], "title + captions gathered")
check("festive" in A.tags_of(sc[0]["title"] + sc[0]["text"]), "Khmer festive tag")
check("memory" in A.tags_of(sc[1]["text"]), "Khmer memory tag")
check({"nature", "night"} <= set(A.tags_of(sc[2]["text"])), "Khmer nature + night tags")
check("promo" in A.tags_of(sc[3]["title"] + sc[3]["text"]), "Khmer promo tag")

# no titles: one clip per scene, short flashes join
p2 = {"tracks": [{"id": "V1", "kind": "video"}], "clips": [
    {"id": "a", "track": "V1", "type": "video", "start": 0, "dur": 4}, {"id": "b", "track": "V1", "type": "image", "start": 4, "dur": 0.8},
    {"id": "c", "track": "V1", "type": "image", "start": 4.8, "dur": 3}]}
s2 = A.scenes_from_project(p2)
check([s["clips"] for s in s2] == [["a", "b"], ["c"]], f"clip per scene, flash joins ({[s['clips'] for s in s2]})")
check(A.scenes_from_project({"tracks": [], "clips": []}) == [], "empty project -> no scenes")

refs = {i["ref"] for i in ITEMS}
for style in A.STYLES:
    pl = A.plan([dict(s) for s in sc], ITEMS, style, use_model=False)
    ok = len(pl) == 4
    ok &= all(p["motion"] in A.MOTIONS and p["transition"] in A.TRANSITIONS for p in pl)
    ok &= all(p[k] is None or p[k] in refs for p in pl for k in ("look", "overlay", "title"))
    ok &= all(pl[i]["motion"] != pl[i - 1]["motion"] for i in range(1, 4))
    ok &= sum(1 for p in pl if p["overlay"]) <= max(1, 4 // 3)
    ok &= len({p["look"] for p in pl}) == 1 and pl[0]["look"] in {"starter/warm", "starter/news", "starter/teal"}
    ok &= pl[0]["transition"] == "none" and pl[0]["title"] is not None
    ok &= all(p["title"] is None for p in pl[1:])  # no chapter-like titles here
    check(ok, f"fallback {style}: valid, varied, ≤1/3 overlays, one look ({pl[0]['look']}), title on scene 1 — "
          + " ".join(p["motion"] for p in pl))
check(A.plan([dict(s) for s in sc], ITEMS, "news", use_model=False)[0]["look"] == "starter/news", "news style -> news look")
check(A.plan([dict(s) for s in sc], [], "auto", use_model=False)[0]["look"] is None, "no packs -> no look, still motions")

# chapter-like scenes may get a title template
sch = [dict(s) for s in sc]
sch[2]["title"] = "ជំពូក ២ ធម្មជាតិ"
pl = A.plan(sch, ITEMS, "auto", use_model=False)
check(pl[2]["title"] is not None, "chapter scene gets a title template")

# validation of a model answer (monkeypatched chat)
import dubfit
raw = json.dumps({"look": "L9", "scenes": [
    {"n": 1, "overlay": "O1", "motion": "zoomin", "transition": "dissolve", "title": "T1", "why": "festive opener"},
    {"n": 2, "overlay": "O2", "motion": "zoomin", "transition": "fade", "title": "T2", "why": "memories"},
    {"n": 3, "overlay": "X7", "motion": "spin", "transition": "slideleft", "title": "none", "why": "nature"},
    {"n": 4, "overlay": "O1", "motion": "slam", "transition": "zoom", "title": "none", "why": "sale"}]}) + ","
dubfit.chat = lambda *a, **k: "Here: " + raw
job = {}
pl = A.plan([dict(s) for s in sc], ITEMS, "auto", job)
print("   model-path plan:", json.dumps(pl, ensure_ascii=False))
check(pl[0]["transition"] == "none", "scene 1 transition forced to none")
check(pl[1]["motion"] != "zoomin", "repeated motion replaced")
check(pl[1]["transition"] in A.TRANSITIONS and pl[2]["motion"] in A.MOTIONS, "invalid transition/motion -> rule values")
check(pl[1]["title"] is None, "title on a non-chapter scene dropped")
check(all(p["look"] == pl[0]["look"] and p["look"] in refs for p in pl), "invalid look L9 -> rule look, same everywhere")
check(sum(1 for p in pl if p["overlay"]) <= 1 and pl[0]["overlay"] == "starter/leak", "overlay O1 mapped, extras dropped")
check(pl[3]["motion"] == "slam" and pl[0]["reason"].startswith("AI"), "valid choices kept, reason from model")


def boom(*a, **k):
    raise RuntimeError("no GPU")


dubfit.chat = boom
job = {}
pl = A.plan([dict(s) for s in sc], ITEMS, "calm", job)
check(job.get("llm_error") == "no GPU" and all(p["reason"].startswith("rule") for p in pl), "model failure -> rule plan")
dubfit.chat = lambda *a, **k: "I cannot do that."
pl = A.plan([dict(s) for s in sc], ITEMS, "calm", {})
check(all(p["reason"].startswith("rule") for p in pl), "non-JSON answer -> rule plan")

r = A.plan_project(project(), None, ITEMS, "festive", None, use_model=False)
check(len(r["scenes"]) == 4 and r["scenes"][1]["clips"] == ["v10", "v11"] and "start" in r["scenes"][0], "plan_project result shape")
print("FAILS:", fails)
sys.exit(1 if fails else 0)
