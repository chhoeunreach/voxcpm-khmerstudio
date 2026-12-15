"""Write themed, editable Office documents from source-grounded plans."""

from __future__ import annotations

import re
import unicodedata
from io import BytesIO
from itertools import islice
from pathlib import Path
from typing import TYPE_CHECKING

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor
from PIL import Image, ImageOps
from pptx import Presentation
from pptx.dml.color import RGBColor as SlideColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement as SlideElement
from pptx.util import Pt as SlidePt

from khbreak import khmer_breaks
from themes import LABELS, fonts, theme

if TYPE_CHECKING:
    from structurer import PresentationPlan


_ILLEGAL_XML = re.compile(r"[^\x09\x0a\x0d\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
_LEGACY_KINDS = {
    "project overview": "overview",
    "ទិដ្ឋភាពទូទៅនៃគម្រោង": "overview",
    "tech stack & key features": "features",
    "បច្ចេកវិទ្យា និងមុខងារសំខាន់ៗ": "features",
}


def _clean(value):
    return _ILLEGAL_XML.sub("", str(value) if value is not None else "").replace("\r\n", "\n").replace("\r", "\n")


def _text(item, key):
    return khmer_breaks(_clean(getattr(item, key, "")).strip())


def _values(item, key):
    return [khmer_breaks(clean) for value in getattr(item, key, None) or () if (clean := _clean(value).strip())]


def _settings(plan):
    language = "km" if getattr(plan, "language", "km") == "km" else "en"
    style = getattr(plan, "template_style", None) or "tutorial"
    return language, style, theme(style), fonts(language), LABELS[language]


def _metadata(plan, labels):
    company = _text(plan, "company_name")
    return ([company] if company else []) + [
        f"{labels[key]}: {value}"
        for key, field in (("role", "role_name"), ("source", "source"), ("date", "date"))
        if (value := _text(plan, field))
    ]


def _screenshot(item):
    path = getattr(item, "screenshot_path", None)
    if not path:
        return None
    try:
        with Image.open(path) as original:
            image = ImageOps.exif_transpose(original).convert("RGBA")
            image.thumbnail((2400, 2400), Image.Resampling.LANCZOS)
            stream = BytesIO()
            image.save(stream, format="PNG")
            stream.seek(0)
            return stream, image.width, image.height
    except (OSError, ValueError, TypeError, SyntaxError, Image.DecompressionBombError):
        return None


def _fit_image(width, height, box_width, box_height):
    scale = min(box_width / width, box_height / height)
    return max(1, round(width * scale)), max(1, round(height * scale))


def _save(document, output_path):
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    document.save(str(output))
    return str(output)


def _word_element(tag, **attributes):
    element = OxmlElement(f"w:{tag}")
    for name, value in attributes.items():
        element.set(qn(f"w:{name}"), str(value))
    return element


def _word_styles(document, language, palette, faces):
    for name in ("Cover Subtitle", "Cover Metadata", "Contents Title", "TOC 1", "Table Header"):
        if name not in document.styles:
            document.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH).base_style = document.styles["Normal"]
    specs = {
        "Normal": (11, False, "text"), "Title": (32, True, "primary_dark"),
        "Cover Subtitle": (16, False, "primary"), "Cover Metadata": (11, False, "muted"),
        "Heading 1": (19, True, "primary_dark"), "Contents Title": (23, True, "primary_dark"),
        "TOC 1": (11, False, "primary"), "Table Header": (11, True, "bg"),
        "List Paragraph": (11, False, "text"), "Caption": (10, False, "muted"),
        "Header": (9, False, "muted"), "Footer": (9, False, "muted"),
    }
    for name, (size, bold, color) in specs.items():
        style = document.styles[name]
        head = name in {"Title", "Heading 1", "Contents Title"}
        face = faces["head" if head else "body"]
        bold = bold and not (head and language == "km")
        style.font.name = face
        style.font.size = Pt(size)
        style.font.bold = bold
        style.font.italic = False
        style.font.color.rgb = RGBColor.from_string(palette[color])
        properties = style.element.get_or_add_rPr()
        for tag in ("bCs", "szCs", "lang"):
            for existing in properties.findall(qn(f"w:{tag}")):
                properties.remove(existing)
        properties.rFonts.attrib.clear()
        for script in ("ascii", "hAnsi", "cs", "eastAsia"):
            properties.rFonts.set(qn(f"w:{script}"), face)
        properties.insert_element_before(_word_element("bCs", val=int(bold)), "w:i", "w:color", "w:sz")
        properties.insert_element_before(_word_element("szCs", val=size * 2), "w:lang")
        locale = "km-KH" if language == "km" else "en-US"
        properties.append(_word_element("lang", val=locale, bidi=locale, eastAsia=locale))
        style.paragraph_format.line_spacing = 1.15  # Khmer faces already carry tall line metrics
        style.paragraph_format.space_after = Pt(7)
    for name in ("Title", "Heading 1", "Contents Title"):
        document.styles[name].paragraph_format.keep_with_next = True
    document.styles["Caption"].paragraph_format.space_before = Pt(3)


def _field_marker(paragraph, kind):
    paragraph.add_run()._r.append(_word_element("fldChar", fldCharType=kind))


def _field_start(paragraph, instruction):
    _field_marker(paragraph, "begin")
    code = _word_element("instrText")
    code.set(qn("xml:space"), "preserve")
    code.text = f" {instruction} "
    paragraph.add_run()._r.append(code)
    _field_marker(paragraph, "separate")


def _contents(document, labels, entries):
    heading = document.add_paragraph(labels["toc"], "Contents Title")
    heading.paragraph_format.page_break_before = True
    for index, (title, bookmark) in enumerate(entries):
        paragraph = document.add_paragraph(style="TOC 1")
        if index == 0:
            _field_start(paragraph, r'TOC \o "1-1" \h \z \u')
        link = _word_element("hyperlink", anchor=bookmark, history=1)
        link.append(paragraph.add_run(title)._r)
        paragraph._p.append(link)
        if index == len(entries) - 1:
            _field_marker(paragraph, "end")


def _heading(document, entry, index):
    title, bookmark = entry
    paragraph = document.add_heading(title, level=1)
    paragraph._p.insert(1, _word_element("bookmarkStart", id=index, name=bookmark))
    paragraph._p.append(_word_element("bookmarkEnd", id=index))
    return paragraph


def _summary_table(document, plan, palette, labels):
    table = document.add_table(rows=1, cols=2)
    table.style = "Table Grid"
    table.columns[0].width, table.columns[1].width = Mm(42), Mm(124)
    table.rows[0]._tr.get_or_add_trPr().append(_word_element("tblHeader"))
    rows = [(labels["category"], [labels["details"]])]
    for key in ("tech_stack", "features", "key_files"):
        if values := _values(plan, key):
            rows.append((labels[key], values))
    for index, (label, values) in enumerate(rows):
        cells = (table.rows[0] if index == 0 else table.add_row()).cells
        cells[0].width, cells[1].width = Mm(42), Mm(124)
        for cell, texts in zip(cells, ([label], values)):
            fill = palette["primary_dark" if index == 0 else "soft" if index % 2 else "bg"]
            cell._tc.get_or_add_tcPr().append(_word_element("shd", fill=fill, val="clear"))
            for offset, text in enumerate(texts):
                paragraph = cell.paragraphs[0] if offset == 0 else cell.add_paragraph()
                if index == 0:
                    paragraph.style = "Table Header"
                paragraph.add_run(text)


def _word_list_definition(document, numbered):
    numbering = document.part.numbering_part.element
    abstract_id = 1 + max(int(node.get(qn("w:abstractNumId"))) for node in numbering.findall(qn("w:abstractNum")))
    abstract = _word_element("abstractNum", abstractNumId=abstract_id)
    abstract.append(_word_element("multiLevelType", val="singleLevel"))
    level = _word_element("lvl", ilvl=0)
    for tag, value in (("start", "1"), ("numFmt", "decimal" if numbered else "bullet"),
                       ("lvlText", "%1." if numbered else "\u2022"), ("lvlJc", "left")):
        level.append(_word_element(tag, val=value))
    properties = _word_element("pPr")
    tabs = _word_element("tabs")
    tabs.append(_word_element("tab", val="num", pos=480))
    properties.extend((tabs, _word_element("ind", left=480, hanging=360)))
    level.append(properties)
    abstract.append(level)
    numbering.insert_element_before(abstract, "w:num", "w:numIdMacAtCleanup")
    return numbering, abstract_id


def _word_picture(document, image, title, caption, palette):
    stream, width, height = image
    width, height = _fit_image(width, height, Mm(166), Mm(110))
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.keep_with_next = True
    picture = paragraph.add_run().add_picture(stream, width=width, height=height)
    picture._inline.docPr.set("descr", title)
    line = OxmlElement("a:ln")
    line.set("w", "9525")
    fill = OxmlElement("a:solidFill")
    color = OxmlElement("a:srgbClr")
    color.set("val", palette["muted"])
    fill.append(color)
    line.append(fill)
    picture._inline.graphic.graphicData.pic.spPr.append(line)
    paragraph = document.add_paragraph(caption, "Caption")
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER


def generate_word(plan: PresentationPlan, output_path: str) -> str:
    """Write an A4 guide with a cached, linked table of contents."""
    language, style, palette, faces, labels = _settings(plan)
    document = Document()
    _word_styles(document, language, palette, faces)
    title, subtitle = _text(plan, "title"), _text(plan, "subtitle")
    document.core_properties.title = title.replace("\u200b", "")
    section = document.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.left_margin = section.right_margin = Mm(22)
    section.top_margin = section.bottom_margin = Mm(21)
    section.header_distance = section.footer_distance = Mm(10)
    section.different_first_page_header_footer = True
    section.header.paragraphs[0].add_run(title)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    footer.add_run(f"{labels['page']} ")
    _field_start(footer, "PAGE")
    _field_marker(footer, "end")
    footer.add_run(f" {labels['of']} ")
    _field_start(footer, "NUMPAGES")
    _field_marker(footer, "end")

    band = document.add_paragraph()
    band.paragraph_format.space_before = Pt(86)
    band.paragraph_format.space_after = Pt(24)
    band.paragraph_format.keep_with_next = True
    band.paragraph_format.line_spacing = Pt(12)
    band._p.get_or_add_pPr().insert_element_before(_word_element("shd", fill=palette["primary"], val="clear"), "w:spacing")
    band.add_run(" ")
    document.add_paragraph(title, "Title")
    if subtitle:
        document.add_paragraph(subtitle, "Cover Subtitle")
    for detail in _metadata(plan, labels):
        document.add_paragraph(detail, "Cover Metadata")

    chapters = []
    for item in getattr(plan, "slides", None) or ():
        item_title = _text(item, "title")
        kind = _text(item, "kind") or _LEGACY_KINDS.get(item_title.replace("\u200b", "").casefold(), "section")
        if kind not in {"overview", "features"}:
            chapters.append((item, item_title))
    entries = [(labels["overview"], "GuideOverview"), (labels["technical"], "GuideTechnology")]
    entries.extend((f"{index}. {name}".rstrip(), f"GuideChapter{index}") for index, (_, name) in enumerate(chapters, 1))
    _contents(document, labels, entries)
    _heading(document, entries[0], 0).paragraph_format.page_break_before = True
    document.add_paragraph(_text(plan, "overview") or subtitle)
    _heading(document, entries[1], 1)
    _summary_table(document, plan, palette, labels)
    numbering, bullet_id = _word_list_definition(document, False)
    step_id = _word_list_definition(document, True)[1] if style == "tutorial" else bullet_id
    figure = 0
    for index, (item, item_title) in enumerate(chapters, 2):
        heading = _heading(document, entries[index], index)
        bullets = _values(item, "bullets")
        image = _screenshot(item)
        heading.paragraph_format.page_break_before = image is not None  # keep the steps and their picture together
        if bullets:
            instance = numbering.add_num(step_id if _text(item, "kind") in {"", "section"} else bullet_id)
            instance.add_lvlOverride(ilvl=0).add_startOverride(1)
            for bullet in bullets:
                paragraph = document.add_paragraph(bullet, "List Paragraph")
                properties = paragraph._p.get_or_add_pPr().get_or_add_numPr()
                properties.get_or_add_ilvl().val = 0
                properties.get_or_add_numId().val = instance.numId
        elif not image:
            document.add_paragraph(_text(item, "narration"))
        if image:
            figure += 1
            caption = f"{labels['figure']} {figure}"
            if item_title:
                caption += f" \u2014 {item_title}"
            _word_picture(document, image, caption, caption, palette)
    return _save(document, output_path)


def _clusters(text):
    cluster = ""
    for char in text:
        if cluster and not (unicodedata.category(char).startswith("M") or char in "\u200c\u200d"
                            or cluster[-1] in "\u17d2\u200d"):
            yield cluster
            cluster = ""
        cluster += char
    if cluster:
        yield cluster


def _cluster_width(cluster):
    width = 0.0
    previous = ""
    for char in cluster:
        category = unicodedata.category(char)
        below, previous = previous == "\u17d2", char
        if char in "\u200b\u200c\u200d\u17d2":
            continue
        if below:  # a subscript consonant sits under its base
            width += 0.18
            continue
        if char.isspace():
            width += 0.38
        elif "\u1780" <= char <= "\u17ff":
            width += {"Mn": 0.06, "Mc": 0.36}.get(category, 0.74)
        elif category.startswith("M"):
            width += 0.15
        elif char in "MWmw@%&" or unicodedata.east_asian_width(char) in {"W", "F"}:
            width += 1.12
        elif char.isupper():
            width += 0.78
        else:
            width += 0.6
    return width


def _wrap(text, width, size):
    limit = width * 0.95 / size
    for raw in text.expandtabs(4).split("\n"):
        line, used = "", 0.0
        for token in re.findall(r"[^\s\u200b]+\u200b?|\s+|\u200b", raw):
            parts = [(cluster, _cluster_width(cluster)) for cluster in _clusters(token)]
            cost = sum(advance for _, advance in parts)
            if token.isspace():
                if line:
                    line += token
                    used += cost
                continue
            if line and used + cost > limit:
                yield line
                line, used = "", 0.0
            if cost <= limit:
                line += token
                used += cost
                continue
            for cluster, advance in parts:
                if line and used + advance > limit:
                    yield line
                    line, used = "", 0.0
                line += cluster
                used += advance
        yield line + "\n"


def _compact(text, width, size):
    text = " ".join(text.split())
    if sum(map(_cluster_width, _clusters(text))) * size <= width * 0.95:
        return text
    first_line = next(_wrap(text, width - size * 1.4, size))
    return first_line.rstrip() + "\u2026"


def _pitch(size, language):
    return size * (1.65 if language == "km" else 1.35)


def _slide_font(font, face, bold, size, color, language):
    font.name = face
    font.size = SlidePt(size)
    font.bold = bold
    font.color.rgb = SlideColor.from_string(color)
    properties = font._element
    properties.set("lang", "km-KH" if language == "km" else "en-US")
    for tag in ("ea", "cs"):
        typeface = SlideElement(f"a:{tag}")
        typeface.set("typeface", face)
        properties.append(typeface)


def _slide_paragraph(paragraph, lines, face, size, color, language, marker=None, *, bold=False, gap=0):
    paragraph.alignment = PP_ALIGN.LEFT
    paragraph.line_spacing = SlidePt(_pitch(size, language))
    paragraph.space_after = SlidePt(gap)
    paragraph.space_before = SlidePt(0)
    properties = paragraph._p.get_or_add_pPr()
    if marker is not None:
        properties.set("marL", str(SlidePt(32)))
        properties.set("indent", str(SlidePt(-26 if marker else 0)))
    if isinstance(marker, int) and marker > 0:
        bullet = SlideElement("a:buAutoNum")
        bullet.set("type", "arabicPeriod")
        bullet.set("startAt", str(marker))
    elif marker == "bullet":
        bullet = SlideElement("a:buChar")
        bullet.set("char", "\u2022")
    else:
        bullet = SlideElement("a:buNone")
    properties.append(bullet)
    _slide_font(paragraph.font, face, bold, size, color, language)
    for index, line in enumerate("".join(lines).strip().split("\n")):
        if index:
            paragraph.add_line_break()
        run = paragraph.add_run()
        run.text = line
        _slide_font(run.font, face, bold, size, color, language)


def _slide_frame(shape):
    frame = shape.text_frame
    frame.clear()
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.word_wrap = True
    frame.vertical_anchor = MSO_ANCHOR.TOP
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    return frame


def _textbox(slide, box, name):
    shape = slide.shapes.add_textbox(*(SlidePt(value) for value in box))
    shape.name = name
    return _slide_frame(shape)


def _rect(slide, box, fill):
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, *(SlidePt(value) for value in box))
    shape.fill.solid()
    shape.fill.fore_color.rgb = SlideColor.from_string(fill)
    shape.line.fill.background()


def _title_lines(text, suffix, width, height, largest, language):
    if language == "km":
        width *= 0.7  # the Khmer title face (Muol) is much wider than the text face the estimate is made for
    for size in range(largest, 13, -1):
        count = int((height - 7) / _pitch(size, language))
        lines = list(islice(_wrap(text + suffix, width, size), count + 1))
        if len(lines) <= count:
            return lines, size, False
    size = 14
    lines = list(islice(_wrap(text, width, size), count))
    lines[-1] = _compact(lines[-1].rstrip() + "\u2026" + suffix, width, size)
    if suffix and not lines[-1].endswith(suffix):
        lines[-1] = _compact(lines[-1], width - size * len(suffix), size) + suffix
    return lines, size, True


def _slide_shell(deck, title, suffix, brand, palette, faces, language, *, cover=False, closing=False):
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    title_shape = slide.shapes.title
    for placeholder in list(slide.placeholders):
        if placeholder.shape_id != title_shape.shape_id:
            element = placeholder._element
            element.getparent().remove(element)
    dark = cover or closing
    color = palette["bg" if dark else "primary_dark"]
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = SlideColor.from_string(palette["primary_dark" if dark else "bg"])
    _rect(slide, (0, 0, 960, 8), palette["primary"])
    _rect(slide, (0, 8, 11, 524), palette["accent"])
    _rect(slide, (54, 495, 852, 1), palette["accent" if dark else "soft"])
    if dark:
        _rect(slide, (54, 56 if cover else 190, 86, 5), palette["accent"])
    geometry = (54, 80, 850, 136) if cover else (54, 218, 850, 150) if closing else (54, 23, 850, 105)
    title_shape.left, title_shape.top, title_shape.width, title_shape.height = map(SlidePt, geometry)
    lines, size, clipped = _title_lines(title, suffix, geometry[2], geometry[3], 42 if dark else 31, language)
    _slide_paragraph(_slide_frame(title_shape).paragraphs[0], lines, faces["head"], size, color, language, bold=language != "km")
    if brand:
        frame = _textbox(slide, (54, 501, 766, 31), "Brand footer")
        _slide_paragraph(frame.paragraphs[0], [_compact(brand, 766, 14)], faces["body"], 14, color, language)
    frame = _textbox(slide, (835, 501, 71, 31), "Slide number")
    paragraph = frame.paragraphs[0]
    _slide_paragraph(paragraph, [str(len(deck.slides))], faces["body"], 14, color, language)
    paragraph.alignment = PP_ALIGN.RIGHT
    return slide, clipped


def _body_layout(blocks, width, height, language):
    gap = 6
    for size in range(22, 13, -1):
        wrapped = [(list(_wrap(text, width - (32 if marker is not None else 0), size)), marker)
                   for text, marker in blocks]
        pitch = _pitch(size, language)
        if sum(len(lines) * pitch + gap for lines, _ in wrapped) <= height - 8:
            return size, [wrapped]
    pages, page = [], []
    remaining = height - 8
    for lines, marker in wrapped:
        offset = 0
        while offset < len(lines):
            capacity = int((remaining - gap) / pitch)
            if capacity < 1 or (page and len(lines) * pitch + gap <= height - 8
                                and len(lines) - offset > capacity):
                pages.append(page)
                page, remaining = [], height - 8
                continue
            segment = lines[offset:offset + capacity]
            page.append((segment, marker if offset == 0 or marker is None else 0))
            remaining -= len(segment) * pitch + gap
            offset += len(segment)
    if page:
        pages.append(page)
    return size, pages


def _slide_body(slide, box, blocks, size, palette, faces, language, *, dark=False):
    if not blocks:
        return
    frame = _textbox(slide, box, "Section text")
    color = palette["bg" if dark else "text"]
    for index, (lines, marker) in enumerate(blocks):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        _slide_paragraph(paragraph, lines, faces["body"], size, color, language, marker, gap=6)


def _slide_picture(slide, image, title, palette):
    stream, width, height = image
    box_left, box_top, box_width, box_height = map(SlidePt, (508, 135, 398, 342))
    width, height = _fit_image(width, height, box_width, box_height)
    picture = slide.shapes.add_picture(stream, box_left + (box_width - width) // 2,
                                       box_top, width=width, height=height)
    picture.line.color.rgb = SlideColor.from_string(palette["muted"])
    picture.line.width = SlidePt(0.75)
    picture._element.nvPicPr.cNvPr.set("descr", title)


def _notes(slide, narration, faces, palette, language):
    if not narration:
        return
    frame = slide.notes_slide.notes_text_frame
    frame.text = narration
    for paragraph in frame.paragraphs:
        for run in paragraph.runs:
            _slide_font(run.font, faces["body"], False, 14, palette["text"], language)


def generate_powerpoint(plan: PresentationPlan, output_path: str) -> str:
    """Write a widescreen presentation with native lists and speaker notes."""
    language, style, palette, faces, labels = _settings(plan)
    deck = Presentation()
    deck.slide_width, deck.slide_height = SlidePt(960), SlidePt(540)
    title = _text(plan, "title") or labels["overview"]
    deck.core_properties.title = title.replace("\u200b", "")
    company = _text(plan, "company_name")
    brand = " \u2014 ".join(part for part in (company, title) if part)
    cover, clipped = _slide_shell(deck, title, "", brand, palette, faces, language, cover=True)
    cover_text = ([title] if clipped else []) + [_text(plan, "subtitle"), *_metadata(plan, labels)]
    size, pages = _body_layout([(text, None) for text in cover_text if text], 850, 246, language)
    for page_number, blocks in enumerate(pages, 1):
        slide = cover if page_number == 1 else _slide_shell(
            deck, title, f" ({page_number})", brand, palette, faces, language, cover=True)[0]
        _slide_body(slide, (54, 230, 850, 246), blocks, size, palette, faces, language, dark=True)

    for item in getattr(plan, "slides", None) or ():
        item_title = _text(item, "title") or labels["summary" if _text(item, "kind") == "summary" else "overview"]
        image = _screenshot(item)
        width = 424 if image else 852
        slide, clipped = _slide_shell(deck, item_title, "", brand, palette, faces, language)
        blocks = ([(item_title, None)] if clipped else []) + [
            (bullet, index if style == "tutorial" and _text(item, "kind") in {"", "section"} else "bullet")
            for index, bullet in enumerate(_values(item, "bullets"), 1)
        ]
        size, pages = _body_layout(blocks, width, 342, language)
        for page_number, content in enumerate(pages, 1):
            current = slide if page_number == 1 else _slide_shell(
                deck, item_title, f" ({page_number})", brand, palette, faces, language)[0]
            _slide_body(current, (54, 135, width if page_number == 1 else 852, 342),
                        content, size, palette, faces, language)
        if image:
            _slide_picture(slide, image, item_title, palette)
        _notes(slide, _clean(getattr(item, "narration", "")), faces, palette, language)

    _slide_shell(deck, labels["thanks"], "", brand, palette, faces, language, closing=True)
    return _save(deck, output_path)
