"""Colours, fonts and fixed wording shared by the Word, PowerPoint and video writers."""

from __future__ import annotations

_THEMES = {
    "tutorial": dict(primary="1D4ED8", primary_dark="1E3A8A", accent="F59E0B", soft="EFF6FF"),
    "presentation": dict(primary="0F766E", primary_dark="134E4A", accent="F97316", soft="F0FDFA"),
    "report": dict(primary="334155", primary_dark="0F172A", accent="B45309", soft="F1F5F9"),
    "entertainment": dict(primary="7C3AED", primary_dark="4C1D95", accent="EC4899", soft="F5F3FF"),
    "comedy": dict(primary="C2410C", primary_dark="7C2D12", accent="0891B2", soft="FFF7ED"),
}


def theme(template_style: str) -> dict[str, str]:
    """Hex colours (no '#') for a template style."""
    return {"text": "1E293B", "muted": "64748B", "bg": "FFFFFF", **_THEMES.get(template_style, _THEMES["tutorial"])}


def fonts(language: str) -> dict[str, str]:
    if language == "km":
        return {"head": "Khmer OS Muol Light", "body": "Khmer OS Battambang"}
    return {"head": "Segoe UI Semibold", "body": "Segoe UI"}


LABELS = {
    "km": {
        "toc": "មាតិកា", "overview": "ទិដ្ឋភាពទូទៅ", "technical": "ព័ត៌មានបច្ចេកទេស", "category": "ប្រភេទ",
        "details": "ព័ត៌មានលម្អិត", "tech_stack": "បច្ចេកវិទ្យា", "features": "មុខងារសំខាន់ៗ",
        "key_files": "ឯកសារសំខាន់ៗ", "source": "ប្រភព", "role": "សម្រាប់", "date": "កាលបរិច្ឆេទ",
        "figure": "រូបភាពទី", "page": "ទំព័រ", "of": "នៃ", "summary": "សេចក្តីសង្ខេប", "thanks": "សូមអរគុណ",
    },
    "en": {
        "toc": "Contents", "overview": "Overview", "technical": "Technical summary", "category": "Category",
        "details": "Details", "tech_stack": "Technology", "features": "Key features", "key_files": "Key files",
        "source": "Source", "role": "For", "date": "Date", "figure": "Figure", "page": "Page", "of": "of",
        "summary": "Summary", "thanks": "Thank you",
    },
}
