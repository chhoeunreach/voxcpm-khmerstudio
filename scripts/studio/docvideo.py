"""Document -> video: turn a PowerPoint (.pptx) or Word (.docx) file into an editable
Khmer Video Studio project (slide/picture track + AI Khmer narration + animated captions).

Pipeline (run as a background job by server.py):
  1. read the document into scenes   [{title, text, images, slide}]
  2. render slides to PNG through Microsoft PowerPoint (COM) when available
  3. narrate every scene with VoxCPM2 (callback from server.py, gives sentence timings)
  4. lay out the timeline: V1 visuals, A1 voice, T1 animated captions, T2 titles, A2 music

The result is a normal project: everything stays editable on the timeline.
This module has no server imports; server.py passes the TTS / media callbacks in.
"""

from __future__ import annotations

import re
import subprocess
import uuid
from pathlib import Path
from typing import Any, Callable

from render import caption_units


def clean_caption_style(raw: Any) -> dict[str, Any]:
    """aistudio.content.clean_caption_style, imported lazily: docvideo is also used by the TTS code
    (khprosody / langmix), which must not pull in the AI Studio web stack."""
    from aistudio.content import clean_caption_style as clean
    return clean(raw)

DOC_EXTS = {".pptx", ".docx", ".txt"}
PICTURE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}  # what FFmpeg reads well (no EMF/WMF)
FX_DEFAULT = {"brightness": 1, "contrast": 1, "saturate": 1, "grayscale": 0, "sepia": 0, "hue": 0, "blur": 0, "vignette": 0}
CARD_THEMES = {
    "navy": ("#0f2027", "#2c5364"),
    "purple": ("#1d1135", "#5b2a86"),
    "green": ("#0b3d2e", "#1f7a5a"),
    "red": ("#3a0d0d", "#8e2424"),
    "light": ("#f5f7fa", "#c3cfe2"),
}


class Cancelled(Exception):
    pass


def nid() -> str:
    return uuid.uuid4().hex[:8]


def clean_text(text: str) -> str:
    from khunicode import normalize  # standard Khmer character order: right for the voice and the captions
    text = normalize(text or "")
    text = text.replace("\x0b", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t ]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


# ------------------------------------------------------------------ Khmer numbers
_KH_DIGITS = str.maketrans("០១២៣៤៥៦៧៨៩", "0123456789")
_ONES = ["សូន្យ", "មួយ", "ពីរ", "បី", "បួន", "ប្រាំ", "ប្រាំមួយ", "ប្រាំពីរ", "ប្រាំបី", "ប្រាំបួន"]
_TENS = ["", "ដប់", "ម្ភៃ", "សាមសិប", "សែសិប", "ហាសិប", "ហុកសិប", "ចិតសិប", "ប៉ែតសិប", "កៅសិប"]


def khmer_number(n: int) -> str:
    """Integer -> Khmer words, e.g. 2026 -> ពីរពាន់ម្ភៃប្រាំមួយ."""
    if n < 0:
        return "ដក" + khmer_number(-n)
    if n < 10:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + (_ONES[n % 10] if n % 10 else "")
    if n >= 1_000_000_000:
        rest = n % 1_000_000_000
        return khmer_number(n // 1_000_000_000) + "ប៊ីលាន" + (khmer_number(rest) if rest else "")
    if n >= 1_000_000:
        rest = n % 1_000_000
        return khmer_number(n // 1_000_000) + "លាន" + (khmer_number(rest) if rest else "")
    out = ""
    for div, word in ((100_000, "សែន"), (10_000, "ម៉ឺន"), (1000, "ពាន់"), (100, "រយ")):
        if n >= div:
            out += _ONES[n // div] + word
            n %= div
    return out + (khmer_number(n) if n else "")


def speak_numbers(text: str) -> str:
    """Write digits as Khmer words so VoxCPM2 reads them (captions keep the digits)."""
    text = text.translate(_KH_DIGITS)
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)  # 1,500,000 -> 1500000

    def num(m: re.Match) -> str:
        whole, frac = m.group(1), m.group(2)
        if len(whole) > 12:
            return " ".join(_ONES[int(d)] for d in whole)
        words = khmer_number(int(whole))
        if frac:
            words += "ចុច" + "".join(_ONES[int(d)] for d in frac)
        return words

    text = re.sub(r"(\d+)(?:\.(\d+))?", num, text)
    return text.replace("%", "ភាគរយ")


# ------------------------------------------------------------------ PowerPoint
def _shape_texts(shapes) -> list[tuple[float, float, str]]:
    out = []
    for sh in shapes:
        top, left = float(sh.top or 0), float(sh.left or 0)
        if getattr(sh, "shape_type", None) == 6 and hasattr(sh, "shapes"):  # group
            out += _shape_texts(sh.shapes)
        elif getattr(sh, "has_text_frame", False) and sh.text_frame.text.strip():
            out.append((top, left, sh.text_frame.text))
        elif getattr(sh, "has_table", False):
            rows = [" ".join(c.text for c in r.cells if c.text.strip()) for r in sh.table.rows]
            out.append((top, left, "\n".join(r for r in rows if r)))
    return out


def extract_pptx(path: Path) -> dict[str, Any]:
    from pptx import Presentation

    prs = Presentation(str(path))
    slides = []
    for i, slide in enumerate(prs.slides, 1):
        title_shape = slide.shapes.title
        title = clean_text(title_shape.text_frame.text) if title_shape is not None and title_shape.has_text_frame else ""
        texts = [t for _, _, t in sorted(
            (x for x in _shape_texts(slide.shapes) if title_shape is None or x[2] != title_shape.text_frame.text),
            key=lambda x: (round(x[0] / 100000), x[1]))]
        notes = ""
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            notes = clean_text(slide.notes_slide.notes_text_frame.text)
        slides.append({
            "index": i, "title": title, "body": clean_text("\n".join(texts)), "notes": notes,
            "hidden": slide._element.get("show") == "0",
        })
    return {"width": int(prs.slide_width or 12192000), "height": int(prs.slide_height or 6858000), "slides": slides}


PPT_EXPORT_PS1 = r"""
$ErrorActionPreference = 'Stop'
$src = $args[0]; $out = $args[1]; $w = [int]$args[2]; $h = [int]$args[3]
$app = New-Object -ComObject PowerPoint.Application
# ReadOnly=msoTrue, Untitled=msoFalse, WithWindow=msoFalse (no window pops up)
$pres = $app.Presentations.Open($src, -1, 0, 0)
try {
  $n = $pres.Slides.Count
  for ($i = 1; $i -le $n; $i++) {
    $pres.Slides.Item($i).Export((Join-Path $out ('slide_{0:D3}.png' -f $i)), 'PNG', $w, $h)
    Write-Output "slide $i/$n"
  }
} finally {
  $pres.Close()
  if ($app.Presentations.Count -eq 0) { $app.Quit() }
  [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($app)
}
"""


def render_pptx_slides(pptx: Path, out_dir: Path, width: int, height: int) -> dict[int, Path]:
    """Export every slide to PNG with Microsoft PowerPoint. Returns {slide index: png} (empty if unavailable)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    script = out_dir / "export_slides.ps1"
    script.write_text(PPT_EXPORT_PS1, encoding="utf-8-sig")
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script),
             str(pptx.resolve()), str(out_dir.resolve()), str(width), str(height)],
            capture_output=True, text=True, timeout=900,
        )
        if proc.returncode != 0:
            print(f"[docvideo] PowerPoint export failed: {proc.stderr.strip()[-600:]}")
    except Exception as exc:  # PowerPoint missing, timeout ...
        print(f"[docvideo] PowerPoint export unavailable: {exc}")
    found = {}
    for png in out_dir.glob("slide_*.png"):
        m = re.search(r"slide_(\d+)\.png$", png.name)
        if m:
            found[int(m.group(1))] = png
    return found


def pptx_scenes(path: Path, work: Path, W: int, H: int, source: str, progress: Callable[[str], None]) -> list[dict[str, Any]]:
    info = extract_pptx(path)
    aspect = info["width"] / max(1, info["height"])
    long_edge = max(1920, W, H)
    sw, sh = (long_edge, round(long_edge / aspect)) if aspect >= 1 else (round(long_edge * aspect), long_edge)
    progress("slides")
    pngs = render_pptx_slides(path, work / "slides", sw, sh)
    scenes = []
    for s in info["slides"]:
        if s["hidden"]:
            continue
        slide_text = clean_text("\n".join(x for x in (s["title"], s["body"]) if x))
        if source == "notes":
            text = s["notes"]
        elif source == "slide":
            text = slide_text
        else:  # auto: speaker notes first, then what is written on the slide
            text = s["notes"] or slide_text
        png = pngs.get(s["index"])
        scenes.append({
            "title": s["title"], "text": text, "images": [png] if png else [],
            "slide": bool(png), "card_title": not png,  # no renderer: title card instead of the slide
            "label": f"Slide {s['index']}",
        })
    return scenes


# ------------------------------------------------------------------ Word
def docx_scenes(path: Path, work: Path, max_chars: int = 600, read_titles: bool = True) -> list[dict[str, Any]]:
    """Split a Word document into scenes at headings; pictures stay with their section."""
    from docx import Document
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(str(path))
    img_dir = work / "doc_images"
    img_dir.mkdir(parents=True, exist_ok=True)
    scenes: list[dict[str, Any]] = []
    cur: dict[str, Any] = {"title": "", "paras": [], "images": []}
    saved: dict[str, Path] = {}

    def flush(cont: bool = False) -> None:
        nonlocal cur
        if cur["paras"] or cur["images"] or cur["title"]:
            scenes.append(cur)
        cur = {"title": cur["title"] if cont else "", "paras": [], "images": [], "cont": cont}

    def pictures(el) -> list[Path]:
        out = []
        for blip in el.iter(qn("a:blip")):
            rid = blip.get(qn("r:embed"))
            part = doc.part.related_parts.get(rid) if rid else None
            if part is None:
                continue
            ext = Path(str(part.partname)).suffix.lower()
            if ext == ".jpeg":
                ext = ".jpg"
            if ext not in PICTURE_EXTS:
                continue
            if rid not in saved:
                dst = img_dir / f"img_{len(saved) + 1:03d}{ext}"
                dst.write_bytes(part.blob)
                saved[rid] = dst
            out.append(saved[rid])
        return out

    for el in doc.element.body.iterchildren():
        if el.tag == qn("w:p"):
            p = Paragraph(el, doc)
            style = (p.style.name if p.style is not None else "") or ""
            text = clean_text(p.text)
            imgs = pictures(el)
            if style.startswith("Heading") or style == "Title":
                if text:
                    flush()
                    cur["title"] = text
            elif text:
                size = sum(len(x) for x in cur["paras"])
                if cur["paras"] and size + len(text) > max_chars:
                    flush(cont=True)
                cur["paras"].append(text)
            cur["images"] += imgs
        elif el.tag == qn("w:tbl"):
            t = Table(el, doc)
            rows = []
            for r in t.rows:
                cells = []
                for cell in r.cells:
                    if cell.text.strip() and (not cells or cells[-1] != cell.text.strip()):
                        cells.append(cell.text.strip())
                if cells:
                    rows.append(" · ".join(cells))
            if rows:
                cur["paras"].append(clean_text("\n".join(rows)))
            cur["images"] += pictures(el)
    flush()

    out = []
    for sc in scenes:
        body = "\n".join(sc["paras"])
        parts = [body]
        if read_titles and sc["title"] and not sc.get("cont"):
            parts.insert(0, sc["title"] + ("។" if not re.search(r"[។៕.!?:]$", sc["title"]) else ""))
        out.append({
            "title": sc["title"], "text": clean_text("\n".join(p for p in parts if p)),
            "images": list(dict.fromkeys(sc["images"])), "slide": False, "card_title": not sc.get("cont"),
            "label": sc["title"][:40] or "Section",
        })
    return [s for s in out if s["text"] or s["images"]]


def split_caption_units(text: str, start: float, end: float, max_chars: int) -> list[dict[str, Any]]:
    """Cut one spoken sentence into on-screen captions of at most ~max_chars.

    Works on syllable units, so unspaced Khmer is cut between syllables, preferring a
    space or punctuation once the piece is 60 % full. Time is shared out by unit weight.
    """
    units = caption_units(re.sub(r"\s*\n\s*", " ", text).strip())
    if not units:
        return []
    pieces: list[list[dict[str, Any]]] = [[]]
    for u in units:
        cur = pieces[-1]
        size = sum(len(x["text"]) for x in cur)
        if cur and size + len(u["text"].rstrip()) > max_chars:
            # step back to the last natural break inside the piece, if there is one late enough
            cut = next((k for k in range(len(cur) - 1, 0, -1)
                        if re.search(r"[\s​។៕,!?:;]$", cur[k - 1]["text"])
                        and sum(len(x["text"]) for x in cur[:k]) >= max_chars * 0.6), None)
            if not cut:
                # forced cut: never right after a lone consonant (ក|ម្ពុជា is one word)
                cut = next((k for k in range(len(cur), max(0, len(cur) - 3), -1)
                            if not re.fullmatch("[ក-អ]", cur[k - 1]["text"].strip())), len(cur))
            pieces[-1], rest = cur[:cut], cur[cut:]
            pieces.append(rest)
        pieces[-1].append(u)
    # a short leftover reads badly on its own (e.g. 0.7 s): join it to the caption before
    if len(pieces) > 1:
        tail = sum(len(x["text"]) for x in pieces[-1])
        prev = sum(len(x["text"]) for x in pieces[-2])
        if tail < max_chars * 0.4 and prev + tail <= max_chars * 1.3:
            last = pieces.pop()
            pieces[-1] = pieces[-1] + last
    total = sum(u["w"] for u in units) or 1
    out, acc = [], 0
    for p in pieces:
        if not p:
            continue
        w = sum(u["w"] for u in p)
        a = start + (end - start) * acc / total
        b = start + (end - start) * (acc + w) / total
        acc += w
        out.append({"start": a, "end": b, "text": "".join(u["text"] for u in p).strip()})
    return out


def txt_scenes(path: Path, read_titles: bool = True) -> list[dict[str, Any]]:
    """Plain text: a blank line starts a new scene; a short first line (no full stop) is its title."""
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    scenes = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n")):
        lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
        if not lines:
            continue
        title = ""
        if len(lines) > 1 and len(lines[0]) <= 80 and not re.search(r"[។៕.!?]$", lines[0]):
            title = lines[0]
            if not read_titles:
                lines = lines[1:]
        if title and read_titles:
            lines[0] = title + "។"
        scenes.append({"title": title, "text": clean_text("\n".join(lines)), "images": [], "slide": False,
                       "card_title": True, "label": (title or lines[0])[:40]})
    return scenes


# ------------------------------------------------------------------ assets
def make_card_background(dst: Path, W: int, H: int, theme: str) -> Path:
    """Soft diagonal gradient used behind title cards (no text: titles are text clips)."""
    import numpy as np
    from PIL import Image

    a, b = CARD_THEMES.get(theme, CARD_THEMES["navy"])
    ca = np.array([int(a[i:i + 2], 16) for i in (1, 3, 5)], dtype=np.float32)
    cb = np.array([int(b[i:i + 2], 16) for i in (1, 3, 5)], dtype=np.float32)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    q = np.clip((xx / max(1, W) * 0.6 + yy / max(1, H) * 0.4), 0, 1)[..., None]
    img = ca * (1 - q) + cb * q
    Image.fromarray(img.astype(np.uint8)).save(dst)
    return dst


# ------------------------------------------------------------------ clip factories (mirror static/core.js)
def snap(t: float, fps: float) -> float:
    return round(round(t * fps) / fps, 4)


def visual_clip(media: dict[str, Any], track: str, start: float, dur: float, W: int, H: int, fit: str) -> dict[str, Any]:
    return {
        "id": nid(), "track": track, "type": media["kind"], "media": media["id"], "start": start, "in": 0,
        "dur": dur, "speed": 1, "enabled": True, "volume": 1, "mute": False, "fadeIn": 0, "fadeOut": 0,
        "trans": {"type": "none", "dur": 0.5},
        "x": W / 2, "y": H / 2, "scale": 1, "rot": 0, "opacity": 1, "fit": fit, "flipH": False, "flipV": False,
        "crop": {"l": 0, "r": 0, "t": 0, "b": 0}, "kf": {}, "fx": dict(FX_DEFAULT),
        "key": {"on": False, "color": "#00ff00", "similarity": 0.3, "blend": 0.1, "spill": True},
    }


def audio_clip(media: dict[str, Any], track: str, start: float, dur: float, volume: float = 1.0) -> dict[str, Any]:
    return {
        "id": nid(), "track": track, "type": "audio", "media": media["id"], "start": start, "in": 0, "dur": dur,
        "speed": 1, "enabled": True, "volume": volume, "mute": False, "fadeIn": 0, "fadeOut": 0,
        "trans": {"type": "none", "dur": 0.5},
    }


def text_clip(track: str, start: float, dur: float, text: str, x: float, y: float, **props: Any) -> dict[str, Any]:
    c = {
        "id": nid(), "track": track, "type": "text", "start": start, "dur": dur, "enabled": True,
        "x": x, "y": y, "text": text, "font": "Kantumruy Pro", "size": 72, "color": "#ffffff", "bold": True,
        "outline": 0, "outlineColor": "#000000", "box": False, "boxColor": "#000000", "boxOpacity": 0.6,
        "boxPad": 16, "shadow": False, "scale": 1, "rot": 0, "opacity": 1, "kf": {}, "fadeIn": 0, "fadeOut": 0,
        "trans": {"type": "none", "dur": 0.5},
    }
    c.update(props)
    return c


def layout(W: int, H: int) -> dict[str, float]:
    """Caption/title layout, including the short-edge scale for 1080p caption sizes."""
    portrait, square = H > W * 1.2, abs(W - H) <= W * 0.2
    k = min(W, H) / 1080
    frame = {"k": k, "cap_mid_y": H * 0.5, "cap_top_y": H * (0.2 if portrait else 0.14)}
    if portrait:
        return {**frame, "cap_size": 64 * k, "cap_y": H * 0.76, "cap_chars": 26, "title_size": 84 * k, "title_y": H * 0.2}
    if square:
        return {**frame, "cap_size": 58 * k, "cap_y": H * 0.84, "cap_chars": 32, "title_size": 84 * k, "title_y": H * 0.14}
    return {**frame, "cap_size": 60 * k, "cap_y": H * 0.87, "cap_chars": 46, "title_size": 96 * k, "title_y": H * 0.12}


def caption_props(opts: dict[str, Any], lay: dict[str, float], font: str, *,
                  fonts: dict[str, Any] | None = None) -> dict[str, Any]:
    style = opts.get("cap_style", "outline")
    p: dict[str, Any] = {
        "font": font, "size": round(lay["cap_size"]), "color": opts.get("cap_color", "#ffffff"), "bold": True,
        "capAnim": opts.get("cap_anim", "karaoke"), "hlColor": opts.get("hl_color", "#ffd60a"),
    }
    if style == "box":
        p.update(box=True, boxColor="#000000", boxOpacity=0.6, boxPad=14)
    else:
        p.update(outline=max(2, round(lay["cap_size"] / 14)), outlineColor="#000000", shadow=True)
    entrance = opts.get("cap_entrance", "pop")
    if entrance == "pop":
        p.update(kf={"scale": [[0, 0.8], [0.12, 1.06], [0.22, 1]]}, kfEase=True)
    elif entrance == "fade":
        p.update(fadeIn=0.15, fadeOut=0.1)
    elif entrance == "slide":
        p["_slide"] = True
    if "caption" in opts:
        caption = clean_caption_style(opts["caption"])
        family = caption.get("font")
        if family and (fonts is None or family in fonts):
            p["font"] = family
        if caption.get("size") is not None:
            p["size"] = round(caption["size"] * lay["k"])
        for key in ("color", "bold", "outlineColor", "shadow", "box", "boxColor", "boxOpacity", "hlColor"):
            if key in caption:
                p[key] = caption[key]
        for key in ("letterSpacing", "outline", "boxPad"):  # px at 1080p, like size
            if key in caption:
                p[key] = round(caption[key] * lay["k"], 2)
        if "anim" in caption:
            p["capAnim"] = caption["anim"]
        y_key = {"top": "cap_top_y", "middle": "cap_mid_y", "bottom": "cap_y"}
        p["y"] = lay[y_key[caption.get("position", "bottom")]]
    return p


# ------------------------------------------------------------------ main builder
def build_project(
    *,
    doc_path: Path,
    pdir: Path,
    project: dict[str, Any],
    opts: dict[str, Any],
    synth: Callable[[str, int], tuple[Path, list[dict[str, Any]]]],
    analyze: Callable[[Path, str], dict[str, Any]],
    fonts: dict[str, Any],
    job: dict[str, Any],
    bgm_path: Path | None = None,
    tts_meta: dict[str, Any] | None = None,
    scene_images: Callable[[int, dict[str, Any]], list[tuple[Path, dict[str, Any]]]] | None = None,
) -> dict[str, Any]:
    """Fill `project` (a fresh default project) from the document. Mutates and returns it."""
    W, H, fps = int(project["width"]), int(project["height"]), float(project.get("fps", 30))
    work = pdir / "cache" / "docvideo"
    work.mkdir(parents=True, exist_ok=True)

    def check() -> None:
        if job.get("cancel"):
            raise Cancelled()

    def stage(name: str, **kw: Any) -> None:
        job["stage"] = name
        job.update(kw)
        check()

    # 1. scenes
    # overall progress (0..1) only ever moves forward: each step owns a slice, narration the largest,
    # shared out over the scenes by text length (synthesize() fills a scene's slice sentence by sentence)
    has_stock = scene_images is not None
    p_tts0 = 0.20 if has_stock else 0.06
    p_tts1 = 0.95 if bgm_path is not None else 0.97
    stage("read", progress=0.01)
    ext = doc_path.suffix.lower()
    if ext == ".pptx":
        scenes = pptx_scenes(doc_path, work, W, H, opts.get("source", "auto"), lambda s: stage(s, progress=0.02))
    elif ext == ".docx":
        scenes = docx_scenes(doc_path, work, read_titles=bool(opts.get("read_titles", True)))
    elif ext == ".txt":
        scenes = txt_scenes(doc_path, read_titles=bool(opts.get("read_titles", True)))
    else:
        raise RuntimeError(f"Unsupported document type {ext} (use .pptx, .docx or .txt)")
    if not scenes:
        raise RuntimeError("រកមិនឃើញអត្ថបទ ឬរូបភាពក្នុងឯកសារ (No text or pictures found)")
    job["scenes"] = len(scenes)
    job["scene_labels"] = [str(s.get("title") or s.get("label") or "")[:60] for s in scenes]
    job["progress"] = 0.05 if has_stock else p_tts0
    # pictures found for scenes that have none (Text -> video: free stock photos), with their licence/credit
    stock_info: dict[Path, dict[str, Any]] = {}
    if scene_images is not None:
        for i, sc in enumerate(scenes):
            stage("stock", scene=i + 1, progress=0.05 + (p_tts0 - 0.06) * i / len(scenes))
            if sc["images"]:
                continue
            try:
                found = scene_images(i, sc)
            except Cancelled:
                raise
            except Exception:
                found = []
            sc["images"] = [p for p, _ in found]
            stock_info.update({p: x for p, x in found})

    lay = layout(W, H)
    font = next((f for f in ("Kantumruy Pro", "Khmer OS Battambang", "Khmer OS Siemreap", "Leelawadee UI") if f in fonts),
                "Kantumruy Pro")
    cap = caption_props(opts, lay, font, fonts=fonts)
    scene_styles = opts.get("scene_styles") or []
    lead, gap = 0.3, max(0.0, float(opts.get("gap", 0.6)))
    silent_dur = max(1.0, float(opts.get("silent_dur", 3.0)))
    trans = opts.get("transition", "dissolve")
    ken = bool(opts.get("ken_burns", True))

    # 2. media for visuals
    stage("media", progress=p_tts0 - 0.01)
    media: dict[str, dict[str, Any]] = project["media"]
    by_path: dict[Path, dict[str, Any]] = {}

    def add_media(src: Path, name: str) -> dict[str, Any]:
        if src in by_path:
            return by_path[src]
        dst = pdir / "media" / f"{nid()[:6]}_{re.sub(r'[^A-Za-z0-9_.-]+', '_', src.name)}"
        dst.write_bytes(src.read_bytes())
        m = analyze(dst, name)
        if src in stock_info:  # free stock photo: keep where it came from and whom to credit
            x = stock_info[src]
            m["name"] = f"🖼 {x.get('title', name)}"[:60]
            m["stock"] = {k: x.get(k) for k in ("page", "license", "artist")}
            if x.get("credit"):
                m["credit"] = x["credit"]
        media[m["id"]] = m
        by_path[src] = m
        return m

    card = None
    if any(not s["images"] for s in scenes):
        card = add_media(make_card_background(work / "card_bg.png", W, H, opts.get("theme", "navy")), "🎨 Background")

    # 3. narration + layout
    clips: list[dict[str, Any]] = []
    t = 0.0
    weights = [len(sc["text"].strip()) + 15 for sc in scenes]  # silent slides still take a moment
    edges = [p_tts0 + (p_tts1 - p_tts0) * sum(weights[:k]) / sum(weights) for k in range(len(scenes) + 1)]
    for i, sc in enumerate(scenes):
        stage("tts", scene=i + 1, progress=edges[i], span=[edges[i], edges[i + 1]], unit=0, units=0)
        voice_m, segs = None, []
        if sc["text"].strip():
            wav, segs = synth(sc["text"], 120)  # whole sentences for natural prosody
            check()
            voice_m = analyze(wav, f"🎙 {sc['label']}")
            if tts_meta is not None:  # lets the editor change the text and regenerate this voice
                voice_m["tts"] = {**tts_meta, "text": sc["text"], "max_chars": 120}
            media[voice_m["id"]] = voice_m
        vdur = float(voice_m["duration"]) if voice_m else 0.0
        dur = snap(max(lead + vdur + gap if voice_m else silent_dur, float(opts.get("min_scene") or 0)), fps)
        start = snap(t, fps)

        # visuals: the slide, the section's pictures (shared out over the scene) or a title card
        pics = [add_media(p, p.name) for p in sc["images"]] or [card]
        n = len(pics)
        for j, m in enumerate(pics):
            a = snap(start + dur * j / n, fps)
            b = snap(start + dur * (j + 1) / n, fps)
            fit = "fit"
            if m.get("width") and m.get("height"):
                fit = "fit" if abs(m["width"] / m["height"] - W / H) < 0.04 else "blur"
            if m is card or (m.get("stock") and opts.get("stock_fit", "fill") == "fill"):
                fit = "fill"  # stock photos fill the frame (TikTok style); fit = "blur" keeps the whole photo
            vc = visual_clip(m, "V1", a, round(b - a, 4), W, H, fit)
            if (i > 0 or j > 0) and trans != "none":
                vc["trans"] = {"type": trans, "dur": 0.5}
            if ken and m is not card:
                z0, z1 = (1.0, 1.06) if (i + j) % 2 == 0 else (1.06, 1.0)
                vc["kf"] = {"scale": [[0, z0], [vc["dur"], z1]]}
            clips.append(vc)

        # title on cards (and on Word pictures), so the section heading is always on screen
        if sc["title"] and (sc.get("card_title") or not sc["slide"]):
            on_card = pics[0] is card
            ty = H * 0.42 if on_card else lay["title_y"]
            clips.append(text_clip(
                "T2", start, min(dur, float(opts.get("title_secs") or dur)), sc["title"], W / 2, ty, font=font, size=round(lay["title_size"] * (1 if on_card else 0.7)),
                shadow=True, box=not on_card, boxColor="#000000", boxOpacity=0.5, boxPad=18, fadeIn=0.4, fadeOut=0.3,
                color="#1a1a1a" if on_card and opts.get("theme") == "light" else "#ffffff",
            ))

        if voice_m:
            vclip = audio_clip(voice_m, "A1", snap(start + lead, fps), round(vdur, 4))
            clips.append(vclip)
            if opts.get("captions", True):
                scene_style = clean_caption_style(scene_styles[i]) if i < len(scene_styles) else {}
                scene_cap = cap
                if scene_style:
                    effective = {**clean_caption_style(opts.get("caption")), **scene_style}
                    scene_cap = caption_props({**opts, "caption": effective}, lay, font, fonts=fonts)
                cap_y = scene_cap.get("y", lay["cap_y"])
                clip_props = {key: value for key, value in scene_cap.items() if key not in ("y", "_slide")}
                caps = [p for sg in segs for p in split_caption_units(
                    sg["text"], float(sg["start"]), float(sg["end"]), int(opts.get("cap_chars") or lay["cap_chars"]))]
                for sg in caps:
                    cs = snap(start + lead + float(sg["start"]), fps)
                    cd = max(0.4, round(float(sg["end"]) - float(sg["start"]), 4))
                    c = text_clip("T1", cs, cd, sg["text"], W / 2, cap_y,
                                  **{key: dict(value) if isinstance(value, dict) else value
                                     for key, value in clip_props.items()})
                    c["voice"] = vclip["id"]  # regenerating the voice replaces its captions
                    if scene_cap.get("_slide"):
                        c["kf"] = {"y": [[0, cap_y + lay["cap_size"]], [0.2, cap_y]]}
                        c["kfEase"] = True
                        c["fadeIn"] = 0.2
                    clips.append(c)
        t = start + dur
        job["progress"] = edges[i + 1]
    job.pop("span", None)
    job["video_dur"] = round(t, 2)

    if opts.get("focus"):  # recorded steps: zoom, red box, pointer
        import spotlight
        spotlight.add(clips, opts["focus"], W, H, work=work, add_media=add_media, visual_clip=visual_clip)

    # 4. background music, looped under the whole video (ducked under the voice by the mixer)
    if bgm_path is not None:
        stage("music", progress=p_tts1)
        m = analyze(bgm_path, f"🎵 {bgm_path.name}")
        media[m["id"]] = m
        md = float(m.get("duration") or 0)
        if md > 1:
            pos, vol = 0.0, float(opts.get("bgm_volume", 0.35))
            while pos < t - 0.05:
                d = round(min(md, t - pos), 4)
                clips.append(audio_clip(m, "A2", snap(pos, fps), d, vol))
                pos += d
            music = [c for c in clips if c["track"] == "A2"]
            music[0]["fadeIn"] = min(1.5, music[0]["dur"] / 2)
            music[-1]["fadeOut"] = min(2.5, music[-1]["dur"] / 2)

    project["clips"] = clips
    job["progress"] = 0.98
    return project
