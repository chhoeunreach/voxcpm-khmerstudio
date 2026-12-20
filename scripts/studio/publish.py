"""Publish info for a finished video: title, description and hashtags for TikTok / YouTube / Facebook.

The small language model (Qwen2.5-3B, dubfit.chat) reads what is said/written in the video (its text clips).
It writes Khmer poorly, so Khmer videos are read through an English translation (NLLB) and the title and
description are translated back to Khmer.
"""

from __future__ import annotations

import json
import re
from typing import Any

KM_RE = re.compile("[ក-៿]")
SYSTEM = ("You are a social media manager for short videos (TikTok, YouTube, Facebook). From the video's text, write "
          "a post. Reply with JSON only: {\"title\": catchy title, max 70 characters, no hashtags; "
          "\"description\": 2-3 short sentences that make people want to watch; "
          "\"hashtags\": 6-10 relevant hashtags, each starting with #, no spaces}. Write in {lang}.")
LANG_EN = {"en": "English", "zh": "Chinese", "ja": "Japanese", "ko": "Korean", "th": "Thai", "vi": "Vietnamese",
           "fr": "French", "de": "German", "es": "Spanish", "id": "Indonesian", "ms": "Malay", "ru": "Russian"}
KM_TAGS = ["#ខ្មែរ", "#Cambodia"]


def video_text(project: dict[str, Any], limit: int = 3500) -> str:
    """What the video says/shows: text clips in time order (a bilingual caption is read once)."""
    clips = sorted((c for c in project.get("clips", []) if c.get("type") == "text" and c.get("enabled", True)
                    and str(c.get("text", "")).strip()), key=lambda c: (c["start"], c.get("track", "")))
    seen, parts = set(), []
    for c in clips:
        t = re.sub(r"\s+", " ", str(c["text"])).strip()
        if t not in seen:
            seen.add(t)
            parts.append(t)
    text = " ".join(parts)
    return text[:limit]


def text_lang(text: str) -> str:
    letters = [ch for ch in text if ch.isalpha()]
    return "km" if letters and sum(bool(KM_RE.match(ch)) for ch in letters) / len(letters) > 0.3 else "en"


def credits(project: dict[str, Any]) -> list[str]:
    used = {c.get("media") for c in project.get("clips", []) if c.get("enabled", True)}
    out = []
    for mid, m in (project.get("media") or {}).items():
        if mid in used and m.get("credit") and m["credit"] not in out:
            out.append(m["credit"])
    return out


def _parse(raw: str) -> dict[str, Any]:
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        d = json.loads(m.group(0)) if m else {}
    except Exception:
        d = {}
    tags = d.get("hashtags") or re.findall(r"#\w+", raw)
    if isinstance(tags, str):
        tags = re.findall(r"#?\w+", tags)
    tags = ["#" + re.sub(r"[^\w]", "", str(t).lstrip("#")) for t in tags]
    tags = list(dict.fromkeys(t for t in tags if len(t) > 2))[:10]
    return {"title": str(d.get("title") or "").strip().strip('"'), "description": str(d.get("description") or "").strip(),
            "hashtags": tags}


def compose(info: dict[str, Any], creds: list[str]) -> dict[str, str]:
    """Ready-to-paste text for each platform."""
    title, desc, tags = info["title"], info["description"], " ".join(info["hashtags"])
    credit = ("\n\nCredits:\n" + "\n".join(creds)) if creds else ""
    return {
        "tiktok": f"{title} {tags}".strip()[:2200],
        "youtube_title": title[:100],
        "youtube_description": f"{desc}\n\n{tags}{credit}".strip(),
        "facebook": f"{title}\n\n{desc}\n\n{tags}{credit}".strip(),
    }


def sentence_case(title: str, source: str) -> str:
    """"Eat Sleep Train" -> "Eat sleep train": the translator leaves Title Case words untranslated (it takes them
    for names). Words written with a capital in the video's own text (real names) and acronyms (MMA) stay."""
    names = set(re.findall(r"\b[A-Z][\w'’-]*", source))
    words = title.split(" ")
    out = []
    for i, w in enumerate(words):
        core = re.sub(r"[^\w'’-]", "", w)
        keep = i == 0 or not core or core.isupper() or core in names or not core[:1].isupper()
        out.append(w if keep else w[:1].lower() + w[1:])
    return " ".join(out)


def make(project: dict[str, Any], out_lang: str | None = None, mt_model: str = "1.3B",
         job: dict[str, Any] | None = None) -> dict[str, Any]:
    """-> {title, description, hashtags, platforms{...}, credits, lang}."""
    import dubfit as DF
    import translate as TR
    text = video_text(project)
    name = str(project.get("name") or "")
    src = text_lang(text or name)
    out_lang = out_lang or src
    read = text or name
    if src == "km":  # the model reads Khmer through English
        if job is not None:
            job["stage"] = "translate"
        read = TR.translate([read], "km", "en", mt_model)[0]
    write_in = "en" if out_lang in ("km",) or out_lang in DF.NO_LLM else out_lang
    if job is not None:
        job["stage"] = "ai"
    with DF.progress_span(job, 0.2, 0.8, "🤖 Writing title & description"):
        raw = DF.chat(SYSTEM.replace("{lang}", LANG_EN.get(write_in, "English")),
                      f"Video name: {name}\nVideo text: {read}", max_new_tokens=320)
    info = _parse(raw)
    if not info["title"]:
        info["title"] = name[:70]
    if out_lang != write_in:  # back to Khmer (hashtags stay searchable in English + Khmer tags)
        if job is not None:
            job["stage"] = "translate"
        title = sentence_case(info["title"], f"{name} {read}") if write_in == "en" else info["title"]
        tr = TR.translate([title, info["description"]], write_in, out_lang, mt_model)
        info["title"], info["description"] = tr[0] or info["title"], tr[1] or info["description"]
    if "km" in (src, out_lang):
        info["hashtags"] = list(dict.fromkeys(KM_TAGS + info["hashtags"]))[:12]
    creds = credits(project)
    return {**info, "platforms": compose(info, creds), "credits": creds, "lang": out_lang, "source_lang": src}


def as_text(name: str, r: dict[str, Any]) -> str:
    p = r["platforms"]
    return (f"=== {name} ===\n\n[TikTok]\n{p['tiktok']}\n\n[YouTube — Title]\n{p['youtube_title']}\n\n"
            f"[YouTube — Description]\n{p['youtube_description']}\n\n[Facebook]\n{p['facebook']}\n")
