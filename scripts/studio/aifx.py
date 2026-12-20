"""✨ AI Effect: choose a look, overlay, motion, transition and title template for every scene of a project.

The small language model (Qwen2.5-3B through dubfit.chat) reads English best, so each scene is given to it as
its title plus a few English mood tags read from the Khmer text with a small keyword table (no translator).
It answers JSON with short aliases (L1, O2, M3 ...) that are mapped back to pack item refs "<pack>/<item>";
every answer is validated, and a deterministic rule-based plan (tags + style) fills anything missing or is used
alone when the model is unavailable or fails.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

MOTIONS = ["zoomin", "zoomout", "panleft", "panright", "drift", "punch", "bounce", "shake", "slam"]
TRANSITIONS = ["dissolve", "dip", "zoom", "slideleft", "slideright", "slideup", "slidedown", "none"]
STYLES = ["auto", "cinematic", "news", "festive", "memory", "promo", "calm"]

# Khmer words -> English mood/topic tags (substring match on the Khmer text)
KM_TAGS: dict[str, list[str]] = {
    "festive": ["ពិធីបុណ្យ", "បុណ្យ", "ចូលឆ្នាំ", "ពិធី", "អបអរ", "ភ្ជុំបិណ្ឌ", "អុំទូក", "រាំ", "កម្មវិធី", "ការលេងសប្បាយ",
                "កាំជ្រួច", "ថ្ងៃកំណើត", "រៀបការ", "មង្គលការ"],
    "memory": ["ប្រវត្តិ", "អនុស្សាវរីយ៍", "បុរាណ", "អតីត", "កាលពីមុន", "ជំនាន់", "ដូនតា", "ប្រាសាទ", "អង្គរ", "សម័យ",
               "ចងចាំ", "នឹករលឹក", "បេតិកភណ្ឌ"],
    "news": ["ព័ត៌មាន", "របាយការណ៍", "រដ្ឋាភិបាល", "ក្រសួង", "ប្រកាស", "សេដ្ឋកិច្ច", "នយោបាយ", "ស្ថិតិ", "ភាគរយ",
             "ព្រឹត្តិការណ៍", "សន្និសីទ"],
    "nature": ["ធម្មជាតិ", "ព្រៃ", "ភ្នំ", "ទឹកជ្រោះ", "ទន្លេ", "សមុទ្រ", "ឆ្នេរ", "ដើមឈើ", "ផ្កា", "សត្វ", "បឹង", "វាលស្រែ",
               "ស្រែ", "កោះ", "មេឃ", "ពពក", "ភ្លៀង"],
    "night": ["យប់", "ពេលយប់", "រាត្រី", "ព្រះចន្ទ", "ផ្កាយ", "ងងឹត", "ភ្លើង"],
    "sad": ["សោកសៅ", "កើតទុក្ខ", "ស្លាប់", "ឈឺ", "ទុក្ខ", "យំ", "គ្រោះថ្នាក់", "បាត់បង់", "ក្រីក្រ", "លំបាក"],
    "happy": ["សប្បាយ", "រីករាយ", "ញញឹម", "សើច", "ស្រឡាញ់", "ស្រលាញ់", "សុភមង្គល", "កុមារ", "ក្មេង", "លេង"],
    "promo": ["លក់", "ផលិតផល", "បញ្ចុះតម្លៃ", "តម្លៃ", "ទិញ", "ហាង", "ប្រូម៉ូសិន", "ពិសេស", "ឥតគិតថ្លៃ", "កម្មង់", "ដុល្លារ",
              "សេវាកម្ម", "អតិថិជន"],
    "energetic": ["កីឡា", "ប្រកួត", "លឿន", "រត់", "ថាមពល", "ឈ្នះ", "បាល់"],
    "calm": ["ស្ងប់", "សមាធិ", "វត្ត", "ព្រះពុទ្ធ", "ធម៌", "សុខភាព", "សម្រាក", "យឺតៗ"],
    "warm": ["គ្រួសារ", "ម្តាយ", "ម្ដាយ", "ឪពុក", "ផ្ទះ", "មិត្ត", "ស្នេហា", "ម្ហូប", "ធ្វើម្ហូប", "អាហារ"],
    "tech": ["បច្ចេកវិទ្យា", "កុំព្យូទ័រ", "ទូរស័ព្ទ", "អ៊ីនធឺណិត", "AI", "កម្មវិធីទូរស័ព្ទ", "ឌីជីថល"],
    "education": ["រៀន", "សាលា", "សិស្ស", "គ្រូ", "ចំណេះដឹង", "មេរៀន", "គន្លឹះ", "វិធី"],
}
EN_TAGS: dict[str, list[str]] = {
    "festive": ["festival", "celebrat", "new year", "party", "wedding", "birthday", "firework", "holiday"],
    "memory": ["history", "memory", "ancient", "temple", "heritage", "past", "old", "remember", "angkor"],
    "news": ["news", "report", "government", "ministry", "economy", "percent", "announce"],
    "nature": ["nature", "forest", "mountain", "waterfall", "river", "sea", "beach", "tree", "flower", "animal", "lake"],
    "night": ["night", "moon", "star", "dark"],
    "sad": ["sad", "death", "loss", "poor", "accident", "cry"],
    "happy": ["happy", "joy", "smile", "fun", "love", "kids", "children"],
    "promo": ["sale", "product", "discount", "price", "buy", "shop", "offer", "free", "order", "customer"],
    "energetic": ["sport", "fast", "run", "win", "energy", "match"],
    "calm": ["calm", "peace", "meditat", "relax", "health", "buddh"],
    "warm": ["family", "mother", "father", "home", "friend", "food", "cook"],
    "tech": ["technology", "computer", "phone", "internet", "digital", " ai "],
    "education": ["learn", "school", "student", "teacher", "lesson", "tips", "how to"],
}
# style -> tags it prefers, motions it cycles through, transitions it uses
STYLE_RULES: dict[str, dict[str, Any]] = {
    "auto": {"tags": [], "motions": ["zoomin", "panright", "zoomout", "panleft", "drift"], "trans": ["dissolve"]},
    "cinematic": {"tags": ["cinematic", "warm", "film"], "motions": ["drift", "zoomin", "panleft", "zoomout", "panright"],
                  "trans": ["dissolve", "dip"]},
    "news": {"tags": ["news", "clean", "corporate"], "motions": ["zoomin", "panright", "panleft", "zoomout"],
             "trans": ["slideleft", "dip"]},
    "festive": {"tags": ["festive", "happy", "energetic", "warm"], "motions": ["punch", "zoomin", "bounce", "panright", "zoomout"],
                "trans": ["zoom", "dissolve"]},
    "memory": {"tags": ["memory", "vintage", "warm", "sad"], "motions": ["zoomin", "drift", "zoomout", "panright"],
               "trans": ["dissolve", "dip"]},
    "promo": {"tags": ["promo", "energetic", "happy", "bold"], "motions": ["punch", "slam", "zoomin", "bounce", "panleft"],
              "trans": ["zoom", "slideleft", "slideup"]},
    "calm": {"tags": ["calm", "nature", "soft"], "motions": ["drift", "zoomin", "panright", "zoomout", "panleft"],
             "trans": ["dissolve"]},
}
# tag of a scene -> what fits it, used when the style is "auto"
TAG_MOTIONS = {"energetic": "punch", "promo": "punch", "festive": "zoomin", "news": "panright", "memory": "zoomin",
               "sad": "drift", "calm": "drift", "nature": "panright", "night": "zoomout"}
TAG_TRANS = {"news": "slideleft", "festive": "zoom", "promo": "zoom", "memory": "dissolve", "sad": "dip", "calm": "dissolve"}
CHAPTER_RE = re.compile(r"^\s*(chapter|part|section|ជំពូក|ផ្នែក|ភាគ|មេរៀន|[0-9០-៩]+[.)៖:])", re.I)


# ------------------------------------------------------------------ reading the project
def _main_track(project: dict[str, Any]) -> str | None:
    clips = project.get("clips") or []
    for t in reversed(project.get("tracks") or []):
        if t.get("kind") == "video" and any(c.get("track") == t.get("id") and c.get("type") in ("video", "image")
                                            and c.get("enabled", True) is not False for c in clips):
            return t["id"]
    return None


def scenes_from_project(project: dict[str, Any]) -> list[dict[str, Any]]:
    """Scenes of the main (bottom-most used) video track: its clips grouped by the title clip over them (one
    title = one scene, as Text/Document -> video builds them), else one clip per scene (very short clips join
    the one before). Each scene gets the caption text and title text it overlaps."""
    clips = [c for c in project.get("clips") or [] if c.get("enabled", True) is not False]
    tid = _main_track(project)
    if not tid:
        return []
    tracks = {t["id"]: t for t in project.get("tracks") or []}
    vis = sorted((c for c in clips if c.get("track") == tid and c.get("type") in ("video", "image")),
                 key=lambda c: float(c.get("start") or 0))
    texts = [c for c in clips if c.get("type") == "text" and str(c.get("text") or "").strip()]
    caps = [c for c in texts if tracks.get(c.get("track"), {}).get("subtitle")]
    titles = sorted((c for c in texts if not tracks.get(c.get("track"), {}).get("subtitle")),
                    key=lambda c: float(c.get("start") or 0))

    def span(c: dict[str, Any]) -> tuple[float, float]:
        s = float(c.get("start") or 0)
        return s, s + float(c.get("dur") or 0)

    groups: list[list[dict[str, Any]]] = []
    for c in vis:
        s, e = span(c)
        mid = (s + e) / 2
        key = next((i for i, t in enumerate(titles) if span(t)[0] - 0.05 <= mid <= span(t)[1] + 0.05), None)
        prev = groups[-1] if groups else None
        if prev is not None:
            pk = prev[0].get("_title")
            if key is not None and key == pk:
                prev.append({**c, "_title": key})
                continue
            if key is None and pk is None and e - s < 1.5:  # a flash of a picture joins the scene before it
                prev.append({**c, "_title": key})
                continue
        groups.append([{**c, "_title": key}])

    out = []
    for g in groups:
        s, e = span(g[0])[0], max(span(c)[1] for c in g)
        over = lambda t: span(t)[0] < e - 0.05 and span(t)[1] > s + 0.05  # noqa: E731
        cap = " ".join(str(t["text"]).strip() for t in sorted(caps, key=lambda t: float(t.get("start") or 0)) if over(t))
        tt = [str(t["text"]).strip() for t in titles if over(t)]
        out.append({"start": round(s, 3), "end": round(e, 3), "clips": [c["id"] for c in g],
                    "title": re.sub(r"\s+", " ", tt[0]) if tt else "", "text": re.sub(r"\s+", " ", cap)[:400],
                    "has_title_clip": bool(tt)})
    return out


def tags_of(text: str) -> list[str]:
    """English mood tags read from Khmer (keyword table) or English text, most hits first."""
    low = f" {text.lower()} "
    hits: dict[str, int] = {}
    for tag, words in KM_TAGS.items():
        n = sum(text.count(w) for w in words)
        if n:
            hits[tag] = hits.get(tag, 0) + n
    for tag, words in EN_TAGS.items():
        n = sum(low.count(w) for w in words)
        if n:
            hits[tag] = hits.get(tag, 0) + n
    return [t for t, _ in sorted(hits.items(), key=lambda x: -x[1])][:4]


def _latin(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\x20-\x7e]", " ", text or "")).strip()


# ------------------------------------------------------------------ the pack catalog
def items_from_packs(packs_dir: Path) -> list[dict[str, Any]]:
    """Installed pack items as {ref, kind, name, tags, effect} (resources/packs/<id>/pack.json)."""
    out: list[dict[str, Any]] = []
    if not packs_dir.is_dir():
        return out
    for pj in sorted(packs_dir.glob("*/pack.json")):
        try:
            p = json.loads(pj.read_text(encoding="utf-8"))
        except Exception:
            continue
        pid = str(p.get("id") or pj.parent.name)
        for it in p.get("items") or []:
            if isinstance(it, dict) and it.get("id") and it.get("kind") in ("effect", "lut", "overlay", "mogrt"):
                out.append(norm_item({**it, "ref": f"{pid}/{it['id']}"}))
    return out


def norm_item(it: dict[str, Any]) -> dict[str, Any]:
    tags = it.get("tags") or []
    if isinstance(tags, str):
        tags = re.split(r"[,\s]+", tags)
    eff = it.get("effect") if isinstance(it.get("effect"), dict) else {}
    return {"ref": str(it.get("ref") or ""), "kind": str(it.get("kind") or ""), "name": str(it.get("name") or it.get("id") or ""),
            "tags": [str(t).lower().strip() for t in tags if str(t).strip()][:8], "effect": eff}


def _looks(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Effect items that change the picture's colour (fx or lut) count as looks; motion-only presets don't, and
    looks that bring their own overlay are left out (applied to every clip they would lay one overlay over the
    whole video, breaking the "overlays on at most ~1/3 of the scenes" rule)."""
    out = []
    for it in items:
        if it["kind"] == "lut":
            out.append(it)
        elif it["kind"] == "effect":
            e = it.get("effect") or {}
            if e.get("overlay"):
                continue
            if e.get("fx") or e.get("lut") or not (e.get("motion") or e.get("transition")):
                out.append(it)
    return out


# ------------------------------------------------------------------ rule-based plan (also the fallback)
def _score(tags: list[str], want: list[str], name: str = "") -> float:
    s = 0.0
    for i, w in enumerate(want):
        if w in tags or (w and w in name.lower()):
            s += 1.0 / (1 + i * 0.3)
    return s


def _best(cands: list[dict[str, Any]], want: list[str], salt: int = 0, strong: list[str] | None = None) -> dict[str, Any] | None:
    """Best tag match; `strong` tags (the chosen style) count three times."""
    if not cands:
        return None
    sc = lambda it: _score(it["tags"], want, it["name"]) + 3 * _score(it["tags"], strong or [])  # noqa: E731
    ranked = sorted(enumerate(cands), key=lambda x: (-sc(x[1]), (x[0] + salt) % len(cands)))
    return ranked[0][1]


def _video_tags(scenes: list[dict[str, Any]], style: str) -> list[str]:
    st = STYLE_RULES.get(style, STYLE_RULES["auto"])["tags"]
    count: dict[str, int] = {}
    for s in scenes:
        for t in s.get("tags") or []:
            count[t] = count.get(t, 0) + 1
    seen = [t for t, _ in sorted(count.items(), key=lambda x: -x[1])]
    return list(dict.fromkeys(st + seen))


def fallback(scenes: list[dict[str, Any]], items: list[dict[str, Any]], style: str = "auto") -> list[dict[str, Any]]:
    style = style if style in STYLE_RULES else "auto"
    rules = STYLE_RULES[style]
    looks = _looks(items)
    overlays = [i for i in items if i["kind"] == "overlay"]
    mogrts = [i for i in items if i["kind"] == "mogrt"]
    vtags = _video_tags(scenes, style)
    stags = rules["tags"]
    look = _best(looks, vtags + ["cinematic", "warm"], 0, stags)
    out = []
    n = len(scenes)
    max_ov = max(1, n // 3) if overlays else 0
    used_ov = 0
    for i, s in enumerate(scenes):
        tags = s.get("tags") or []
        # motion: the scene's mood if it has one (auto), else the style's cycle
        motion = rules["motions"][i % len(rules["motions"])]
        if style == "auto":
            for t in tags:
                if t in TAG_MOTIONS:
                    motion = TAG_MOTIONS[t]
                    break
        trans = "none" if i == 0 else rules["trans"][i % len(rules["trans"])]
        if style == "auto" and i > 0:
            trans = next((TAG_TRANS[t] for t in tags if t in TAG_TRANS), trans)
        # overlay: on scenes whose mood matches an overlay, spread out (at most ~1/3 of the scenes)
        ov = None
        if overlays and used_ov < max_ov and (i % 3 == 1 or n <= 2 and i == 0):
            cand = _best(overlays, tags + vtags, i, stags)
            if cand and (_score(cand["tags"], tags + vtags, cand["name"]) > 0 or i == 1):
                ov = cand
                used_ov += 1
        title = None
        if mogrts and (i == 0 or _chapter(s)):
            # openers/chapters only (no end cards, subscribe buttons, tickers); the kind of template weighs most
            fit = [m for m in mogrts if not {"ending", "cta", "thanks", "social", "ticker"} & set(m["tags"])] or mogrts
            kind = ["title", "opener"] if i == 0 else ["chapter", "title"]
            title = _best(fit, stags + vtags, i, kind) if any(set(kind) & set(m["tags"]) for m in fit) else \
                _best(fit, kind + vtags, i, stags)
        why = ", ".join(tags[:3]) or "general"
        out.append({"look": look["ref"] if look else None, "overlay": ov["ref"] if ov else None, "motion": motion,
                    "transition": trans, "title": title["ref"] if title else None,
                    "reason": f"rule · {style} · {why}"})
    return _vary(out, scenes, items, style)


def _chapter(s: dict[str, Any]) -> bool:
    return bool(CHAPTER_RE.match(s.get("title") or ""))


def _vary(plan: list[dict[str, Any]], scenes: list[dict[str, Any]], items: list[dict[str, Any]], style: str) -> list[dict[str, Any]]:
    """House rules on any plan: no same motion twice in a row, overlays on at most ~1/3 of the scenes (never two
    in a row), title templates only on the first and chapter-like scenes, no transition into the first scene."""
    rules = STYLE_RULES.get(style, STYLE_RULES["auto"])
    n = len(plan)
    max_ov = max(1, n // 3)
    max_titles = 1 + max(0, n // 4)
    ov_used = titles = 0
    for i, p in enumerate(plan):
        if i > 0 and p["motion"] == plan[i - 1]["motion"]:
            cyc = rules["motions"] + [m for m in MOTIONS[:5] if m not in rules["motions"]]
            p["motion"] = next(m for m in cyc[(i % len(cyc)):] + cyc if m != plan[i - 1]["motion"])
        if p["overlay"]:
            if ov_used >= max_ov or (i > 0 and plan[i - 1]["overlay"]):
                p["overlay"] = None
            else:
                ov_used += 1
        if p["title"]:
            if (i > 0 and not _chapter(scenes[i])) or titles >= max_titles:
                p["title"] = None
            else:
                titles += 1
        if i == 0:
            p["transition"] = "none"
    return plan


# ------------------------------------------------------------------ the language model
SYSTEM = (
    "You are a video editor. For a narrated slideshow video, choose visual effects for every scene. "
    "Use ONLY the ids listed. Reply with JSON only: "
    '{{"look": look id for the whole video, "scenes": [{{"n": scene number, "overlay": overlay id or "none", '
    '"motion": one of {motions}, "transition": one of {trans}, "title": title id or "none", "why": 3-6 words}}]}}. '
    "Rules: one look fits the mood of the whole video. Overlays only where they fit the mood, at most one scene "
    "in three. Never the same motion on two scenes in a row. Calm or sad scenes: slow motions (zoomin, zoomout, "
    "drift, panleft, panright) and dissolve; energetic, promo or festive scenes may use punch, bounce, slam, zoom. "
    "Title templates only for scene 1 and scenes that start a new chapter. Scene 1 has transition none."
)


def _catalog_lines(items: list[dict[str, Any]]) -> tuple[list[str], dict[str, str]]:
    def varied(its: list[dict[str, Any]], n: int) -> list[dict[str, Any]]:
        seen: dict[tuple, int] = {}
        out = []
        for it in its:
            k = tuple(sorted(it["tags"]))
            seen[k] = seen.get(k, 0) + 1
            if seen[k] <= 2:
                out.append(it)
        return out[:n]

    groups = [("L", "Looks (color)", varied(_looks(items), 14)),
              ("O", "Overlays", varied([i for i in items if i["kind"] == "overlay"], 12)),
              ("T", "Title templates", varied([i for i in items if i["kind"] == "mogrt"], 10))]
    lines, alias = [], {}
    for pre, label, its in groups:
        if not its:
            continue
        lines.append(f"{label}:")
        for k, it in enumerate(its, 1):
            a = f"{pre}{k}"
            alias[a] = it["ref"]
            nm = _latin(it["name"])[:28]
            lines.append(f"  {a}: {', '.join(it['tags'][:5]) or 'general'}" + (f" ({nm})" if nm else ""))
    return lines, alias


def _scene_line(i: int, s: dict[str, Any]) -> str:
    gist = ", ".join(s.get("tags") or []) or "general"
    title = _latin(s.get("title") or "")[:50]
    en = _latin(s.get("text") or "")[:60]
    bits = [f"{i + 1}. mood: {gist}"]
    if title:
        bits.append(f"title: {title}")
    if en and len(en) > 8:
        bits.append(f"words: {en}")
    if _chapter(s):
        bits.append("starts a chapter")
    bits.append(f"{s['end'] - s['start']:.0f}s")
    return " | ".join(bits)


def _parse(raw: str) -> dict[str, Any]:
    m = re.search(r"\{.*\}", raw or "", re.S)
    if not m:
        return {}
    txt = m.group(0)
    for attempt in (txt, re.sub(r",\s*([\]}])", r"\1", txt)):
        try:
            d = json.loads(attempt)
            return d if isinstance(d, dict) else {}
        except Exception:
            continue
    return {}


def _pick(v: Any, alias: dict[str, str], prefix: str) -> str | None | bool:
    """Alias or ref -> ref; "none" -> None; anything else -> False (invalid)."""
    if v is None:
        return None
    s = str(v).strip().strip('"')
    if s.lower() in ("", "none", "null", "no", "-"):
        return None
    if s.upper() in alias and s.upper().startswith(prefix):
        return alias[s.upper()]
    m = re.match(rf"^({prefix}\d+)\b", s.upper())
    if m and m.group(1) in alias:
        return alias[m.group(1)]
    if s in alias.values():
        return s
    return False


def plan(scenes: list[dict[str, Any]], items: list[dict[str, Any]], style: str = "auto",
         job: dict[str, Any] | None = None, use_model: bool = True) -> list[dict[str, Any]]:
    """One {look, overlay, motion, transition, title, reason} per scene."""
    style = style if style in STYLE_RULES else "auto"
    items = [norm_item(i) for i in items or [] if isinstance(i, dict)]
    items = [i for i in items if i["ref"] and i["kind"] in ("effect", "lut", "overlay", "mogrt")]
    for s in scenes:
        s.setdefault("tags", tags_of(f"{s.get('title', '')} {s.get('text', '')}"))
    base = fallback(scenes, items, style)
    if not scenes or not use_model:
        return base
    if job is not None:
        job.update(stage="llm", progress=0.1)
    lines, alias = _catalog_lines(items)
    looks = {alias[a] for a in alias if a.startswith("L")}
    sysmsg = SYSTEM.format(motions="/".join(MOTIONS), trans="/".join(TRANSITIONS))
    style_line = "Style wanted: " + (style if style != "auto" else "choose from the content") + "."
    model_look: str | None = None
    got: dict[int, dict[str, Any]] = {}
    try:
        for k in range(0, len(scenes), 8):
            if job is not None and job.get("cancel"):
                break
            part = scenes[k:k + 8]
            user = "\n".join([style_line, *lines, f"Scenes ({len(scenes)} in the video):",
                              *(_scene_line(k + j, s) for j, s in enumerate(part)),
                              (f"Use the look {next((a for a, r in alias.items() if r == model_look), '')}." if model_look else "")])
            import dubfit as DF
            lo = 0.1 + 0.85 * k / len(scenes)
            with DF.progress_span(job, lo, 0.1 + 0.85 * min(1.0, (k + len(part)) / len(scenes)), "🎬 Choosing looks"):
                raw = DF.chat(sysmsg, user, max_new_tokens=70 * len(part) + 60)
            d = _parse(raw)
            lk = _pick(d.get("look"), alias, "L")
            if lk and lk in looks and model_look is None:
                model_look = lk
            for j, sc in enumerate(d.get("scenes") or []):
                if not isinstance(sc, dict):
                    continue
                try:
                    n = int(str(sc.get("n") or sc.get("scene") or (k + j + 1)).strip()) - 1
                except ValueError:
                    n = k + j
                if k <= n < k + len(part):
                    got[n] = sc
            if job is not None:
                job["progress"] = 0.1 + 0.85 * min(1.0, (k + len(part)) / len(scenes))
    except Exception as exc:  # model missing, out of memory ...: the rule plan stands
        if job is not None:
            job["llm_error"] = str(exc)[:200]
    if not got and not model_look:
        return base
    out = []
    for i, b in enumerate(base):
        sc = got.get(i) or {}
        p = dict(b)
        used = []
        if model_look:
            p["look"] = model_look
        ov = _pick(sc.get("overlay"), alias, "O")
        if ov is not False and "overlay" in sc:
            p["overlay"] = ov
            used.append("overlay")
        ti = _pick(sc.get("title"), alias, "T")
        if ti is not False and "title" in sc:
            p["title"] = ti
        mo = str(sc.get("motion") or "").strip().lower()
        if mo in MOTIONS:
            p["motion"] = mo
            used.append("motion")
        tr = str(sc.get("transition") or "").strip().lower().replace(" ", "")
        if tr in TRANSITIONS:
            p["transition"] = tr
            used.append("transition")
        why = re.sub(r"\s+", " ", str(sc.get("why") or "")).strip()[:60]
        mood = ", ".join((scenes[i].get("tags") or [])[:3])
        p["reason"] = (f"AI · {why}" if why else "AI") + (f" · {mood}" if mood else "") if sc else b["reason"]
        if sc and len(used) < 2:
            p["reason"] += " (+rule)"
        out.append(p)
    return _vary(out, scenes, items, style)


def plan_project(project: dict[str, Any] | None, scenes: list[dict[str, Any]] | None, items: list[dict[str, Any]],
                 style: str = "auto", job: dict[str, Any] | None = None, use_model: bool = True) -> dict[str, Any]:
    sc = scenes if scenes is not None else scenes_from_project(project or {})
    sc = [dict(s) for s in sc if isinstance(s, dict)]
    for s in sc:
        s["start"], s["end"] = float(s.get("start") or 0), float(s.get("end") or 0)
        s.setdefault("clips", [])
        s.setdefault("title", "")
        s.setdefault("text", "")
    p = plan(sc, items, style, job, use_model)
    res = []
    for s, q in zip(sc, p):
        res.append({"start": s["start"], "end": s["end"], "clips": s["clips"], "title_text": s["title"],
                    "text": s["text"][:200], "tags": s.get("tags") or [], **q})
    return {"scenes": res, "style": style}
