"""Thumbnail frames: pick the best still pictures of a video for a YouTube / TikTok thumbnail.

A good thumbnail frame is sharp, well lit and colourful, and if there is a person, shows a clear,
front-facing face (both eyes and the nose found by ViTPose), big enough to read on a phone.
The face box is returned so the title can be placed beside the face, not over it.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import numpy as np

SAMPLE_W = 480


def _frame(src: Path, t: float, w: int, h: int) -> np.ndarray | None:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", str(src), "-frames:v", "1",
                          "-vf", f"scale={w}:{h}", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], capture_output=True).stdout
    if len(raw) < w * h * 3:
        return None
    return np.frombuffer(raw[: w * h * 3], np.uint8).reshape(h, w, 3)


def _sharpness(gray: np.ndarray) -> float:
    lap = (-4 * gray[1:-1, 1:-1] + gray[:-2, 1:-1] + gray[2:, 1:-1] + gray[1:-1, :-2] + gray[1:-1, 2:])
    return float(np.log1p(lap.var()))


def _colorfulness(img: np.ndarray) -> float:
    r, g, b = (img[..., k].astype(np.float32) for k in range(3))
    rg, yb = np.abs(r - g), np.abs(0.5 * (r + g) - b)
    return float(np.hypot(rg.std(), yb.std()) + 0.3 * np.hypot(rg.mean(), yb.mean()))


def _faces(frames: list[np.ndarray], w: int, h: int) -> list[dict[str, Any] | None]:
    """Best face per frame: {box, size, frontal} (fractions of the picture) or None."""
    import torch
    import reframe as RF
    proc, model, dev, person = RF._detector()
    pp, pm = RF._pose()
    out: list[dict[str, Any] | None] = []
    for i in range(0, len(frames), 16):
        batch = frames[i:i + 16]
        inp = proc(images=batch, return_tensors="pt").to(dev)
        with torch.no_grad():
            det = model(**inp)
        res = proc.post_process_object_detection(det, threshold=0.5, target_sizes=[(h, w)] * len(batch))
        boxes = []
        for r in res:
            bb = [b for s, l, b in zip(r["scores"].tolist(), r["labels"].tolist(), r["boxes"].tolist()) if l == person]
            bb.sort(key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), reverse=True)
            boxes.append(bb[:3])
        idx = [k for k, b in enumerate(boxes) if b]
        best: list[dict[str, Any] | None] = [None] * len(batch)
        if idx:
            xywh = [[[b[0], b[1], b[2] - b[0], b[3] - b[1]] for b in boxes[k]] for k in idx]
            pin = pp([batch[k] for k in idx], boxes=xywh, return_tensors="pt").to(dev)
            with torch.no_grad():
                po = pm(**pin)
            for k, people in zip(idx, pp.post_process_pose_estimation(po, boxes=xywh)):
                for kp in people:
                    pts = kp["keypoints"][:5].cpu().numpy()
                    sc = kp["scores"][:5].cpu().numpy()
                    good = sc > 0.4
                    if good.sum() < 2:
                        continue
                    # face box from the keypoints (nose, eyes, ears), grown to cover the whole head
                    fx0, fy0 = pts[good].min(0)
                    fx1, fy1 = pts[good].max(0)
                    span = max(fx1 - fx0, (fy1 - fy0) * 1.4, 8.0)
                    cx, cy = (fx0 + fx1) / 2, (fy0 + fy1) / 2
                    box = [max(0, cx - span), max(0, cy - span * 1.3), min(w, cx + span), min(h, cy + span * 1.2)]
                    size = (box[3] - box[1]) / h
                    frontal = bool(sc[0] > 0.5 and sc[1] > 0.5 and sc[2] > 0.5)
                    f = {"box": [round(float(box[0] / w), 4), round(float(box[1] / h), 4), round(float(box[2] / w), 4),
                                 round(float(box[3] / h), 4)], "size": round(float(size), 3),
                         "frontal": frontal}
                    cur = best[k]
                    if cur is None or (frontal, size) > (cur["frontal"], cur["size"]):
                        best[k] = f
        out.extend(best)
    return out


def _z(a: np.ndarray) -> np.ndarray:
    return (a - a.mean()) / (a.std() + 1e-6)


def candidates(sources: list[dict[str, Any]], n_sample: int = 48, keep: int = 8,
               job: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """sources: [{src: Path, t0, t1, media, width, height}] -> best frames [{media, t, score, face, why}]."""
    total = sum(max(0.0, s["t1"] - s["t0"]) for s in sources) or 1.0
    picks: list[tuple[dict[str, Any], float]] = []
    for s in sources:
        d = max(0.0, s["t1"] - s["t0"])
        k = max(1, round(n_sample * d / total))
        for i in range(k):  # skip the very first/last moments (fades, titles)
            picks.append((s, s["t0"] + d * (0.04 + 0.92 * (i + 0.5) / k)))
    frames, meta = [], []
    for j, (s, t) in enumerate(picks):
        if job is not None:
            if job.get("cancel"):
                raise RuntimeError("cancelled")
            job.update(stage="frames", progress=0.6 * j / max(1, len(picks)))
        w = SAMPLE_W
        h = max(2, int(round(s["height"] * w / max(1, s["width"]) / 2)) * 2)
        f = _frame(s["src"], t, w, h)
        if f is not None and (not frames or f.shape == frames[0].shape):
            frames.append(f)
            meta.append((s, t))
    if not frames:
        return []
    h, w = frames[0].shape[:2]
    if job is not None:
        job.update(stage="faces", progress=0.65)
    faces = _faces(frames, w, h)
    gray = [f.mean(2).astype(np.float32) for f in frames]
    sharp = np.array([_sharpness(g) for g in gray])
    color = np.array([_colorfulness(f) for f in frames])
    contrast = np.array([g.std() for g in gray])
    bright = np.array([g.mean() for g in gray])
    has_face = any(fc for fc in faces)
    score = 1.2 * _z(sharp) + 0.5 * _z(color) + 0.4 * _z(contrast)
    score -= np.clip((60 - bright) / 30, 0, 2) + np.clip((bright - 205) / 25, 0, 2)  # too dark / washed out
    whys = []
    for i, fc in enumerate(faces):
        why = []
        if fc:
            score[i] += (1.6 if fc["frontal"] else 0.5) + 3.0 * min(fc["size"], 0.45)
            why.append("មុខច្បាស់" if fc["frontal"] else "មានមនុស្ស")
        elif has_face:
            score[i] -= 0.8
        if sharp[i] >= np.percentile(sharp, 70):
            why.append("ច្បាស់")
        if color[i] >= np.percentile(color, 70):
            why.append("ពណ៌ស្រស់")
        whys.append(why)
    # best first, spread over the video, and not two near-identical pictures
    order = np.argsort(-score)
    gap = total / (keep * 2.5)
    chosen: list[int] = []
    for i in order:
        s, t = meta[i]
        if any(meta[j][0] is s and abs(meta[j][1] - t) < gap for j in chosen):
            continue
        small = frames[i][::8, ::8].astype(np.float32)
        if any(np.abs(small - frames[j][::8, ::8].astype(np.float32)).mean() < 12 for j in chosen):
            continue
        chosen.append(int(i))
        if len(chosen) >= keep:
            break
    return [{"media": meta[i][0]["media"], "t": round(meta[i][1], 3), "score": round(float(score[i]), 2),
             "face": faces[i], "why": whys[i]} for i in chosen]


def save_frame(src: Path, t: float, dst: Path, max_w: int = 1920) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, t):.3f}", "-i", str(src), "-frames:v", "1",
                    "-vf", f"scale='min({max_w},iw)':-2", "-q:v", "2", str(dst)], check=True)
