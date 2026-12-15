"""
Turns ExtractedProjectData into one PresentationPlan shared by the Word, PowerPoint and video writers.

Everything here is rule-based and only repeats what was extracted. writer.py can then replace the
explanations with text written by the local language model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, List, Optional

from extractors import ExtractedProjectData

KM_MONTHS = ["មករា", "កុម្ភៈ", "មីនា", "មេសា", "ឧសភា", "មិថុនា", "កក្កដា", "សីហា", "កញ្ញា", "តុលា", "វិច្ឆិកា", "ធ្នូ"]
KM_DIGITS = str.maketrans("0123456789", "០១២៣៤៥៦៧៨៩")


@dataclass
class SlideItem:
    title: str
    bullets: List[str]
    narration: str
    screenshot_path: Optional[str] = None
    kind: str = "section"  # overview | features | section | summary
    source: str = ""
    check: Optional[float] = None  # 0..1, how sure the machine translation is


@dataclass
class PresentationPlan:
    title: str
    subtitle: str
    overview: str
    tech_stack: List[str]
    features: List[str]
    key_files: List[str]
    slides: List[SlideItem] = field(default_factory=list)
    language: str = "km"  # "km" (Khmer) or "en" (English)
    company_name: str = ""
    role_name: str = "General User"
    template_style: str = "tutorial"
    source: str = ""
    date: str = ""
    warnings: List[str] = field(default_factory=list)


def is_khmer(text: str) -> bool:
    letters = re.findall(r"[A-Za-zក-៓]", text or "")
    return bool(letters) and sum(c >= "ក" for c in letters) > len(letters) * 0.3


def shorten(text: str, limit: int) -> str:
    """Cut at a word or Khmer sentence end, never in the middle of a word when a break exists."""
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    at = max(cut.rfind(" "), cut.rfind("។"))
    return (cut[:at] if at > limit * 0.5 else cut).rstrip(" ,;:") + "…"


def today(language: str) -> str:
    d = date.today()
    if language == "km":
        return f"ថ្ងៃទី{d.day} ខែ{KM_MONTHS[d.month - 1]} ឆ្នាំ{d.year}".translate(KM_DIGITS)
    return f"{d.day} {d:%B} {d.year}"


def _clean_lines(text: str, max_lines: int = 5, max_len: int = 160) -> List[str]:
    lines: List[str] = []
    for raw in (text or "").splitlines():
        s = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", raw).strip()
        if len(s) < 3 or s.startswith(("#", "```")) or s in lines:
            continue
        lines.append(shorten(s, max_len))
        if len(lines) >= max_lines:
            break
    return lines


def quoted(items: List[str], limit: int = 6) -> str:
    return ", ".join(f"“{shorten(x, 40)}”" for x in items[:limit])


def facts(sec: Any, km: bool) -> List[str]:
    """Labels exactly as they appear on the screen: the reader has to find them there."""
    out = []
    fields, actions = getattr(sec, "fields", None) or [], getattr(sec, "actions", None) or []
    if fields:
        out.append((f"ប្រអប់ព័ត៌មាន៖ {quoted(fields)}" if km else f"Information fields: {quoted(fields)}"))
    if actions:
        out.append((f"ប៊ូតុង៖ {quoted(actions)}" if km else f"Buttons: {quoted(actions)}"))
    return out


_HELPER = re.compile(r"^(?:get|check|post|fetch|load|search|delete|toggle|force)[-_]|ajax|callback|webhook|[-_]dt$"
                     r"|^(?:un)?install$|^(?:update|destroy|delete|health|config|search|activate)$", re.I)


def route_lines(content: str, km: bool) -> List[str]:
    """What a reader can open in a module, taken from its addresses: no methods or file names."""
    pages: List[str] = []
    full = False
    for method, path in re.findall(r"^- ([A-Z]+) (\S+)", content or "", re.M):
        parts = [p for p in path.strip("/").split("/") if p and not p.startswith(("{", ":", "<"))]
        full = full or (method == "RESOURCE" and len(parts) == 1)
        if method not in ("GET", "RESOURCE", "PAGES") or len(parts) < 2 or (method == "GET" and re.search(r"[{<]|/:", path)) or _HELPER.search(parts[-1]):
            continue
        name = re.sub(r"[-_]+", " ", parts[-1]).strip()
        name = name[:1].upper() + name[1:]
        if name and name not in pages:
            pages.append(name)
    out = []
    if full:
        out.append("មើលបញ្ជី បន្ថែម កែប្រែ និងលុប" if km else "View the list, add, edit and delete")
    for i in range(0, min(len(pages), 12), 4):
        out.append(("ទំព័រ៖ " if km else "Pages: ") + quoted(pages[i:i + 4]))
    return out


def section_slide(sec: Any, km: bool) -> SlideItem:
    kind = getattr(sec, "kind", "page")
    labels = facts(sec, km)
    lines = _clean_lines(sec.content, max_lines=5 - len(labels))
    if kind == "page":
        heads = [h for h in (getattr(sec, "headings", None) or []) if h.strip() != sec.title.strip()]
        if heads:
            lines = [(f"ផ្នែកនៅលើទំព័រ៖ {quoted(heads)}" if km else f"On this page: {quoted(heads)}")]
        say = f"នេះគឺជាទំព័រ {sec.title}។" if km else f"This is the {sec.title} page."
    elif kind == "routes":
        lines = route_lines(sec.content, km) or lines
        say = f"ផ្នែក {sec.title} មានមុខងារ និងទំព័រដូចបង្ហាញនៅលើអេក្រង់។" if km \
            else f"The {sec.title} module has the functions and pages shown on the screen."
    else:
        first = " ".join(x for x in lines[:2] if len(x) > 15)
        say = f"{sec.title}។ {first}" if km else f"{sec.title}. {first}"
    bullets = lines + labels
    if not bullets:
        bullets = [f"ប្រភព៖ {sec.source}" if km else f"Source: {sec.source}"]
    return SlideItem(title=shorten(sec.title, 80), bullets=bullets, narration=say.strip(),
                     screenshot_path=sec.screenshot_path, kind="section", source=sec.source)


INTRO_KM = {
    "tutorial": "សួស្តី! ថ្ងៃនេះ យើងនឹងណែនាំអំពីការប្រើប្រាស់ {t} មួយជំហានម្តងៗ។",
    "presentation": "សួស្តី! សូមស្វាគមន៍មកកាន់បទបង្ហាញអំពី {t}។",
    "report": "នេះគឺជារបាយការណ៍សង្ខេបអំពី {t}។",
    "entertainment": "សួស្តីទាំងអស់គ្នា! តោះ មកស្គាល់ {t} ជាមួយគ្នា!",
    "comedy": "សួស្តី! កុំទាន់ងងុយគេងណា តោះមកមើល {t} ទាំងអស់គ្នា!",
}
INTRO_EN = {
    "tutorial": "Hello! In this guide we go through {t} step by step.",
    "presentation": "Hello, and welcome to this presentation of {t}.",
    "report": "This is a short report about {t}.",
    "entertainment": "Hi everyone! Let's get to know {t} together!",
    "comedy": "Hello! Stay awake, because we are about to look at {t}!",
}


def build_presentation_plan(
    data: ExtractedProjectData,
    language: str = "km",
    company_name: str = "",
    role_name: str = "General User",
    template_style: str = "tutorial",
) -> PresentationPlan:
    """Build a grounded PresentationPlan from ExtractedProjectData (all of its sections)."""
    km = language == "km"
    title = shorten(data.title, 90)
    summary = shorten(data.summary, 400)
    shot = next((s.screenshot_path for s in data.sections if s.screenshot_path), None)
    names = [s.title for s in data.sections]

    slides = [SlideItem(
        title="ទិដ្ឋភាពទូទៅ" if km else "Overview",
        bullets=_clean_lines(summary.replace("។", "។\n"), 3) or [data.source_value],
        narration=(INTRO_KM if km else INTRO_EN).get(template_style, (INTRO_KM if km else INTRO_EN)["tutorial"]).format(t=title),
        screenshot_path=shot, kind="overview", source=data.source_value)]

    bullets = [shorten(x, 90) for x in (data.features or names)[:6]]
    if bullets:
        slides.append(SlideItem(
            title="មុខងារសំខាន់ៗ" if km else "Key features",
            bullets=bullets,
            narration=(f"ឯកសារនេះរៀបរាប់អំពី {len(names)} ផ្នែក។ សូមមើលមុខងារសំខាន់ៗ នៅលើអេក្រង់។" if km
                       else f"This guide covers {len(names)} part{'s' if len(names) != 1 else ''}. The key features are on the screen."),
            kind="features", source=data.source_value))

    slides += [section_slide(s, km) for s in data.sections]

    slides.append(SlideItem(
        title="សេចក្តីសង្ខេប" if km else "Summary",
        bullets=[shorten(n, 90) for n in names[:6]] or [title],
        narration=(f"យើងបានមើលផ្នែកសំខាន់ៗរបស់ {title} រួចហើយ។ សូមអរគុណ!" if km
                   else f"We have now seen the main parts of {title}. Thank you!"),
        kind="summary", source=data.source_value))

    sub = {"tutorial": ("សៀវភៅណែនាំអ្នកប្រើប្រាស់", "User guide"), "report": ("របាយការណ៍", "Report")}
    return PresentationPlan(
        title=title, subtitle=sub.get(template_style, ("បទបង្ហាញ", "Presentation"))[0 if km else 1],
        overview=summary, tech_stack=list(data.tech_stack), features=list(data.features), key_files=list(data.key_files),
        slides=slides, language=language, company_name=company_name, role_name=role_name,
        template_style=template_style, source=data.source_value, date=today(language),
        warnings=list(getattr(data, "warnings", None) or []))
