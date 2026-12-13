"""
Tutorial Video (.mp4) generator:
1. Renders each SlideItem into a 1280x720 PNG (with real screenshot if available)
2. Generates TTS voiceover (Khmer or English) via edge-tts (with silent fallback)
3. Combines each slide + audio into MP4 segments and concatenates via FFmpeg
"""

from __future__ import annotations

import asyncio
import subprocess
import textwrap
from pathlib import Path
from typing import List

from PIL import Image, ImageDraw, ImageFont

from structurer import PresentationPlan, SlideItem


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "C:/Windows/Fonts/LeelawUI.ttf",
        "C:/Windows/Fonts/KhmerUI.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _render_slide_image(slide: SlideItem, out_png: str, index: int, total: int) -> None:
    w, h = 1280, 720
    img = Image.new("RGB", (w, h), color=(248, 250, 252))
    draw = ImageDraw.Draw(img)

    # Top header bar
    draw.rectangle([(0, 0), (w, 100)], fill=(30, 58, 138))
    font_title = _load_font(34)
    font_body = _load_font(22)
    font_small = _load_font(16)

    draw.text((40, 28), slide.title[:65], fill=(255, 255, 255), font=font_title)
    draw.text((w - 120, 38), f"{index}/{total}", fill=(200, 220, 255), font=font_small)

    has_shot = bool(slide.screenshot_path and Path(slide.screenshot_path).exists())
    max_chars = 42 if has_shot else 80

    y = 135
    for bullet in slide.bullets[:6]:
        wrapped = textwrap.wrap(f"• {bullet}", width=max_chars)
        for line in wrapped[:3]:
            draw.text((45, y), line, fill=(30, 41, 59), font=font_body)
            y += 32
        y += 14

    if has_shot:
        try:
            shot = Image.open(slide.screenshot_path).convert("RGB")
            shot.thumbnail((560, 500))
            img.paste(shot, (680, 140))
        except Exception:
            pass

    # Bottom caption bar (Khmer / English narration caption)
    draw.rectangle([(0, h - 85), (w, h)], fill=(15, 23, 42))
    cap_lines = textwrap.wrap(slide.narration, width=78)[:2]
    cy = h - 72
    for cl in cap_lines:
        draw.text((40, cy), cl, fill=(248, 250, 252), font=font_small)
        cy += 28

    img.save(out_png)


async def _tts_edge(text: str, out_mp3: str, voice: str) -> bool:
    try:
        import edge_tts

        communicate = edge_tts.Communicate(text, voice)
        await communicate.save(out_mp3)
        return Path(out_mp3).exists() and Path(out_mp3).stat().st_size > 0
    except Exception:
        return False


def _create_silent_mp3(out_mp3: str, duration: int = 4) -> None:
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
            "-t", str(duration), "-q:a", "9", "-acodec", "libmp3lame", out_mp3,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )


def generate_video(
    plan: PresentationPlan,
    output_path: str,
    work_dir: str,
    voice: str | None = None,
    voice_mode: str = "single",
) -> str:
    """Generate a tutorial MP4 video from PresentationPlan."""
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)

    if not voice:
        voice = "km-KH-SreymomNeural" if plan.language == "km" else "en-US-AriaNeural"
    multi_voices = (
        ["km-KH-SreymomNeural", "km-KH-PisethNeural"]
        if plan.language == "km"
        else ["en-US-AriaNeural", "en-US-GuyNeural"]
    )
    segments: List[str] = []
    total = len(plan.slides)

    for idx, slide in enumerate(plan.slides, start=1):
        png_path = str(work / f"slide_{idx:02d}.png")
        mp3_path = str(work / f"slide_{idx:02d}.mp3")
        seg_path = str(work / f"seg_{idx:02d}.mp4")

        _render_slide_image(slide, png_path, idx, total)

        slide_voice = multi_voices[(idx - 1) % len(multi_voices)] if voice_mode == "multi" else voice
        ok = asyncio.run(_tts_edge(slide.narration, mp3_path, slide_voice))
        if not ok:
            _create_silent_mp3(mp3_path, duration=4)

        subprocess.run(
            [
                "ffmpeg", "-y",
                "-loop", "1", "-i", png_path,
                "-i", mp3_path,
                "-c:v", "libx264", "-tune", "stillimage",
                "-c:a", "aac", "-b:a", "128k",
                "-pix_fmt", "yuv420p",
                "-shortest",
                seg_path,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
        segments.append(seg_path)

    concat_list = work / "concat.txt"
    concat_list.write_text(
        "\n".join(f"file '{Path(s).resolve().as_posix()}'" for s in segments),
        encoding="utf-8",
    )

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0",
            "-i", str(concat_list), "-c", "copy", str(out),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    return str(out)
