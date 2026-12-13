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

_DIALOGUE_RE = re.compile(r"^\s*([A-Za-z\u1780-\u17FF][A-Za-z\u1780-\u17FF\s]{0,28}?)[\s]*[:：]\s*(.+?)\s*$")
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
        if key in found:
            return found[key]
        is_narrator = key in _NARRATOR_NAMES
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
        text = _clean(s.get("text") or "")
        title = _clean(s.get("title") or "") or f"Scene {i}"
        dialogue = parse_dialogue_lines(text)
        # if no explicit speaker markers, treat as narrator narration
        if dialogue and all(d["speaker"] == "Narrator" for d in dialogue):
            narration = " ".join(d["text"] for d in dialogue)
            dialogue_out = [{"speaker": "អ្នកនិទាន", "text": narration}] if narration else []
        else:
            narration = " ".join(d["text"] for d in dialogue if d["speaker"] == "Narrator")
            dialogue_out = [{"speaker": d["speaker"], "text": d["text"]} for d in dialogue]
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


def structure_from_text(text: str, *, title: str = "", topic: str = "", tone: str = "educational",
                        duration_sec: float = 60, lang: str = "km") -> dict[str, Any]:
    """Deterministic structuring (no LLM)."""
    topic = _clean(topic) or _clean(title) or _clean(text)[:60] or "Untitled"
    blocks = split_scenes_from_text(text)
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
                    source_text: str = "", title: str = "", use_ai: bool = True) -> dict[str, Any]:
    """Generate/structure a script. Uses local scriptgen when available, else deterministic fallback."""
    topic = _clean(topic) or _clean(title) or "Untitled"
    source_text = (source_text or "").strip()
    if not use_ai:
        return structure_from_text(source_text or topic, title=title, topic=topic, tone=tone, duration_sec=duration_sec, lang=lang)
    try:
        import scriptgen
        result = scriptgen.write(topic, lang=lang, seconds=float(duration_sec), tone=tone)
        result["provider"] = "local-qwen-scriptgen"
        out = normalize_script_result(topic, result, tone, duration_sec)
        if title:
            out["title"] = _clean(title)
        if source_text:
            out["source_text"] = source_text
        return out
    except Exception as e:
        out = structure_from_text(source_text or topic, title=title, topic=topic, tone=tone, duration_sec=duration_sec, lang=lang)
        out.setdefault("meta", {})["fallback_reason"] = f"llm_unavailable: {e.__class__.__name__}"
        return out
