"""
CLI entry point for generating Word, PowerPoint, and Tutorial Video
from a local project directory or a local/public URL.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from extractors import extract_from_directory, extract_from_url
from generators import generate_powerpoint, generate_word
from structurer import build_presentation_plan
from video_generator import generate_video


def run_pipeline(
    source: str,
    source_type: str = "auto",
    output_dir: str = "outputs/generated",
    language: str = "km",
    make_word: bool = True,
    make_ppt: bool = True,
    make_video: bool = True,
) -> dict:
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    if source_type == "auto":
        source_type = "url" if source.startswith(("http://", "https://")) else "directory"

    if source_type == "url":
        data = extract_from_url(source, output_dir=str(out_path / "screenshots"))
    else:
        data = extract_from_directory(source)

    plan = build_presentation_plan(data, language=language)

    results = {"title": plan.title, "source_type": source_type, "files": {}}
    if make_word:
        results["files"]["word"] = generate_word(plan, str(out_path / "presentation.docx"))
    if make_ppt:
        results["files"]["powerpoint"] = generate_powerpoint(plan, str(out_path / "presentation.pptx"))
    if make_video:
        results["files"]["video"] = generate_video(
            plan, str(out_path / "tutorial.mp4"), work_dir=str(out_path / "video_work")
        )
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Word, PowerPoint, and Video from Directory or URL")
    parser.add_argument("source", help="Local directory path or URL (http://... / https://...)")
    parser.add_argument("--type", choices=["auto", "directory", "url"], default="auto")
    parser.add_argument("--out", default="outputs/generated", help="Output directory")
    parser.add_argument("--lang", choices=["km", "en"], default="km", help="Language (km or en)")
    parser.add_argument("--no-word", action="store_true")
    parser.add_argument("--no-ppt", action="store_true")
    parser.add_argument("--no-video", action="store_true")
    args = parser.parse_args()

    res = run_pipeline(
        source=args.source,
        source_type=args.type,
        output_dir=args.out,
        language=args.lang,
        make_word=not args.no_word,
        make_ppt=not args.no_ppt,
        make_video=not args.no_video,
    )
    print("Generated successfully:", res)


if __name__ == "__main__":
    main()
