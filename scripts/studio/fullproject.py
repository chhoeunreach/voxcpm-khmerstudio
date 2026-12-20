"""🪄 Create Full Project — backend for the guided wizard (Project → Script → Characters → Voices → Build).

Builds one complete, fully editable timeline project from the wizard's scenes:
per-scene voices (each character gets its own voice), stock photos or title cards
for visuals, animated captions (karaoke/highlight/one-word), scene titles and
looped background music. The layout mirrors docvideo.build_project (same clip
factories, caption props, Ken Burns, transitions) but scenes come straight from
the wizard — no document round-trip — so every scene keeps its own voice.

Pure Python; the server injects the TTS callback (per-scene voice), the media
analysis callback and the job dict, exactly like the docvideo flow.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable

import docvideo as DV


class Cancelled(Exception):
    pass


def normalize_scenes(raw: Any) -> list[dict[str, Any]]:
    """Wizard scenes -> [{num, title, text, voice, visual}].

    Accepts a list of dicts (AI script / document scanner / wizard state) or a
    pasted text string where blank lines separate scenes.
    """
    if isinstance(raw, str):
        raw = raw.strip()
        if not raw:
            return []
        blocks = [b.strip() for b in re.split(r"\n\s*\n", raw) if b.strip()]
        return [{"num": i, "title": "", "text": DV.clean_text(b), "voice": None, "visual": ""}
                for i, b in enumerate(blocks)]
    out: list[dict[str, Any]] = []
    for i, s in enumerate(raw or []):
        if isinstance(s, str):
            s = {"text": s}
        text = DV.clean_text(str(s.get("text") or ""))
        title = DV.clean_text(str(s.get("title") or ""))
        out.append({"num": i, "title": title, "text": text,
                    "voice": str(s.get("voice") or "") or None,
                    "visual": str(s.get("visual") or "").strip()})
    return [s for s in out if s["text"].strip() or s["title"].strip()]


def build(*, pdir: Path, project: dict[str, Any], spec: dict[str, Any],
          synth: Callable[[str, int, str | None], tuple[Path, list[dict[str, Any]]]],
          analyze: Callable[[Path, str], dict[str, Any]],
          fonts: dict[str, Any], job: dict[str, Any],
          bgm_path: Path | None = None) -> dict[str, Any]:
    """Fill `project` (a fresh default project) from the wizard spec. Mutates and returns it.

    spec keys: scenes (required), stock, stock_topic, theme, cap_*/hl_color, transition,
    ken_burns, gap, min_scene, title_secs, captions, bgm_volume, ...
    synth(text, max_chars, voice) -> (wav Path, segments) — the server owns TTS + per-scene voice.
    """
    W, H, fps = int(project["width"]), int(project["height"]), float(project.get("fps", 30))
    work = pdir / "cache" / "fullproject"
    work.mkdir(parents=True, exist_ok=True)
    scenes = normalize_scenes(spec.get("scenes"))
    if not scenes:
        raise ValueError("គ្មាន Scene — no scenes to build")

    def check() -> None:
        if job.get("cancel"):
            raise Cancelled()

    def stage(name: str, **kw: Any) -> None:
        job["stage"] = name
        job.update(kw)
        check()

    lay = DV.layout(W, H)
    font = next((f for f in ("Kantumruy Pro", "Khmer OS Battambang", "Khmer OS Siemreap", "Leelawadee UI")
                 if f in fonts), "Kantumruy Pro")
    cap = DV.caption_props(spec, lay, font, fonts=fonts)
    lead, gap = 0.3, max(0.0, float(spec.get("gap", 0.6)))
    silent_dur = max(1.0, float(spec.get("silent_dur", 3.0)))
    trans = spec.get("transition", "dissolve")
    ken = bool(spec.get("ken_burns", True))
    stock_on = bool(spec.get("stock"))
    stock_topic = str(spec.get("stock_topic") or project.get("name") or "")

    media: dict[str, dict[str, Any]] = project["media"]
    by_path: dict[Path, dict[str, Any]] = {}

    def add_media(src: Path, name: str) -> dict[str, Any]:
        if src in by_path:
            return by_path[src]
        dst = pdir / "media" / f"{DV.nid()[:6]}_{re.sub(r'[^A-Za-z0-9_.-]+', '_', src.name)}"
        dst.write_bytes(src.read_bytes())
        m = analyze(dst, name)
        media[m["id"]] = m
        by_path[src] = m
        return m

    # stock photos: one per scene, never the same picture twice in one video
    used_imgs: set[str] = set()
    scene_pics: list[list[Path]] = []
    if stock_on:
        import stock as ST
        for i, sc in enumerate(scenes):
            stage("stock", scene=i + 1)
            got = ST.pick(sc.get("visual") or "", stock_topic, used_imgs, 1, job)
            scene_pics.append([p for p, _info in got])
    else:
        scene_pics = [[] for _ in scenes]

    card = None
    if any(not pics for pics in scene_pics):
        card = add_media(DV.make_card_background(work / "card_bg.png", W, H, spec.get("theme", "navy")),
                         "🎨 Background")

    # narration + layout (same shape as docvideo.build_project: V1 visuals, A1 voice, T1 captions, T2 titles)
    clips: list[dict[str, Any]] = []
    t = 0.0
    weights = [len(sc["text"].strip()) + 15 for sc in scenes]
    p0, p1 = 0.15, 0.95 if bgm_path is not None else 0.97
    edges = [p0 + (p1 - p0) * sum(weights[:k]) / sum(weights) for k in range(len(scenes) + 1)]
    for i, sc in enumerate(scenes):
        stage("tts", scene=i + 1, progress=edges[i], span=[edges[i], edges[i + 1]], unit=0, units=0)
        voice_m, segs = None, []
        if sc["text"].strip():
            wav, segs = synth(sc["text"], 120, sc.get("voice"))
            check()
            voice_m = analyze(wav, f"🎙 {sc['title'] or f'Scene {i + 1}'}")
            if spec.get("tts_meta") is not False:
                voice_m["tts"] = {**(spec.get("tts_meta") or {}), "text": sc["text"], "max_chars": 120}
            media[voice_m["id"]] = voice_m
        vdur = float(voice_m["duration"]) if voice_m else 0.0
        dur = DV.snap(max(lead + vdur + gap if voice_m else silent_dur, float(spec.get("min_scene") or 0)), fps)
        start = DV.snap(t, fps)

        # visuals: the stock photo, or the title card (Ken Burns on photos, transitions between scenes)
        pics = [add_media(p, Path(p).name) for p in scene_pics[i]] or ([card] if card else [])
        n = len(pics)
        for j, m in enumerate(pics):
            a = DV.snap(start + dur * j / n, fps)
            b = DV.snap(start + dur * (j + 1) / n, fps)
            fit = "fit"
            if m.get("width") and m.get("height"):
                fit = "fit" if abs(m["width"] / m["height"] - W / H) < 0.04 else "blur"
            if m is card:
                fit = "fill"
            vc = DV.visual_clip(m, "V1", a, round(b - a, 4), W, H, fit)
            if (i > 0 or j > 0) and trans != "none":
                vc["trans"] = {"type": trans, "dur": 0.5}
            if ken and m is not card:
                z0, z1 = (1.0, 1.06) if (i + j) % 2 == 0 else (1.06, 1.0)
                vc["kf"] = {"scale": [[0, z0], [vc["dur"], z1]]}
            clips.append(vc)

        # scene title on the card (always on screen) — the editor can restyle/move it
        if sc["title"]:
            on_card = bool(pics) and pics[0] is card
            ty = H * 0.42 if on_card else lay["title_y"]
            clips.append(DV.text_clip(
                "T2", start, min(dur, float(spec.get("title_secs") or dur)), sc["title"], W / 2, ty,
                font=font, size=round(lay["title_size"] * (1 if on_card else 0.7)),
                shadow=True, box=not on_card, boxColor="#000000", boxOpacity=0.5, boxPad=18,
                fadeIn=0.4, fadeOut=0.3,
                color="#1a1a1a" if on_card and spec.get("theme") == "light" else "#ffffff"))

        # voice + animated captions (linked to the voice clip: regenerating the voice replaces its captions)
        if voice_m:
            vclip = DV.audio_clip(voice_m, "A1", DV.snap(start + lead, fps), round(vdur, 4))
            clips.append(vclip)
            if spec.get("captions", True):
                cap_y = cap.get("y", lay["cap_y"])
                clip_props = {k: v for k, v in cap.items() if k not in ("y", "_slide")}
                for sg in segs:
                    for piece in DV.split_caption_units(sg["text"], float(sg["start"]), float(sg["end"]),
                                                       int(lay["cap_chars"])):
                        cs = DV.snap(start + lead + float(piece["start"]), fps)
                        cd = max(0.4, round(float(piece["end"]) - float(piece["start"]), 4))
                        c = DV.text_clip("T1", cs, cd, piece["text"], W / 2, cap_y,
                                         **{k: (dict(v) if isinstance(v, dict) else v)
                                            for k, v in clip_props.items()})
                        c["voice"] = vclip["id"]
                        if cap.get("_slide"):
                            c["kf"] = {"y": [[0, cap_y + lay["cap_size"]], [0.2, cap_y]]}
                            c["kfEase"] = True
                            c["fadeIn"] = 0.2
                        clips.append(c)
        t = start + dur
        job["progress"] = edges[i + 1]
    job.pop("span", None)
    job["video_dur"] = round(t, 2)

    # background music, looped under the whole video (the editor's mixer ducks it under the voice)
    if bgm_path is not None:
        stage("music", progress=p1)
        m = analyze(bgm_path, f"🎵 {bgm_path.name}")
        media[m["id"]] = m
        md = float(m.get("duration") or 0)
        if md > 1:
            pos, vol = 0.0, float(spec.get("bgm_volume", 0.35))
            while pos < t - 0.05:
                d = round(min(md, t - pos), 4)
                clips.append(DV.audio_clip(m, "A2", DV.snap(pos, fps), d, vol))
                pos += d
            music = [c for c in clips if c["track"] == "A2"]
            if music:
                music[0]["fadeIn"] = min(1.5, music[0]["dur"] / 2)

    project["clips"] = clips
    return project