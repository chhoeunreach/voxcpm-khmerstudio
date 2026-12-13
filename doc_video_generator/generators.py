"""
Document generators for Word (.docx) and PowerPoint (.pptx)
using real extracted data and screenshots.
"""

from __future__ import annotations

from pathlib import Path
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from pptx import Presentation
from pptx.dml.color import RGBColor as PptxRGB
from pptx.util import Inches as PptxInches, Pt as PptxPt

from structurer import PresentationPlan


def generate_word(plan: PresentationPlan, output_path: str) -> str:
    """Generate a formatted Word (.docx) document from PresentationPlan."""
    doc = Document()

    # Title
    title_p = doc.add_heading(plan.title, level=0)
    if title_p.runs:
        title_p.runs[0].font.color.rgb = RGBColor(0x1E, 0x3A, 0x8A)

    sub_p = doc.add_paragraph(plan.subtitle)
    if sub_p.runs:
        sub_p.runs[0].italic = True
        sub_p.runs[0].font.size = Pt(10)

    # Overview
    doc.add_heading("ទិដ្ឋភាពទូទៅ (Overview)" if plan.language == "km" else "Overview", level=1)
    doc.add_paragraph(plan.overview or plan.subtitle)

    # Tech Stack & Features Table
    if plan.tech_stack or plan.features:
        doc.add_heading("ព័ត៌មានបច្ចេកទេស (Technical Summary)" if plan.language == "km" else "Technical Summary", level=1)
        table = doc.add_table(rows=1, cols=2)
        table.style = "Table Grid"
        hdr = table.rows[0].cells
        hdr[0].text = "ប្រភេទ (Category)" if plan.language == "km" else "Category"
        hdr[1].text = "ព័ត៌មានលម្អិត (Details)" if plan.language == "km" else "Details"

        if plan.tech_stack:
            row = table.add_row().cells
            row[0].text = "Tech Stack"
            row[1].text = ", ".join(plan.tech_stack)
        if plan.features:
            row = table.add_row().cells
            row[0].text = "Features"
            row[1].text = "\n".join(f"• {f}" for f in plan.features)
        if plan.key_files:
            row = table.add_row().cells
            row[0].text = "Key Files"
            row[1].text = ", ".join(plan.key_files[:15])

    # Sections / Slides
    for slide in plan.slides:
        doc.add_heading(slide.title, level=1)
        for b in slide.bullets:
            doc.add_paragraph(b, style="List Bullet")
        if slide.screenshot_path and Path(slide.screenshot_path).exists():
            try:
                doc.add_picture(slide.screenshot_path, width=Inches(5.8))
            except Exception:
                pass

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out))
    return str(out)


def generate_powerpoint(plan: PresentationPlan, output_path: str) -> str:
    """Generate a formatted PowerPoint (.pptx) presentation from PresentationPlan."""
    prs = Presentation()
    prs.slide_width = PptxInches(13.333)
    prs.slide_height = PptxInches(7.5)

    # Title Slide
    title_slide = prs.slides.add_slide(prs.slide_layouts[0])
    title_slide.shapes.title.text = plan.title
    if len(title_slide.placeholders) > 1:
        title_slide.placeholders[1].text = plan.subtitle

    # Content Slides
    blank_layout = prs.slide_layouts[6]
    for item in plan.slides:
        slide = prs.slides.add_slide(blank_layout)

        # Header bar
        title_box = slide.shapes.add_textbox(PptxInches(0.6), PptxInches(0.4), PptxInches(12.1), PptxInches(0.9))
        tf_title = title_box.text_frame
        tf_title.word_wrap = True
        p = tf_title.paragraphs[0]
        p.text = item.title
        p.font.size = PptxPt(28)
        p.font.bold = True
        p.font.color.rgb = PptxRGB(0x1E, 0x3A, 0x8A)

        has_img = bool(item.screenshot_path and Path(item.screenshot_path).exists())
        text_width = PptxInches(6.2) if has_img else PptxInches(12.0)

        body_box = slide.shapes.add_textbox(PptxInches(0.6), PptxInches(1.5), text_width, PptxInches(5.2))
        tf_body = body_box.text_frame
        tf_body.word_wrap = True
        for idx, bullet in enumerate(item.bullets):
            bp = tf_body.paragraphs[0] if idx == 0 else tf_body.add_paragraph()
            bp.text = f"• {bullet}"
            bp.font.size = PptxPt(18)
            bp.space_after = PptxPt(12)

        if has_img:
            try:
                slide.shapes.add_picture(
                    item.screenshot_path,
                    PptxInches(7.0),
                    PptxInches(1.6),
                    width=PptxInches(5.7),
                )
            except Exception:
                pass

        # Speaker notes
        notes_slide = slide.notes_slide
        notes_slide.notes_text_frame.text = item.narration

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    return str(out)
