"""P0 AI Script Writer helpers (additive).

Provides real, testable logic for:
- structured script normalization
- scene splitting
- character detection
- auto/manual voice assignment

Heavy LLM calls are optional; deterministic fallbacks keep this usable.
"""
from __future__ import annotations

import re
import uuid
from typing import Any

_DIALOGUE_RE = re.compile(r"^(?![^:៖]*\bhttps?:)\s*([A-Za-z\u1780-\u17FF][A-Za-z\u1780-\u17FF\s]{0,28}?)[\s]*[:：]\s*(.+?)\s*$")
_NARRATOR_NAMES = {"narrator", "អ្នកនិទាន", "និទានការ", "narration", "voiceover"}


def _uid(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def _clean(text: str) -> str:
    text = str(text or "").replace("\u200b", "").replace("\u200c", "").replace("\u200d", "").replace("\ufeff", "")
    return re.sub(r"\s+", " ", text).strip()


def split_scenes_from_text(text: str, max_chars: int = 260) -> list[str]:
    """Split plain script text into scene-sized chunks (deterministic)."""
    raw = (text or "").replace("\r\n", "\n").strip()
    if not raw:
        return []
    # explicit scene separators / blank lines first
    blocks = [b.strip() for b in re.split(r"\n\s*\n+|\n(?=Scene\s+\d+|ឈុត\s+\d+)", raw, flags=re.I) if b.strip()]
    if len(blocks) == 1:
        # split by sentence-ish punctuation
        parts = [p.strip() for p in re.split(r"(?<=[។!?\.])\s+", blocks[0]) if p.strip()]
        blocks = []
        buf = ""
        for p in parts:
            if buf and len(buf) + 1 + len(p) > max_chars:
                blocks.append(buf.strip())
                buf = p
            else:
                buf = (buf + " " + p).strip()
        if buf:
            blocks.append(buf)
    return blocks[:20]


def parse_dialogue_lines(text: str) -> list[dict[str, str]]:
    """Parse 'Name: line' dialogue; lines without speaker become Narrator."""
    lines: list[dict[str, str]] = []
    for raw in str(text or "").replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            continue
        m = _DIALOGUE_RE.match(line)
        if m:
            speaker = _clean(m.group(1))
            said = _clean(m.group(2))
            if speaker and said:
                lines.append({"speaker": speaker, "text": said})
                continue
        lines.append({"speaker": "Narrator", "text": _clean(line)})
    return [x for x in lines if x["text"]]


def detect_characters(scenes: list[dict[str, Any]], script: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Detect characters from dialogue/narration (real rule-based extraction)."""
    found: dict[str, dict[str, Any]] = {}

    def ensure(name: str, role_hint: str = "supporting") -> dict[str, Any]:
        key = name.strip().lower()
        is_narrator = key in _NARRATOR_NAMES
        if is_narrator:  # "Narrator", "អ្នកនិទាន"… are one person with one voice
            key = "narrator"
        if key in found:
            return found[key]
        role = "narrator" if is_narrator else role_hint
        gender = _guess_gender(name)
        age_group = "adult"
        if is_narrator:
            gender = gender or "neutral"
        char = {
            "id": _uid("char"),
            "name": "អ្នកនិទាន" if is_narrator and re.search(r"[\u1780-\u17FF]", name) else name,
            "gender": gender or "neutral",
            "age_group": age_group,
            "role": role,
            "personality": "calm and clear" if is_narrator else "",
            "appearance": "",
            "clothing": "",
            "voice_profile": "",
            "reference_image": "",
            "description_prompt": "",
        }
        found[key] = char
        return char

    # narrator always present
    ensure("អ្នកនិទាន", "narrator")

    order: list[str] = []
    for sc in scenes or []:
        for d in (sc.get("dialogue") or []):
            speaker = _clean(d.get("speaker", ""))
            text = _clean(d.get("text", ""))
            if not speaker or not text:
                continue
            ch = ensure(speaker, "supporting")
            if ch["id"] not in order:
                order.append(ch["id"])
            if ch["role"] != "narrator" and not ch["description_prompt"]:
                ch["description_prompt"] = f"Khmer story character named {ch['name']}, consistent appearance across scenes."

    # promote first non-narrator to main character
    promoted = False
    for cid in order:
        for ch in found.values():
            if ch["id"] == cid and ch["role"] == "supporting" and not promoted:
                ch["role"] = "main"
                promoted = True
                break
        if promoted:
            break

    # stable order: narrator, main, supporting, others
    role_rank = {"narrator": 0, "main": 1, "supporting": 2, "antagonist": 3, "background": 4}
    chars = list(found.values())
    chars.sort(key=lambda c: (role_rank.get(c.get("role"), 9), c.get("name", "")))
    return chars


def _guess_gender(name: str) -> str:
    n = name.lower()
    female_markers = ["srey", "neang", "yeay", "granny", "mother", "girl", "woman", "female", "ស្រី", "អ្នកស្រី", "យាយ", "ម្ដាយ", "ម៉ែ", "នាង"]
    male_markers = ["ta", "lok", "grandpa", "father", "boy", "man", "male", "ប្រុស", "លោក", "តា", "ឪពុក", "ប៉ា"]
    if any(m in n for m in female_markers):
        return "female"
    if any(m in n for m in male_markers):
        return "male"
    return ""


def _age_from_voice(age: str) -> str:
    return {"child": "child", "young": "young_adult", "adult": "adult", "senior": "elderly"}.get(age, "adult")


def apply_manual_assignments(auto: list[dict[str, Any]], manual: dict[str, str]) -> list[dict[str, Any]]:
    """manual maps character_id -> voice_id. Keeps auto values for others."""
    out = []
    for a in auto:
        na = dict(a)
        vid = manual.get(str(a.get("character_id")))
        if vid:
            na["voice_id"] = vid
            na["mode"] = "manual"
        out.append(na)
    return out


def auto_assign_voices(characters: list[dict[str, Any]], voice_library: list[dict[str, Any]], language: str = "km") -> list[dict[str, Any]]:
    """Auto-assign a voice per character using gender/age/role heuristics."""
    assignments: list[dict[str, Any]] = []
    used: set[str] = set()

    def pick(pred, fallback_pred=None):
        for v in voice_library:
            vid = str(v.get("id"))
            if vid in used:
                continue
            if pred(v):
                used.add(vid)
                return v
        if fallback_pred:
            for v in voice_library:
                vid = str(v.get("id"))
                if vid in used:
                    continue
                if fallback_pred(v):
                    used.add(vid)
                    return v
        for v in voice_library:
            vid = str(v.get("id"))
            if vid not in used:
                used.add(vid)
                return v
        return voice_library[0] if voice_library else None

    for ch in characters:
        role = ch.get("role")
        gender = ch.get("gender") or "neutral"
        age = ch.get("age_group") or "adult"
        age_map = {"child": "child", "young_adult": "young", "adult": "adult", "elderly": "senior"}
        want_age = age_map.get(age, "adult")

        if role == "narrator":
            v = pick(lambda x: x.get("age") in ("senior", "adult") and x.get("gender") == "male",
                     lambda x: x.get("age") in ("senior", "adult"))
        else:
            v = pick(lambda x: (gender == "neutral" or x.get("gender") == gender) and x.get("age") == want_age,
                     lambda x: (gender == "neutral" or x.get("gender") == gender))

        assignments.append({
            "character_id": ch.get("id"),
            "character_name": ch.get("name"),
            "voice_id": (v or {}).get("id", ""),
            "voice_name": (v or {}).get("name", ""),
            "mode": "auto",
            "style": "narration" if role == "narrator" else "storytelling",
            "speed": 1.0,
            "pitch": 0.0,
            "emotion": "calm" if role == "narrator" else "neutral",
            "language": language,
        })
    return assignments


def build_scenes_from_scriptgen(result: dict[str, Any], default_duration: float = 8.0) -> list[dict[str, Any]]:
    scenes: list[dict[str, Any]] = []
    raw_scenes = result.get("scenes") or []
    total_words = sum(len(str(s.get("en") or s.get("text") or "").split()) for s in raw_scenes) or 1
    target_total = max(15.0, float(result.get("duration_sec") or 60))
    for i, s in enumerate(raw_scenes, start=1):
        raw = str(s.get("text") or "")
        text = _clean(raw)
        title = _clean(s.get("title") or "") or f"Scene {i}"
        dialogue = parse_dialogue_lines(raw)
        # if no explicit speaker markers, treat as narrator narration
        if dialogue and all(d["speaker"] == "Narrator" for d in dialogue):
            narration = " ".join(d["text"] for d in dialogue)
            dialogue_out = [{"speaker": "អ្នកនិទាន", "text": narration}] if narration else []
        else:
            narration = " ".join(d["text"] for d in dialogue if d["speaker"] == "Narrator")
            dialogue_out = [
                {"speaker": "អ្នកនិទាន" if d["speaker"].strip().lower() in _NARRATOR_NAMES else d["speaker"], "text": d["text"]}
                for d in dialogue]
        words = len(str(s.get("en") or s.get("text") or "").split())
        dur = max(3.0, round(target_total * words / total_words, 2))
        scenes.append({
            "id": _uid("scene"),
            "number": i,
            "title": title,
            "description": text[:220],
            "narration": narration or text,
            "dialogue": dialogue_out,
            "action": "",
            "environment": "",
            "emotion": "neutral",
            "camera_angle": "medium shot",
            "camera_movement": "slow zoom in",
            "lighting": "soft natural light",
            "duration_sec": dur,
            "visual_prompt": _clean(s.get("visual") or title),
            "transition": "dissolve",
            "status": "draft",
        })
    return scenes


def normalize_script_result(topic: str, result: dict[str, Any], tone: str, duration_sec: float) -> dict[str, Any]:
    scenes = build_scenes_from_scriptgen({**result, "duration_sec": duration_sec}, default_duration=max(4.0, duration_sec / max(1, len(result.get("scenes") or [1]))))
    raw_text = result.get("text") or "\n\n".join(s.get("text", "") for s in (result.get("scenes") or []))
    intro = scenes[0]["narration"] if scenes else ""
    ending = scenes[-1]["narration"] if scenes else ""
    return {
        "title": _clean(result.get("title") or topic)[:120],
        "topic": _clean(topic),
        "source_text": "",
        "introduction": intro,
        "ending": ending,
        "moral_lesson": "" if tone not in ("story", "educational", "motivation") else "",
        "raw_text": raw_text,
        "scenes": scenes,
        "meta": {
            "topic_en": result.get("topic_en", ""),
            "lang": result.get("lang", "km"),
            "tone": tone,
            "duration_sec": duration_sec,
            "provider": result.get("provider", "local-scriptgen"),
        },
    }


_UNIT_SPLIT = re.compile(r"(?<=[។៕!?！？。])\s*|(?<=\.)\s+")


def scenes_from_source(text: str, duration_sec: float = 60) -> list[str]:
    """Split the user's own text into scenes: blank-line blocks if the text has them, otherwise sentences
    grouped evenly into about one scene per 9 seconds. Dialogue lines ("Name: ...") stay whole lines."""
    raw = (text or "").replace("\r\n", "\n").strip()
    if not raw:
        return []
    blocks = [b.strip() for b in re.split(r"\n\s*\n+", raw) if b.strip()]
    if len(blocks) >= 2:
        return blocks[:20]
    units: list[str] = []
    for line in raw.split("\n"):
        line = line.strip()
        if not line:
            continue
        if _DIALOGUE_RE.match(line):
            # a conversation stays in one scene: join it to the dialogue line just before
            if units and _DIALOGUE_RE.match(units[-1].split("\n")[-1]):
                units[-1] += "\n" + line
            else:
                units.append(line)
        else:
            units.extend(u.strip() for u in _UNIT_SPLIT.split(line) if u and u.strip())
    if not units:
        return []
    want = max(1, min(14, round(float(duration_sec or 60) / 9), len(units)))
    total = sum(len(u) for u in units)
    out: list[list[str]] = [[]]
    done = 0
    for u in units:
        # start a new scene once this one holds its share of the text
        if out[-1] and len(out) < want and done >= total * len(out) / want:
            out.append([])
        out[-1].append(u)
        done += len(u)
    sep = lambda us: "\n".join(us) if any(_DIALOGUE_RE.match(x.split("\n")[0]) for x in us) else " ".join(us)
    return [sep(us) for us in out if us]


def structure_from_text(text: str, *, title: str = "", topic: str = "", tone: str = "educational",
                        duration_sec: float = 60, lang: str = "km") -> dict[str, Any]:
    """Deterministic structuring (no LLM)."""
    topic = _clean(topic) or _clean(title) or _clean(text)[:60] or "Untitled"
    blocks = scenes_from_source(text, duration_sec)
    if not blocks:
        blocks = [topic]
    fake = {
        "title": title or topic,
        "scenes": [{"title": f"Scene {i+1}", "text": b, "visual": topic[:50]} for i, b in enumerate(blocks)],
        "text": "\n\n".join(blocks),
        "lang": lang,
        "provider": "deterministic",
    }
    out = normalize_script_result(topic, fake, tone, duration_sec)
    out["source_text"] = text or ""
    return out


def generate_script(topic: str, *, lang: str = "km", duration_sec: float = 60, tone: str = "educational",
                    source_text: str = "", title: str = "", use_ai: bool = True,
                    job: dict[str, Any] | None = None) -> dict[str, Any]:
    """Generate/structure a script. Uses local scriptgen when available, else deterministic fallback."""
    topic = _clean(topic) or _clean(title) or "Untitled"
    source_text = (source_text or "").strip()
    lang = resolve_language(lang, source_text, topic, title)  # "auto": the text's own main language
    if source_text or not use_ai:
        # the user gave the story: keep their own words, split into scenes; the AI only adds details
        out = structure_from_text(source_text or topic, title=title, topic=topic, tone=tone,
                                  duration_sec=duration_sec, lang=lang)
        if use_ai:
            enrich_with_ai(out, job=job)
        return out
    try:
        import scriptgen
        result = scriptgen.write(topic, lang=lang, seconds=float(duration_sec), tone=tone, job=job)
        result["provider"] = "local-qwen-scriptgen"
        out = normalize_script_result(topic, result, tone, duration_sec)
        if title:
            out["title"] = _clean(title)
        if source_text:
            out["source_text"] = source_text
        return out
    except Exception as e:
        if str(e) == "cancelled":
            raise
        out = structure_from_text(source_text or topic, title=title, topic=topic, tone=tone, duration_sec=duration_sec, lang=lang)
        out.setdefault("meta", {})["fallback_reason"] = f"llm_unavailable: {e.__class__.__name__}"
        return out


# ---------------------------------------------------------------- setup suggestions from the source text

_KM_RE = re.compile(r"[\u1780-\u17ff\u19e0-\u19ff]")
_HAN_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_SRT_RE = re.compile(r"\d\d:\d\d:\d\d[,.]\d{1,3}\s*-->|^\s*\[?\d{1,2}:\d\d(?::\d\d)?\]?\s", re.M)
_SENT_END = re.compile(r"(?<=[។៕!?！？。])\s*|(?<=\.)\s+")
PROJECT_TYPES = ("story_to_video", "auto_editor", "dubbing")


def detect_languages(text: str) -> list[str]:
    """Which of the auto-read languages (km / en / zh) the text uses, most used first."""
    counts = {"km": len(_KM_RE.findall(text or "")), "zh": len(_HAN_RE.findall(text or "")),
              "en": len(_LATIN_RE.findall(text or ""))}
    # a few Latin letters (an acronym, a brand) don't make a text English
    total = sum(counts.values()) or 1
    # one Han character is a whole word, so two of them already count as Chinese
    found = [k for k, n in counts.items() if n and (n / total >= 0.04 or n >= 12 or (k == "zh" and n >= 2))]
    return sorted(found, key=lambda k: -counts[k])


def resolve_language(lang: str, *texts: str) -> str:
    """'auto' -> the main language of the given text (km if it has much Khmer, else en)."""
    if lang and lang != "auto":
        return lang
    langs = detect_languages(" ".join(t for t in texts if t))
    return "km" if not langs or langs[0] == "km" else ("zh" if langs[0] == "zh" else "en")


def _short(text: str, limit: int) -> str:
    text = _clean(text).strip(" -–—:;,.。.,")
    if len(text) <= limit:
        return text
    cut = text[:limit]
    sp = max(cut.rfind(" "), cut.rfind("\u200b"))
    return (cut[:sp] if sp > limit * 0.5 else cut).rstrip(" ,;:") + "…"


def suggest_setup(source_text: str) -> dict[str, Any]:
    """Quick suggestions for the Project step, worked out from the source text alone (no AI)."""
    src = str(source_text or "").strip()
    if not src:
        return {}
    lines = [l.strip() for l in src.splitlines() if l.strip()]
    first = lines[0] if lines else ""
    is_subs = bool(_SRT_RE.search(src))
    if is_subs:  # skip numbers / timestamps in a subtitle file
        lines = [l for l in lines if not re.fullmatch(r"\d+", l) and "-->" not in l]
        first = lines[0] if lines else first
    # a short first line without an end mark reads like a heading -> the title
    heading = len(first) <= 90 and not re.search(r"[។៕!?！？。.]$", first) and len(lines) > 1
    sents = [x for x in _SENT_END.split(" ".join(lines)) if x.strip()]
    title = _short(first if heading else (sents[0] if sents else first), 70)
    # the topic: the first sentence after the title (the title itself if there is nothing more)
    rest = [l for l in lines[1:]] if heading else []
    body_sents = [x for x in _SENT_END.split(" ".join(rest)) if x.strip()] if heading else sents[1:]
    topic = _short(body_sents[0] if body_sents else title, 110)
    langs = detect_languages(src)
    language = "auto" if len(langs) != 1 else langs[0]
    return {
        "title": title,
        "topic": topic,
        "name": _short(title, 48),
        "project_type": "dubbing" if is_subs else "story_to_video",
        "language": language,
        "languages": langs,
        "source": "text",
    }


SUGGEST_SYSTEM = (
    "You read the source text of a video and suggest its project setup. Reply with JSON only: "
    '{"name": "short project name (max 6 words)", "title": "catchy video title (max 12 words)", '
    '"topic": "one sentence on what the video is about", '
    '"project_type": "story_to_video | auto_editor | dubbing"}. '
    "Write name, title and topic in the same language as the source text (if it mixes languages, use its main one). "
    "project_type: dubbing for subtitles or a transcript to translate, auto_editor for a list of shots or clips to cut, "
    "otherwise story_to_video."
)


def suggest_setup_ai(source_text: str, job: dict[str, Any] | None = None) -> dict[str, Any]:
    """Better suggestions from the AI (Bionic, else the local model); falls back to suggest_setup()."""
    import json
    base = suggest_setup(source_text)
    if not base:
        return base
    try:
        import dubfit as DF
        with DF.progress_span(job, 0.05, 0.95, "✨ Reading the source text"):
            raw = DF.chat(SUGGEST_SYSTEM, _short(source_text, 3000), max_new_tokens=260)
        m = re.search(r"\{.*\}", raw or "", re.S)
        d = json.loads(m.group(0)) if m else {}
    except Exception as e:
        if str(e) == "cancelled":
            raise
        return {**base, "ai_error": e.__class__.__name__}
    if not isinstance(d, dict):
        d = {}
    out = dict(base)
    for key, limit in (("name", 48), ("title", 90), ("topic", 160)):
        v = _short(str(d.get(key) or ""), limit)
        if v:
            out[key] = v
    if d.get("project_type") in PROJECT_TYPES and base["project_type"] != "dubbing":
        out["project_type"] = d["project_type"]
    out["source"] = "ai" if any(d.get(k) for k in ("name", "title", "topic")) else "text"
    return out


ENRICH_SYSTEM = (
    "You plan a video from a script that is already written. For each numbered scene give a short title "
    "(in the script's own language), an English image prompt for the scene picture, the emotion and the camera "
    "angle; then list the characters in the story. Reply with JSON only: "
    '{"title": "video title in the script language", "scenes": [{"n": 1, "title": "...", "visual": "English image prompt", '
    '"photo": "airport terminal, plane window, airplane", '
    '"emotion": "calm|happy|sad|tense|scary|hopeful|neutral", "camera": "wide shot|medium shot|close-up"}], '
    '"characters": [{"name": "name exactly as written in the script", "gender": "male|female|neutral", '
    '"age_group": "child|young_adult|adult|elderly", "role": "main|supporting|antagonist|background", '
    '"look": "English visual description, same in every scene"}]}. Do not rewrite the narration. '
    "photo: three English stock photo searches for that scene, comma separated, most fitting first, the last one a "
    "single very common noun; 1-3 plain words each, things a camera can see. "
    "Characters: only people or animals that act in the story, not the narrator."
)
_ROLES = ("main", "supporting", "antagonist", "background")


def enrich_with_ai(script: dict[str, Any], job: dict[str, Any] | None = None) -> bool:
    """Ask the AI (Bionic, else the local model) for scene titles, image prompts and characters.
    Changes `script` in place; on any failure it stays as it was. Returns True if the AI answered."""
    import json
    scenes = script.get("scenes") or []
    if not scenes:
        return False
    if job is not None:
        job.update(stage="ai", progress=0.3)
        if job.get("cancel"):
            raise RuntimeError("cancelled")
    numbered = "\n".join(f"{i}. {_clean(sc.get('description') or sc.get('narration'))[:600]}"
                         for i, sc in enumerate(scenes, start=1))
    try:
        import dubfit as DF
        with DF.progress_span(job, 0.3, 0.92, "🤖 Scene titles, picture prompts & characters"):
            raw = DF.chat(ENRICH_SYSTEM, numbered, max_new_tokens=min(3000, 220 * len(scenes) + 500))
        m = re.search(r"\{.*\}", raw or "", re.S)
        d = json.loads(m.group(0)) if m else {}
    except Exception as e:
        if str(e) == "cancelled":
            raise
        script.setdefault("meta", {})["ai_error"] = e.__class__.__name__
        return False
    if job is not None and job.get("cancel"):
        raise RuntimeError("cancelled")
    if not isinstance(d, dict):
        d = {}
    by_n = {}
    for x in d.get("scenes") if isinstance(d.get("scenes"), list) else []:
        if not isinstance(x, dict):
            continue
        try:
            by_n[int(x.get("n"))] = x
        except Exception:
            continue
    for i, sc in enumerate(scenes, start=1):
        x = by_n.get(i) or {}
        if _clean(x.get("title")):
            sc["title"] = _clean(x["title"])[:80]
        if _clean(x.get("visual")):
            sc["visual_prompt"] = _clean(x["visual"])[:400]
        if isinstance(x.get("photo"), (str, list)):
            words = x["photo"] if isinstance(x["photo"], str) else ", ".join(str(w) for w in x["photo"])
            sc["photo_query"] = _clean(words)[:120]
        if _clean(x.get("emotion")):
            sc["emotion"] = _clean(x["emotion"])[:20]
        if _clean(x.get("camera")):
            sc["camera_angle"] = _clean(x["camera"])[:30]
    if _clean(d.get("title")) and script.get("title") in ("", "Untitled", script.get("topic")):
        script["title"] = _clean(d["title"])[:120]
    chars = []
    for c in d.get("characters") if isinstance(d.get("characters"), list) else []:
        if not isinstance(c, dict):
            continue
        name = _clean(c.get("name"))
        if not name or name.lower() in _NARRATOR_NAMES:
            continue
        chars.append({
            "name": name[:40],
            "gender": c.get("gender") if c.get("gender") in ("male", "female", "neutral") else "neutral",
            "age_group": c.get("age_group") if c.get("age_group") in ("child", "young_adult", "adult", "elderly") else "adult",
            "role": c.get("role") if c.get("role") in _ROLES else "supporting",
            "description_prompt": _clean(c.get("look"))[:300],
        })
    script["ai_characters"] = chars
    meta = script.setdefault("meta", {})
    meta["provider"] = "ai-details"
    meta["ai"] = True
    return True


def merge_characters(found: list[dict[str, Any]], ai_chars: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Characters from the dialogue plus the ones the AI found; the AI fills in gender, age, role and look."""
    out = list(found)
    by_name = {c.get("name", "").strip().lower(): c for c in out}
    for a in ai_chars or []:
        key = a["name"].strip().lower()
        c = by_name.get(key)
        if c is None and key in _NARRATOR_NAMES:
            c = next((x for x in out if x.get("role") == "narrator"), None)
        if c is None:
            c = {"id": _uid("char"), "name": a["name"], "personality": "", "appearance": "", "clothing": "",
                 "voice_profile": "", "reference_image": "", "gender": "neutral", "age_group": "adult",
                 "role": "supporting", "description_prompt": ""}
            out.append(c)
            by_name[key] = c
        if c.get("role") == "narrator":
            continue
        for k in ("gender", "age_group", "role", "description_prompt"):
            if a.get(k) and (k != "gender" or a[k] != "neutral" or not c.get(k)):
                c[k] = a[k]
    if out and not any(c.get("role") == "main" for c in out):
        for c in out:
            if c.get("role") == "supporting":
                c["role"] = "main"
                break
    rank = {"narrator": 0, "main": 1, "supporting": 2, "antagonist": 3, "background": 4}
    out.sort(key=lambda c: rank.get(c.get("role"), 9))
    return out
