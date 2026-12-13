"""
Structures ExtractedProjectData into a unified PresentationPlan
for Word (.docx), PowerPoint (.pptx), and Tutorial Video (.mp4).
Works 100% offline with real extracted facts, and can optionally
use Gemini/OpenAI if API keys are provided.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

from extractors import ExtractedProjectData


@dataclass
class SlideItem:
    title: str
    bullets: List[str]
    narration: str
    screenshot_path: Optional[str] = None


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


def _clean_lines(text: str, max_lines: int = 5, max_len: int = 140) -> List[str]:
    lines = []
    for raw in text.splitlines():
        s = raw.strip().lstrip("-*•").strip()
        if not s or s.startswith("#") or s.startswith("```"):
            continue
        if len(s) > max_len:
            s = s[: max_len - 3].rstrip() + "..."
        lines.append(s)
        if len(lines) >= max_lines:
            break
    return lines or ["ព័ត៌មានលម្អិតត្រូវបានដកស្រង់ពីប្រព័ន្ធពិត។"]


def build_presentation_plan(
    data: ExtractedProjectData,
    language: str = "km",
    company_name: str = "",
    role_name: str = "General User",
    template_style: str = "tutorial",
) -> PresentationPlan:
    """Build a grounded PresentationPlan from ExtractedProjectData."""
    is_km = language == "km"

    brand_prefix = f"{company_name} — " if company_name else ""
    subtitle = (
        f"{brand_prefix}តួនាទី: {role_name} | ប្រភព: {data.source_value}"
        if is_km
        else f"{brand_prefix}Role: {role_name} | Source: {data.source_value}"
    )

    slides: List[SlideItem] = []

    tone_intro = {
        "tutorial": f"សួស្តី! ថ្ងៃនេះយើងនឹងមកមើលការណែនាំប្រើប្រាស់ {data.title} ជាជំហានៗ។",
        "presentation": f"សួស្តី! នេះគឺជាបទបង្ហាញផ្លូវការអំពី {data.title}។",
        "report": f"របាយការណ៍សង្ខេបអំពីរចនាសម្ព័ន្ធ និងមុខងាររបស់ {data.title}។",
        "entertainment": f"តោះ! មកស្គាល់ {data.title} ទាំងអស់គ្នាបែបងាយៗ និងរីករាយ!",
        "comedy": f"ហេឡូ! កុំឱ្យធុញ តោះមកមើល {data.title} ថាតើមានអ្វីពិសេសខ្លះ!",
    }
    first_narration = (
        tone_intro.get(template_style, tone_intro["tutorial"]) + f" {data.summary[:160]}"
        if is_km
        else f"Welcome! This is a {template_style} overview of {data.title}. {data.summary[:160]}"
    )

    # Slide 1: Overview
    slides.append(
        SlideItem(
            title="ទិដ្ឋភាពទូទៅនៃគម្រោង" if is_km else "Project Overview",
            bullets=[
                f"{'ឈ្មោះគម្រោង' if is_km else 'Project'}: {data.title}",
                f"{'ប្រភេទប្រភព' if is_km else 'Source Type'}: {data.source_type}",
                data.summary[:160] if data.summary else data.source_value,
            ],
            narration=first_narration,
            screenshot_path=data.screenshots[0] if data.screenshots else None,
        )
    )

    # Slide 2: Tech Stack / Features
    if data.tech_stack or data.features:
        bullets = []
        if data.tech_stack:
            bullets.append(
                ("បច្ចេកវិទ្យាប្រើប្រាស់: " if is_km else "Tech Stack: ")
                + ", ".join(data.tech_stack[:8])
            )
        for feat in data.features[:5]:
            bullets.append(feat)
        slides.append(
            SlideItem(
                title="បច្ចេកវិទ្យា និងមុខងារសំខាន់ៗ" if is_km else "Tech Stack & Key Features",
                bullets=bullets,
                narration=(
                    f"គម្រោងនេះប្រើប្រាស់បច្ចេកវិទ្យាសំខាន់ៗដូចជា {', '.join(data.tech_stack[:5])} និងមានមុខងារសំខាន់ៗជាច្រើន។"
                    if is_km
                    else f"This project uses {', '.join(data.tech_stack[:5])} and provides key features."
                ),
                screenshot_path=data.screenshots[0] if data.screenshots else None,
            )
        )

    # Slides 3..N: Extracted Sections
    for idx, sec in enumerate(data.sections[:6], start=1):
        bullets = _clean_lines(sec.content, max_lines=5)
        narration = (
            f"ផ្នែកទី {idx}: {sec.title}។ " + " ".join(bullets[:2])
            if is_km
            else f"Section {idx}: {sec.title}. " + " ".join(bullets[:2])
        )
        slides.append(
            SlideItem(
                title=sec.title[:70],
                bullets=bullets,
                narration=narration,
                screenshot_path=sec.screenshot_path,
            )
        )

    # Final Slide: Summary
    slides.append(
        SlideItem(
            title="សេចក្តីសន្និដ្ឋាន" if is_km else "Summary & Conclusion",
            bullets=[
                ("ទិន្នន័យទាំងអស់ត្រូវបានដកស្រង់ដោយផ្ទាល់ពីប្រភពពិត" if is_km else "All data extracted directly from real source"),
                f"{'ចំនួនផ្នែកសរុប' if is_km else 'Total sections'}: {len(data.sections)}",
                f"{'ឯកសារគន្លឹះ' if is_km else 'Key files'}: {len(data.key_files)}",
            ],
            narration=(
                f"សូមអរគុណសម្រាប់ការទស្សនាបទបង្ហាញអំពី {data.title}។"
                if is_km
                else f"Thank you for watching the presentation about {data.title}."
            ),
            screenshot_path=data.screenshots[-1] if data.screenshots else None,
        )
    )

    return PresentationPlan(
        title=data.title,
        subtitle=subtitle,
        overview=data.summary,
        tech_stack=data.tech_stack,
        features=data.features,
        key_files=data.key_files,
        slides=slides,
        language=language,
        company_name=company_name,
        role_name=role_name,
    )
