"""Offline round-trip checks; run with python test_generators.py."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from zipfile import ZipFile

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.util import Pt

import generators
from generators import generate_powerpoint, generate_word
from khbreak import khmer_breaks
from themes import LABELS, fonts, theme


def make_plan(folder, language):
    khmer = language == "km"
    screenshot = folder / "portrait.png"
    landscape = folder / "landscape.png"
    corrupt = folder / "corrupt.png"
    Image.new("RGB", (200, 800), "#60A5FA").save(screenshot)
    Image.new("RGB", (900, 300), "#0F766E").save(landscape)
    corrupt.write_bytes(b"Not a PNG")
    long_url = "https://example.test/" + "verylongsegment" * 95

    def slide(title, bullets=None, image=None, **fields):
        return SimpleNamespace(title=title, bullets=bullets, screenshot_path=image,
                               narration="Narration\x01 for " + title, **fields)

    overview_title = "ទិដ្ឋភាពទូទៅនៃគម្រោង" if khmer else "Project tab"
    features_title = "បច្ចេកវិទ្យា និងមុខងារសំខាន់ៗ" if khmer else "Feature tab"
    chapter_title = "ប្រើប្រាស់កម្មវិធី" if khmer else "Using the application"
    bullet_text = ("ប្រើប្រាស់ប្រព័ន្ធសម្រាប់ពិនិត្យព័ត៌មាន" * 9 if khmer else
                   "Open the dashboard and review the information already displayed on the screen. " * 5)
    slides = [
        slide(overview_title, ["Overview content on slide only"], **({} if khmer else {"kind": "overview"})),
        slide(features_title, ["Feature content on slide only"], **({} if khmer else {"kind": "features"})),
        slide(chapter_title, [f"step-{index:02d}: {bullet_text}\x07" for index in range(1, 13)], screenshot),
        slide("Reference", [long_url], landscape),
        slide("No screenshot", ["Visible\x00 text"], folder / "missing.png"),
        slide("Corrupt screenshot", image=corrupt),
    ]
    plan = SimpleNamespace(title="សៀវភៅណែនាំ\x02" if khmer else "Client guide\x02", subtitle="User guide",
                           overview="Overview from the plan.", tech_stack=["Python"], features=["Search"],
                           key_files=["main.py"], slides=slides, language=language,
                           company_name="Example Studio", role_name="Operators")
    if not khmer:
        plan.template_style = "report"
        plan.source = "https://example.test\x0b"
        plan.date = "December 13, 2026"
    return plan, long_url


def check_word(path, plan, long_url):
    doc = Document(path)
    labels = LABELS[plan.language]
    khmer = plan.language == "km"
    paragraphs = doc.paragraphs
    assert paragraphs[0]._p.xpath("./w:pPr/w:shd")
    cover = [paragraph.text for paragraph in paragraphs if paragraph.style.name.startswith(("Title", "Cover"))]
    for value in (plan.title.rstrip("\x02"), plan.subtitle, plan.company_name, plan.role_name):
        assert any(value in text for text in cover), cover
    if not khmer:
        assert any("https://example.test" in text for text in cover)
        assert any(plan.date in text for text in cover)
    section = doc.sections[0]
    assert abs(section.page_width.mm - 210) < 0.1 and abs(section.page_height.mm - 297) < 0.1
    assert abs(section.left_margin.mm - 22) < 0.1
    assert section.header.paragraphs[0].text == plan.title.rstrip("\x02")
    footer = section.footer.paragraphs[0]
    assert [code.text.strip() for code in footer._p.xpath(".//w:instrText")] == ["PAGE", "NUMPAGES"]
    assert labels["page"] in footer.text and labels["of"] in footer.text
    assert not doc.settings.element.xpath("./w:updateFields")

    headings = [paragraph.text for paragraph in paragraphs if paragraph.style.name == "Heading 1"]
    assert headings == [labels["overview"], labels["technical"],
                        *(f"{index}. {item.title}" for index, item in enumerate(plan.slides[2:], 1))]
    assert doc.styles["Heading 1"].paragraph_format.keep_with_next
    assert [paragraph.text for paragraph in paragraphs if paragraph.style.name == "TOC 1"] == headings
    assert [code.text.strip().split()[0] for code in doc.element.xpath(".//w:instrText")] == ["TOC"]
    assert [element.get(qn("w:anchor")) for element in doc.element.xpath(".//w:hyperlink")] == [
        element.get(qn("w:name")) for element in doc.element.xpath(".//w:bookmarkStart")]
    text = [paragraph.text for paragraph in paragraphs]
    assert text.count(plan.overview) == 1 and long_url in text and "Visible text" in text
    assert not any("content on slide only" in line for line in text)

    table, = doc.tables
    assert table.rows[0]._tr.xpath("./w:trPr/w:tblHeader")
    assert [row.cells[1].text for row in table.rows] == [labels["details"], "Python", "Search", "main.py"]
    expected = theme(getattr(plan, "template_style", "tutorial"))
    assert table.cell(0, 0)._tc.xpath(".//w:shd")[0].get(qn("w:fill")) == expected["primary_dark"]
    assert table.cell(1, 0)._tc.xpath(".//w:shd")[0].get(qn("w:fill")) == expected["soft"]
    assert table.cell(0, 0).paragraphs[0].style.name == "Table Header"

    list_ids = [paragraph._p.pPr.numPr.numId.val for paragraph in paragraphs if paragraph.style.name == "List Paragraph"]
    assert len(list_ids) == 14 and len(set(list_ids[:12])) == 1 and len(set(list_ids)) == 3
    numbering = doc.part.numbering_part.element
    for list_id in set(list_ids):
        entry, = [node for node in numbering.xpath("./w:num") if int(node.get(qn("w:numId"))) == list_id]
        assert entry.xpath(".//w:startOverride")[0].get(qn("w:val")) == "1"
        abstract_id = entry.xpath("./w:abstractNumId")[0].get(qn("w:val"))
        abstract, = [node for node in numbering.xpath("./w:abstractNum") if node.get(qn("w:abstractNumId")) == abstract_id]
        assert abstract.find(f".//{qn('w:numFmt')}").get(qn("w:val")) == ("decimal" if khmer else "bullet")

    assert len(doc.inline_shapes) == 2
    for index, paragraph in enumerate(paragraphs):
        if paragraph._p.xpath(".//w:drawing"):
            assert paragraph.alignment == WD_ALIGN_PARAGRAPH.CENTER
            assert paragraph.paragraph_format.keep_with_next
            assert paragraph._p.xpath(".//pic:spPr/a:ln")
            assert paragraphs[index + 1].style.name == "Caption"
    assert [paragraph.text.split(" \u2014 ")[0] for paragraph in paragraphs if paragraph.style.name == "Caption"] == [
        f"{labels['figure']} 1", f"{labels['figure']} 2"]
    for image, ratio in zip(doc.inline_shapes, (0.25, 3)):
        assert image.height.mm <= 110.1 and abs(image.width / image.height - ratio) < 0.001

    for name, face in (("Normal", "body"), ("Heading 1", "head"), ("Caption", "body"), ("Table Header", "body")):
        style = doc.styles[name]
        props = style.element.rPr
        for script in ("ascii", "hAnsi", "cs", "eastAsia"):
            assert props.rFonts.get(qn(f"w:{script}")) == fonts(plan.language)[face]
        assert props.xpath("./w:szCs")[0].get(qn("w:val")) == props.xpath("./w:sz")[0].get(qn("w:val"))
        assert props.xpath("./w:bCs")[0].get(qn("w:val")) == str(int(style.font.bold))
        assert props.xpath("./w:lang")[0].get(qn("w:bidi")) == ("km-KH" if khmer else "en-US")
        assert style.paragraph_format.line_spacing >= 1.1


def check_powerpoint(path, plan, long_url):
    deck = Presentation(path)
    labels = LABELS[plan.language]
    assert deck.slide_width * 9 == deck.slide_height * 16
    titles = [slide.shapes.title.text for slide in deck.slides]
    assert titles[0] == plan.title.rstrip("\x02") and titles[-1] == labels["thanks"]
    assert f"{plan.slides[2].title} (2)" in titles
    assert len(deck.slides) > len(plan.slides) + 2
    pictures, bullets, bodies, notes = [], [], [], []
    for index, slide in enumerate(deck.slides, 1):
        assert len(slide.placeholders) == 1 and slide.shapes.title.text
        assert any(shape.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE for shape in slide.shapes)
        assert next(shape.text for shape in slide.shapes if shape.name == "Slide number") == str(index)
        assert plan.company_name in next(shape.text for shape in slide.shapes if shape.name == "Brand footer")
        for shape in slide.shapes:
            assert shape.left + shape.width <= deck.slide_width and shape.top + shape.height <= deck.slide_height
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                pictures.append(shape)
                assert shape._element.nvPicPr.cNvPr.get("descr") and shape.line.width == Pt(0.75)
                assert shape.left >= Pt(508) and shape.top >= Pt(135)
                assert shape.left + shape.width <= Pt(906) and shape.top + shape.height <= Pt(477)
            if not shape.has_text_frame:
                continue
            height = 0
            for paragraph in shape.text_frame.paragraphs:
                if not paragraph.runs:
                    continue
                height += paragraph.line_spacing * (paragraph.text.count("\v") + 1) + paragraph.space_after
                for run in paragraph.runs:
                    assert run.font.size >= Pt(14)
                    expected_face = fonts(plan.language)["head" if shape.is_placeholder else "body"]
                    for script in ("latin", "ea", "cs"):
                        assert run._r.xpath(f"./a:rPr/a:{script}")[0].get("typeface") == expected_face
                if shape.name == "Section text" and index != 1:
                    bodies.append(paragraph.text)
                    marker = "buAutoNum" if plan.language == "km" else "buChar"
                    found = paragraph._p.xpath(f"./a:pPr/a:{marker}")
                    if found:
                        assert int(paragraph._p.pPr.get("indent")) < 0 < int(paragraph._p.pPr.get("marL"))
                        assert not paragraph.text.startswith("\u2022 ")
                        bullets.append((paragraph.text, found[0].get("startAt")))
            assert height <= shape.height
        if slide.has_notes_slide:
            notes.append(slide.notes_slide.notes_text_frame.text)
        if slide.shapes.title.text == "No screenshot":
            assert next(shape.width for shape in slide.shapes if shape.name == "Section text") == Pt(852)
    assert len(pictures) == 2
    assert abs(pictures[0].width / pictures[0].height - 0.25) < 0.001
    assert abs(pictures[1].width / pictures[1].height - 3) < 0.001
    assert notes == [item.narration.replace("\x01", "") for item in plan.slides]
    assert "Visible text" in bodies and long_url in "".join(bodies).replace("\v", "")
    steps = [(text.split(":")[0], number) for text, number in bullets if text.startswith("step-")]
    assert steps == [(f"step-{index:02d}", str(index) if plan.language == "km" else None) for index in range(1, 13)]


def main():
    sample = "បង្ហាញទិន្នន័យលក់ទាំងអស់ Save"
    marked = khmer_breaks(sample)
    assert marked.replace("\u200b", "") == sample and "\u200bលក់\u200b" in marked, marked.split("\u200b")
    assert khmer_breaks("Save all") == "Save all"
    generators.khmer_breaks = lambda text: text  # the checks below compare plain text
    with TemporaryDirectory() as temporary:
        folder = Path(temporary)
        for language in ("km", "en"):
            plan, long_url = make_plan(folder, language)
            docx = folder / language / "guide.docx"
            pptx = folder / language / "slides.pptx"
            assert generate_word(plan, docx) == str(docx)
            assert generate_powerpoint(plan, pptx) == str(pptx)
            check_word(docx, plan, long_url)
            check_powerpoint(pptx, plan, long_url)
            for output in (docx, pptx):
                with ZipFile(output) as archive:
                    assert all(not any(char in archive.read(name) for char in (b"\x00", b"\x01", b"\x02", b"\x07", b"\x0b"))
                               for name in archive.namelist() if name.endswith(".xml"))

        empty = SimpleNamespace(title="Empty plan", language="en", slides=[], features=[], tech_stack=[], key_files=[])
        doc = Document(generate_word(empty, folder / "empty.docx"))
        assert len(doc.tables[0].rows) == 1
        assert len(Presentation(generate_powerpoint(empty, folder / "empty.pptx")).slides) == 2
    print("Khmer and English Office round-trip checks passed.")


if __name__ == "__main__":
    main()
