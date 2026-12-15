"""
Tutorial video (.mp4, 1920x1080, 30 fps) from a PresentationPlan.

Slides are drawn by Chromium because it shapes Khmer correctly (Pillow's basic layout breaks subscripts). Speech
comes from `speak(text, voice) -> (samples, sample_rate, [{start, end, text}])`; the default is Microsoft Edge TTS.
Captions follow the spoken sentences and are also written to an .srt next to the video.
"""

from __future__ import annotations

import asyncio
import base64
import html
import io
import re
import subprocess
import time
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable

import numpy as np
from PIL import Image

from khbreak import khmer_breaks
from structurer import PresentationPlan, SlideItem
from themes import LABELS, theme

W, H, FPS, SR = 1920, 1080, 30, 48000
GAP = 0.7  # silence after each slide, with the cross-fade inside it
FADE = 8  # frames
Speak = Callable[[str, str], "tuple[np.ndarray, int, list[dict[str, Any]]]"]


class VideoCancelled(Exception):
    pass


class SpeechError(RuntimeError):
    """The online voice service did not answer."""


# ------------------------------------------------------------------ speech
def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in re.findall(r"[^។៕.!?]+(?:[។៕!?]+|\.(?!\s|$)[^។៕.!?]*|\.)*", text) if s.strip(" ។.!?")]


def decode(path: Path) -> np.ndarray:
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                       capture_output=True, check=True)
    return np.frombuffer(r.stdout, dtype=np.float32)


def edge_speaker(work: Path, cancelled: Callable[[], bool] = lambda: False) -> Speak:
    import edge_tts

    async def fetch(text: str, voice: str, dst: Path) -> None:
        task = asyncio.ensure_future(edge_tts.Communicate(text, voice).save(str(dst)))
        end = time.monotonic() + 25
        while not task.done():  # the service sometimes hangs: give up in time, and notice Cancel at once
            if cancelled() or time.monotonic() > end:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                raise VideoCancelled() if cancelled() else TimeoutError("no answer")
            await asyncio.wait([task], timeout=0.3)
        task.result()

    def speak(text: str, voice: str):
        work.mkdir(parents=True, exist_ok=True)
        parts, segs, cursor = [], [], 0.0
        for s in split_sentences(text):
            mp3 = work / "edge.mp3"
            for attempt in range(4):
                try:
                    asyncio.run(fetch(s, voice, mp3))
                    break
                except VideoCancelled:
                    raise
                except Exception as exc:
                    if attempt == 3:
                        raise SpeechError(f"សេវាសំឡេង Online មិនដំណើរការ (Edge TTS): {exc}") from exc
                    for _ in range(5 * (attempt + 1)):
                        if cancelled():
                            raise VideoCancelled()
                        time.sleep(0.2)
            wav = decode(mp3)
            parts.append(wav)
            segs.append({"start": cursor, "end": cursor + len(wav) / SR, "text": s})
            cursor += len(wav) / SR
        return np.concatenate(parts), SR, segs

    return speak


# ------------------------------------------------------------------ slides
def _data_uri(path: str | None) -> str:
    if not path or not Path(path).exists():
        return ""
    try:
        im = Image.open(path).convert("RGB")
        im.thumbnail((1600, 1200))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=92)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return ""


def slide_html(plan: PresentationPlan, slide: SlideItem, index: int, total: int, captions: bool) -> str:
    t = theme(plan.template_style)
    e = html.escape
    shot = _data_uri(slide.screenshot_path)
    cover = slide.kind == "cover"
    brand = e(plan.company_name or plan.title)
    items = "".join(f"<li>{e(b)}</li>" for b in slide.bullets[:6])
    tag = "ol" if plan.template_style == "tutorial" and slide.kind == "section" else "ul"
    who = " · ".join(e(x) for x in (plan.company_name, plan.role_name and
                     f"{LABELS[plan.language]['role']} {plan.role_name}", plan.date) if x)
    text = (f"<h1>{e(plan.title)}</h1><p class=sub>{e(plan.subtitle)}</p><p class=who>{who}</p>" if cover
            else f"<{tag} class=fit>{items}</{tag}>")
    return f"""<!doctype html><meta charset=utf-8><style>
*{{box-sizing:border-box;margin:0}}
body{{width:{W}px;height:{H}px;overflow:hidden;position:relative;background:#{t['bg']};color:#{t['text']};
 font-family:"Segoe UI","Khmer OS Battambang","Leelawadee UI",sans-serif}}
h1,h2{{font-family:"Segoe UI Semibold","Khmer OS Muol Light","Leelawadee UI",sans-serif;font-weight:400}}
header{{height:132px;padding:0 80px;display:flex;align-items:center;gap:28px;background:#{t['primary_dark']};color:#fff}}
header i{{width:10px;height:60px;border-radius:5px;background:#{t['accent']}}}
header h2{{flex:1;font-size:46px;line-height:1.6;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
header span{{font-size:26px;opacity:.75}}
main{{position:absolute;left:80px;right:80px;top:{60 if cover else 172}px;bottom:{210 if captions else 90}px;display:flex;gap:64px;align-items:center}}
.txt{{flex:1;min-width:0;max-height:100%}}
.shot{{flex:0 0 {54 if shot else 0}%;display:flex;justify-content:center}}
.shot img{{max-width:100%;max-height:{H - (330 if captions else 220) - (0 if cover else 60)}px;border-radius:14px;border:1px solid #cbd5e1;box-shadow:0 18px 50px #0f172a33}}
.fit{{font-size:38px;line-height:1.65;padding-left:1.4em}} li{{margin-bottom:.5em;overflow-wrap:anywhere}}
li::marker{{color:#{t['accent']};font-weight:700}}
.cover{{background:linear-gradient(135deg,#{t['primary_dark']},#{t['primary']});color:#fff}}
.cover h1{{font-size:72px;line-height:1.5;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:4;-webkit-box-orient:vertical;overflow:hidden}}
.cover .sub{{font-size:40px;margin-top:20px;padding-top:24px;border-top:8px solid #{t['accent']}}} .cover .who{{font-size:28px;margin-top:24px;opacity:.85}}
footer{{position:absolute;left:80px;right:80px;bottom:{150 if captions else 24}px;font-size:22px;color:#{t['muted']}}}
#cap{{position:absolute;left:0;right:0;bottom:0;height:140px;background:#0f172a;color:#fff;font-size:38px;line-height:1.5;
 padding:0 120px;display:{'flex' if captions else 'none'};align-items:center;justify-content:center;text-align:center}}
</style><body class="{'cover' if cover else ''}">
{'' if cover else f'<header><i></i><h2>{e(slide.title)}</h2><span>{index} / {total}</span></header>'}
<main><div class=txt>{text}</div>{f'<div class=shot><img src="{shot}"></div>' if shot else ''}</main>
{'' if cover else f'<footer>{brand}</footer>'}
<div id=cap></div>
<script>document.fonts.ready.then(()=>{{const b=document.querySelector('.fit'),m=document.querySelector('main');
if(b){{let s=38;while(s>20&&(b.scrollHeight>m.clientHeight))b.style.fontSize=--s+'px'}}window.ok=1}})</script>"""


def _cap_units(segs: list[dict[str, Any]], limit: int = 95) -> list[dict[str, Any]]:
    """Long sentences become several captions, cut at spaces, timed by length."""
    out = []
    for s in segs:
        lines = [""]
        for w in re.findall(r"[^\s\u200b]+\s*", khmer_breaks(s["text"])):  # Khmer has no spaces: cut between words
            if lines[-1] and len(lines[-1]) + len(w.rstrip()) > limit:
                lines.append("")
            lines[-1] += w
        lines = [x.strip() for x in lines]
        total, at = sum(map(len, lines)) or 1, s["start"]
        for ln in lines:
            end = at + (s["end"] - s["start"]) * len(ln) / total
            out.append({"start": at, "end": end, "text": ln})
            at = end
    return out


def _with_cover(slides: list[SlideItem]) -> list[SlideItem]:
    """The overview becomes two pictures: a cover for the greeting, then the overview with its own text."""
    out = []
    for s in slides:
        if s.kind == "overview" and not out:
            said = split_sentences(s.narration)
            first = said[:2] if len(said) > 2 else said[:1]
            out.append(replace(s, kind="cover", narration=" ".join(first)))
            s = replace(s, narration=" ".join(said[len(first):]))
            if not s.narration and not s.bullets:
                continue
        out.append(s)
    return out


def _stamp(t: float) -> str:
    ms = round(t * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def generate_video(plan: PresentationPlan, output_path: str, work_dir: str, voice: str | list[str] | None = None,
                   voice_mode: str = "single", speak: Speak | None = None, captions: bool = True,
                   progress: Callable[[float, str], None] = lambda p, m: None,
                   cancelled: Callable[[], bool] = lambda: False) -> str:
    """Write the MP4 and its .srt. With voice_mode "multi" the given voices take turns, slide by slide."""
    import soundfile as sf
    from playwright.sync_api import sync_playwright

    work, out = Path(work_dir), Path(output_path)
    work.mkdir(parents=True, exist_ok=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    default = (["km-KH-SreymomNeural", "km-KH-PisethNeural"] if plan.language == "km"
               else ["en-US-AriaNeural", "en-US-GuyNeural"])
    voices = ([voice] if isinstance(voice, str) else list(voice or [])) or default[:1]
    if voice_mode == "multi" and not voice:
        voices = default
    speak = speak or edge_speaker(work, cancelled)
    slides = _with_cover(plan.slides)
    total = len(slides)
    if not slides:
        raise ValueError("មិនមានស្លាយសម្រាប់បង្កើតវីដេអូ")

    def check() -> None:
        if cancelled():
            raise VideoCancelled()

    # 1. all speech first: the slow part, and it decides every duration
    audio: list[np.ndarray] = []
    timed: list[list[dict[str, Any]]] = []
    for i, s in enumerate(slides):
        check()
        progress(0.55 * i / total, f"🎙 កំពុងបង្កើតសំឡេង {i + 1}/{total}...")
        text = s.narration.strip()
        if split_sentences(text):  # not empty and not only punctuation
            wav, sr, segs = speak(text, voices[i % len(voices)] if voice_mode == "multi" else voices[0])
            check()
            wav = np.asarray(wav, dtype=np.float32).squeeze()
            if sr != SR:
                n = round(len(wav) * SR / sr)
                wav = np.interp(np.linspace(0, len(wav) - 1, n), np.arange(len(wav)), wav).astype(np.float32)
        else:
            wav, segs = np.zeros(3 * SR, dtype=np.float32), []
        frames = round((len(wav) / SR + GAP) * FPS)  # whole frames, so sound and picture cannot drift apart
        audio.append(np.pad(wav, (0, max(0, frames * SR // FPS - len(wav))))[:frames * SR // FPS])
        timed.append(_cap_units(segs))

    # 2. pictures: one per caption, plus a short cross-fade between slides
    show: list[tuple[Path, int]] = []
    srt, start = [], 0
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": W, "height": H})
            prev: Path | None = None
            for i, s in enumerate(slides):
                check()
                progress(0.55 + 0.2 * i / total, f"🖼 កំពុងគូរស្លាយ {i + 1}/{total}...")
                page.set_content(slide_html(plan, s, i + 1, total, captions))
                page.wait_for_function("window.ok===1")
                n = len(audio[i]) * FPS // SR
                cues = timed[i] if captions else []
                marks = [round(c["start"] * FPS) for c in cues] or [0]
                marks[0] = 0
                marks.append(n)
                for k in range(len(marks) - 1):
                    if marks[k + 1] <= marks[k]:
                        continue
                    if captions:
                        page.evaluate("t=>{document.getElementById('cap').textContent=t}", cues[k]["text"] if cues else "")
                    png = work / f"s{i:03d}_{k:03d}.png"
                    page.screenshot(path=str(png))
                    hold = marks[k + 1] - marks[k]
                    if k == 0 and prev is not None and hold > FADE + 2:
                        a, b = Image.open(prev).convert("RGB"), Image.open(png).convert("RGB")
                        for f in range(FADE):
                            mix = work / f"s{i:03d}_f{f}.png"
                            Image.blend(a, b, (f + 1) / (FADE + 1)).save(mix)
                            show.append((mix, 1))
                        hold -= FADE
                    show.append((png, hold))
                    prev = png
                for c in timed[i]:
                    srt.append((start / FPS + c["start"], start / FPS + c["end"], c["text"]))
                start += n
        finally:
            browser.close()

    # 3. one encode
    check()
    sf.write(str(work / "voice.wav"), np.concatenate(audio), SR)
    lst = work / "frames.txt"
    rows = ["ffconcat version 1.0"]
    for png, n in show:
        rows += [f"file '{png.name}'", f"duration {n / FPS:.6f}"]
    rows.append(f"file '{show[-1][0].name}'")
    lst.write_text("\n".join(rows), encoding="utf-8")
    length = start / FPS
    log = work / "ffmpeg.log"
    tmp = work / "video.mp4"
    with log.open("w", encoding="utf-8") as err:
        proc = subprocess.Popen(
            ["ffmpeg", "-y", "-v", "error", "-progress", "pipe:1", "-f", "concat", "-i", str(lst), "-i", str(work / "voice.wav"),
             # fps + tpad: without them the last picture has no length and the video ends before the sound
             "-vf", f"fps={FPS},tpad=stop={FPS}:stop_mode=clone", "-af", "loudnorm=I=-16:TP=-1.5", "-ar", str(SR), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
             "-tune", "stillimage", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
             "-t", f"{length:.3f}", "-movflags", "+faststart", str(tmp)],
            stdout=subprocess.PIPE, stderr=err, text=True)
        try:
            for line in proc.stdout:
                check()
                m = re.match(r"out_time_us=(\d+)", line)
                if m:
                    progress(0.75 + 0.25 * min(1.0, int(m.group(1)) / 1e6 / length), "🎬 កំពុង Render វីដេអូ...")
            code = proc.wait()
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    if code:
        raise RuntimeError("FFmpeg: " + log.read_text(encoding="utf-8", errors="replace")[-400:])
    tmp.replace(out)
    out.with_suffix(".srt").write_text(
        "\n".join(f"{n}\n{_stamp(a)} --> {_stamp(b)}\n{t}\n" for n, (a, b, t) in enumerate(srt, 1)), encoding="utf-8")
    return str(out)
