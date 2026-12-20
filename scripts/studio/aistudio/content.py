"""Pure content helpers: scene normalization, character detection, prompts, subtitles.

No FastAPI / GPU imports here, so these functions are fast and unit-testable.
"""

from __future__ import annotations

import math
import re
import uuid
from typing import Any

from render import CAP_ANIMS

_END = re.compile(r"[។៕.!?…]['\")\]]*$")
_DIALOGUE = re.compile(r"^\s*([^:：\n]{1,40})\s*[:：]\s*(.+)$")
_NOT_NAMES = {
    "scene", "note", "camera", "narration", "narrator", "action", "visual", "title", "duration",
    "emotion", "lighting", "background", "sound", "music", "sfx", "chapter", "part", "act",
}


def nid(prefix: str = "x") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def clean_text(text: str) -> str:
    text = re.sub(r"\r\n?", "\n", str(text or ""))
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def estimate_duration(text: str, lang: str = "km") -> float:
    """Rough spoken duration.  Khmer is counted by syllables, other languages by words."""
    t = clean_text(text)
    if not t:
        return 0.0
    if lang == "km" or re.search(r"[ក-៿]", t):
        syllables = max(1, len(re.findall(r"[ក-៿]", t)) // 3)
        return round(max(1.0, syllables / 2.6), 2)
    return round(max(1.0, len(t.split()) / 2.4), 2)


def _scene_id(scene: dict[str, Any], index: int) -> str:
    return str(scene.get("id") or f"sc_{index + 1:03d}")


def clean_caption_style(raw: Any) -> dict[str, Any]:
    """Keep valid CaptionStyle overrides; an explicit null size restores auto sizing."""
    if not isinstance(raw, dict):
        return {}
    style: dict[str, Any] = {}
    font = raw.get("font")
    if isinstance(font, str) and font.strip():
        style["font"] = font.strip()
    for key in ("color", "outlineColor", "boxColor", "hlColor"):
        value = raw.get(key)
        if isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            style[key] = value
    for key in ("bold", "shadow", "box"):
        value = raw.get(key)
        if isinstance(value, bool):
            style[key] = value
    for key, low, high in (("size", 12, 200), ("letterSpacing", -10, 40), ("outline", 0, 20),
                           ("boxPad", 0, 80), ("boxOpacity", 0, 1)):
        value = raw.get(key)
        if key == "size" and key in raw and value is None:
            style[key] = None
        elif type(value) in (int, float) and (isinstance(value, int) or math.isfinite(value)):
            style[key] = max(low, min(high, value))
    for key, choices in (("position", ("bottom", "middle", "top")), ("anim", CAP_ANIMS)):
        value = raw.get(key)
        if isinstance(value, str) and value in choices:
            style[key] = value
    return style


def normalize_scenes(raw: Any, lang: str = "km") -> list[dict[str, Any]]:
    """Accept a scriptgen result, a manual text or a list of partial scenes."""
    if isinstance(raw, str):
        blocks = [b for b in re.split(r"\n\s*\n", clean_text(raw).replace("\r", "")) if b.strip()]
        raw = []
        for b in blocks:
            lines = [ln.strip() for ln in b.split("\n") if ln.strip()]
            title = lines[0] if len(lines) > 1 and len(lines[0]) <= 100 and not _END.search(lines[0]) else ""
            text = "\n".join(lines[1:] if title else lines)
            raw.append({"title": title, "text": text})
    out: list[dict[str, Any]] = []
    for i, sc in enumerate(raw or []):
        if not isinstance(sc, dict):
            continue
        text = clean_text(sc.get("text") or sc.get("narration") or "")
        title = clean_text(sc.get("title") or "")[:120]
        if not text and not title:
            continue
        out.append({
            "id": _scene_id(sc, i),
            "num": i + 1,
            "title": title or f"Scene {i + 1}",
            "description": clean_text(sc.get("description") or ""),
            "text": text,
            "en": clean_text(sc.get("en") or ""),
            "visual": clean_text(sc.get("visual") or ""),
            "dialogue": clean_text(sc.get("dialogue") or ""),
            "characters": list(sc.get("characters") or []),
            "camera": sc.get("camera") or "medium shot",
            "movement": sc.get("movement") or "slow push in",
            "emotion": sc.get("emotion") or "neutral",
            "lighting": sc.get("lighting") or "natural",
            "transition": sc.get("transition") or "dissolve",
            "duration": round(float(sc.get("duration") or estimate_duration(text, lang)), 2),
            "image_prompt": clean_text(sc.get("image_prompt") or ""),
            "approved": bool(sc.get("approved", False)),
            "status": sc.get("status") or "draft",
            "style": clean_caption_style(sc.get("style")),
        })
    for i, sc in enumerate(out):
        sc["num"] = i + 1
    return out


def split_scene(scene: dict[str, Any], at: str | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Split one scene into two at a sentence boundary (or at ``at``)."""
    text = clean_text(scene.get("text") or "")
    parts: list[str]
    if at and at in text:
        i = text.index(at)
        parts = [text[:i].strip(), text[i:].strip()]
    else:
        sentences = re.split(r"(?<=[។៕.!?])\s+", text)
        if len(sentences) < 2:
            half = max(1, len(text) // 2)
            cut = text.rfind(" ", 0, half)
            cut = cut if cut > 0 else half
            parts = [text[:cut].strip(), text[cut:].strip()]
        else:
            mid = len(sentences) // 2
            parts = [" ".join(sentences[:mid]), " ".join(sentences[mid:])]
    a = dict(scene)
    b = dict(scene)
    if "style" in scene:
        a["style"] = clean_caption_style(scene["style"])
        b["style"] = dict(a["style"])
    a["id"], b["id"] = nid("sc"), nid("sc")
    a["text"], b["text"] = parts[0], parts[1]
    a["duration"] = estimate_duration(a["text"])
    b["duration"] = estimate_duration(b["text"])
    if a.get("en") or b.get("en"):
        en = clean_text(scene.get("en") or "")
        words = en.split()
        mid = max(1, len(words) // 2)
        a["en"], b["en"] = " ".join(words[:mid]), " ".join(words[mid:])
    a["approved"] = b["approved"] = False
    return a, b


def merge_scenes(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    out = dict(a)
    out["text"] = (clean_text(a.get("text")) + " " + clean_text(b.get("text"))).strip()
    out["en"] = (clean_text(a.get("en")) + " " + clean_text(b.get("en"))).strip()
    out["duration"] = round(float(a.get("duration") or 0) + float(b.get("duration") or 0), 2)
    out["approved"] = False
    return out


def detect_characters(scenes: list[dict[str, Any]], known: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Find speaking characters from explicit ``Name: dialogue`` lines.

    This is intentionally a transparent heuristic: it never invents a person's
    real identity, and the UI lets the user add/rename/remove every character.
    """
    found: dict[str, dict[str, Any]] = {}
    for sc in scenes:
        for line in str(sc.get("text") or "").split("\n"):
            m = _DIALOGUE.match(line)
            if not m:
                continue
            name = m.group(1).strip().strip("*_ ")
            low = name.lower()
            if not name or low in _NOT_NAMES or len(name.split()) > 5 or re.search(r"[។៕.!?]$", name):
                continue
            row = found.setdefault(low, {"name": name, "lines": 0, "scenes": set()})
            row["lines"] += 1
            row["scenes"].add(sc.get("num"))
    existing = {str(c.get("name", "")).lower(): c for c in (known or [])}
    out: list[dict[str, Any]] = []
    for low, row in sorted(found.items(), key=lambda kv: -kv[1]["lines"]):
        base = existing.get(low) or {}
        out.append({
            "id": base.get("id") or nid("ch"),
            "name": base.get("name") or row["name"],
            "role": base.get("role") or ("main" if row["lines"] >= 2 else "supporting"),
            "gender": base.get("gender") or "unspecified",
            "age": base.get("age") or "adult",
            "personality": base.get("personality") or "",
            "appearance": base.get("appearance") or "",
            "clothing": base.get("clothing") or "",
            "voice": base.get("voice") or "",
            "lines": row["lines"],
            "scenes": sorted(x for x in row["scenes"] if x is not None),
            "reference_image": base.get("reference_image") or "",
        })
    if not any(c["name"].lower() == "narrator" for c in out):
        out.insert(0, {"id": nid("ch"), "name": "Narrator", "role": "narrator", "gender": "unspecified",
                       "age": "adult", "personality": "clear storyteller", "appearance": "not shown",
                       "clothing": "", "voice": "", "lines": 0, "scenes": [], "reference_image": ""})
    return out


def scene_prompt(scene: dict[str, Any], style: str, characters: list[dict[str, Any]] | None = None) -> str:
    names = set(scene.get("characters") or [])
    people = []
    for c in characters or []:
        if not names or c.get("name") in names:
            bits = [c.get("gender"), c.get("age"), c.get("appearance"), c.get("clothing")]
            desc = ", ".join(x for x in bits if x and x != "unspecified")
            if desc:
                people.append(f"{c.get('name')} ({desc})")
    style_map = {
        "2d-cartoon": "clean 2D cartoon illustration, bold outlines, flat colours",
        "2d-illustration": "2D digital illustration, soft painterly shading",
        "3d-animation": "3D animated film still, cinematic lighting, detailed materials",
        "cinematic": "cinematic film still, dramatic composition, volumetric light",
        "buddhist": "traditional Cambodian Buddhist temple illustration, muted gold and ochre palette",
        "educational": "clear educational illustration, simple composition, readable shapes",
        "realistic": "photorealistic image, natural light, 35mm lens",
        "motion-graphic": "clean motion-graphic frame, geometric shapes, flat design",
        "mixed": "mixed-media collage, illustration and photographic textures",
    }
    scene_bits = [scene.get("description"), scene.get("visual"), scene.get("camera"), scene.get("lighting")]
    desc = ", ".join(clean_text(x) for x in scene_bits if x)
    prompt = f"{style_map.get(style, style_map['cinematic'])}. Scene: {scene.get('title') or ''}. {desc}."
    if people:
        prompt += " Characters: " + "; ".join(people) + "."
    prompt += " Consistent character design across every scene. No text, no watermark, no logo."
    if scene.get("image_prompt"):
        prompt = clean_text(scene["image_prompt"]) + ". " + prompt
    return prompt[:1800]


def guess_gender(name: str) -> str:
    """Character metadata helper only; never used to identify a real speaker."""
    n = (name or "").lower()
    female = ("ស្រី", "នាង", "ម្តាយ", "ម៉ែ", "យាយ", "មី", "សុភា", "ចន្ធី", "លីដា", "សុរិយា",
              "female", "woman", "girl", "mother", "queen", "sister", "mrs", "ms")
    male = ("ប្រុស", "ព្រះ", "ឪពុក", "ពុក", "តា", "ដារ៉ា", "វិចិត្រ", "សុខ", "male", "man",
            "boy", "father", "king", "brother", "mr")
    if any(x in n for x in female):
        return "female"
    if any(x in n for x in male):
        return "male"
    return "unspecified"


# ------------------------------------------------------------------ subtitles
def _ts(seconds: float, sep: str = ",") -> str:
    ms = max(0, int(round(float(seconds) * 1000)))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def to_srt(segments: list[dict[str, Any]]) -> str:
    rows = []
    for i, s in enumerate(segments, 1):
        text = str(s.get("text") or "").strip()
        if not text:
            continue
        rows.append(f"{i}\n{_ts(s.get('start', 0))} --> {_ts(s.get('end', 0))}\n{text}\n")
    return "\n".join(rows)


def to_vtt(segments: list[dict[str, Any]]) -> str:
    rows = ["WEBVTT\n"]
    for s in segments:
        text = str(s.get("text") or "").strip()
        if text:
            rows.append(f"{_ts(s.get('start', 0), '.')} --> {_ts(s.get('end', 0), '.')}\n{text}\n")
    return "\n".join(rows)


def to_ass(segments: list[dict[str, Any]], font: str = "Kantumruy Pro", size: int = 54,
           color: str = "#FFFFFF") -> str:
    def ass_time(t: float) -> str:
        cs = max(0, int(round(float(t) * 100)))
        h, cs = divmod(cs, 360000)
        m, cs = divmod(cs, 6000)
        s, cs = divmod(cs, 100)
        return f"{h}:{m:02d}:{s:02d}.{cs:02d}"

    def ass_color(hex_color: str) -> str:
        h = hex_color.lstrip("#")
        if len(h) != 6:
            h = "FFFFFF"
        return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}".upper()

    head = (
        "[Script Info]\nScriptType: v4.00+\nWrapStyle: 0\nScaledBorderAndShadow: yes\n"
        "PlayResX: 1920\nPlayResY: 1080\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{font},{size},{ass_color(color)},&H000000FF,&H00000000,&H80000000,"
        "-1,0,0,0,100,100,0,0,1,3,1,2,60,60,60,1\n\n[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    body = []
    for s in segments:
        text = str(s.get("text") or "").strip().replace("\n", "\\N")
        if text:
            body.append(f"Dialogue: 0,{ass_time(s.get('start', 0))},{ass_time(s.get('end', 0))},Default,,0,0,0,,{text}")
    return head + "\n".join(body) + "\n"
