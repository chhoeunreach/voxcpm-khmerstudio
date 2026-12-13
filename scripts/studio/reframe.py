"""Auto Reframe: keep the people in frame when a video changes shape (16:9 -> 9:16 / 1:1 / 4:5, or back).

1. people are found on ~5 frames per second (RT-DETR object detector, COCO "person"),
2. scene cuts are found by FFmpeg (the virtual camera jumps at a cut, it never pans across one),
3. in every shot the main subject is chosen (largest person; people standing together are framed as a group;
   the camera prefers to stay on whom it already shows),
4. the path is smoothed like a camera operator would: still when the subject hardly moves, a slow pan otherwise,
5. the result is a short list of keyframes (time, centre x, centre y as fractions of the source picture).
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

import numpy as np

DET_MODEL = "PekingU/rtdetr_r50vd"
POSE_MODEL = "usyd-community/vitpose-base-simple"  # nose/eyes/ears -> where the face really is
_det: dict[str, Any] = {}
SAMPLE_W = 512  # analysis width (detector input is 640 anyway)


def _detector():
    if "m" not in _det:
        import torch
        from transformers import AutoImageProcessor, AutoModelForObjectDetection
        dev = "cuda" if torch.cuda.is_available() else "cpu"
        _det["p"] = AutoImageProcessor.from_pretrained(DET_MODEL)
        _det["m"] = AutoModelForObjectDetection.from_pretrained(DET_MODEL).to(dev).eval()
        _det["dev"] = dev
        _det["person"] = next(i for i, n in _det["m"].config.id2label.items() if n == "person")
    return _det["p"], _det["m"], _det["dev"], _det["person"]


def _pose():
    if "pm" not in _det:
        from transformers import AutoProcessor, VitPoseForPoseEstimation
        _det["pp"] = AutoProcessor.from_pretrained(POSE_MODEL)
        _det["pm"] = VitPoseForPoseEstimation.from_pretrained(POSE_MODEL).to(_det["dev"]).eval()
    return _det["pp"], _det["pm"]


def _add_heads(frames: list[np.ndarray], boxes: list[list[list[float]]], w: int, h: int) -> None:
    """Append the head point (hx, hy) to every person box: mean of the confident face keypoints."""
    import torch
    idx = [i for i, b in enumerate(boxes) if b]
    for b in boxes:
        for x in b:  # fallback: top-centre of the box
            x += [(x[0] + x[2]) / 2, x[1] + 0.12 * (x[3] - x[1])]
    if not idx:
        return
    pp, pm = _pose()
    xywh = [[[x[0] * w, x[1] * h, (x[2] - x[0]) * w, (x[3] - x[1]) * h] for x in boxes[i][:6]] for i in idx]
    inp = pp([frames[i] for i in idx], boxes=xywh, return_tensors="pt").to(_det["dev"])
    with torch.no_grad():
        out = pm(**inp)
    res = pp.post_process_pose_estimation(out, boxes=xywh)
    for i, people in zip(idx, res):
        for x, kp in zip(boxes[i], people):
            pts = kp["keypoints"][:5].cpu().numpy()
            sc = kp["scores"][:5].cpu().numpy()
            good = sc > 0.35
            if good.sum() >= 2:
                x[5], x[6] = float(pts[good, 0].mean() / w), float(pts[good, 1].mean() / h)


def scene_cuts(src: Path, t0: float, t1: float, threshold: float = 0.32) -> list[float]:
    """Times (source seconds) where the picture changes shot."""
    out = subprocess.run(
        ["ffmpeg", "-hide_banner", "-ss", f"{t0:.3f}", "-t", f"{max(0.1, t1 - t0):.3f}", "-i", str(src), "-an",
         "-vf", f"scale=256:-2,select='gt(scene,{threshold})',showinfo", "-f", "null", "-"],
        capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    cuts = [t0 + float(m) for m in re.findall(r"pts_time:([\d.]+)", out)]
    merged: list[float] = []
    for c in cuts:  # flashes / fast cutting: keep shots of at least 0.5 s
        if not merged or c - merged[-1] >= 0.5:
            merged.append(round(c, 3))
    return merged


def detect_people(src: Path, t0: float, t1: float, sw: int, sh: int, fps: float = 5.0, image: bool = False,
                  job: dict[str, Any] | None = None, progress: tuple[float, float] = (0.0, 1.0)
                  ) -> tuple[list[float], list[list[list[float]]]]:
    """-> (frame times, per frame [[x0, y0, x1, y1, score], ...] as fractions of the picture)."""
    import torch
    proc, model, dev, person = _detector()
    w = SAMPLE_W
    h = max(2, int(round(sh * w / max(1, sw) / 2)) * 2)
    cmd = ["ffmpeg", "-v", "error"]
    if image:
        cmd += ["-i", str(src), "-frames:v", "1"]
    else:
        cmd += ["-ss", f"{t0:.3f}", "-t", f"{max(0.1, t1 - t0):.3f}", "-i", str(src), "-an", "-vf", f"fps={fps}"]
    if image:
        cmd += ["-vf", f"scale={w}:{h}"]
    else:
        cmd[-1] += f",scale={w}:{h}"
    cmd += ["-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    n = len(raw) // (w * h * 3)
    frames = np.frombuffer(raw[: n * w * h * 3], np.uint8).reshape(n, h, w, 3)
    times = [t0 + i / fps for i in range(n)] if not image else [t0]
    dets: list[list[list[float]]] = []
    p0, p1 = progress
    for i in range(0, n, 16):
        if job is not None and job.get("cancel"):
            raise RuntimeError("cancelled")
        batch = [frames[j] for j in range(i, min(n, i + 16))]
        inp = proc(images=batch, return_tensors="pt").to(dev)
        with torch.no_grad():
            out = model(**inp)
        res = proc.post_process_object_detection(out, threshold=0.45, target_sizes=[(h, w)] * len(batch))
        for r in res:
            boxes = []
            for s, l, b in zip(r["scores"].tolist(), r["labels"].tolist(), r["boxes"].tolist()):
                if l == person:
                    x0, y0, x1, y1 = b
                    boxes.append([max(0, x0 / w), max(0, y0 / h), min(1, x1 / w), min(1, y1 / h), round(s, 3)])
            boxes.sort(key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), reverse=True)
            dets.append(boxes[:8])
        _add_heads(batch, dets[-len(batch):], w, h)
        if job is not None:
            job["progress"] = p0 + (p1 - p0) * min(1.0, (i + 16) / max(1, n))
    return times, dets


def _focus(boxes: list[list[float]], prev: tuple[float, float] | None, vw: float, vh: float
           ) -> tuple[float, float] | None:
    """Where the camera should look in one frame: the main person (and whoever fits next to them)."""
    if not boxes:
        return None
    area = lambda b: (b[2] - b[0]) * (b[3] - b[1])
    big = max(area(b) for b in boxes)
    cand = [b for b in boxes if area(b) >= max(0.25 * big, 0.004)]

    def score(b: list[float]) -> float:
        s = area(b) * (0.6 + b[4])
        if prev is not None and abs(b[5] - prev[0]) < vw / 2:
            s *= 1.6  # stay with the person already in shot: no ping-pong between two similar people
        return s

    cand.sort(key=score, reverse=True)
    group = [cand[0]]
    for b in cand[1:]:  # frame people together while all their faces fit in the new picture
        hx = [g[5] for g in group + [b]]
        if max(hx) - min(hx) <= vw * 0.6:
            group.append(b)
    hx = [g[5] for g in group]
    return (min(hx) + max(hx)) / 2, float(np.mean([g[6] for g in group]))


def _gauss(x: np.ndarray, sigma: float) -> np.ndarray:
    if sigma <= 0 or len(x) < 3:
        return x
    r = int(3 * sigma) + 1
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    pad = np.pad(x, r, mode="edge")
    return np.convolve(pad, k, mode="valid")


def _rdp(pts: list[tuple[float, float, float]], eps: float) -> list[tuple[float, float, float]]:
    """Ramer-Douglas-Peucker on (t, x, y): few keyframes, same motion."""
    if len(pts) < 3:
        return pts
    t0, x0, y0 = pts[0]
    t1, x1, y1 = pts[-1]
    best, idx = 0.0, 0
    for i in range(1, len(pts) - 1):
        t, x, y = pts[i]
        q = (t - t0) / (t1 - t0) if t1 > t0 else 0
        d = max(abs(x - (x0 + (x1 - x0) * q)), abs(y - (y0 + (y1 - y0) * q)))
        if d > best:
            best, idx = d, i
    if best <= eps:
        return [pts[0], pts[-1]]
    return _rdp(pts[: idx + 1], eps)[:-1] + _rdp(pts[idx:], eps)


def _hold_and_pan(ts: list[float], fx: np.ndarray, fy: np.ndarray, vw: float, vh: float, fps: float,
                  dead: float = 0.22, react: float = 1.0, pan: float = 0.6) -> list[tuple[float, float, float]]:
    """Camera-operator style: a still camera; when the subject stays off-centre for `react` s, one smooth pan."""
    n = len(ts)
    first = max(1, min(n, int(fps)))
    px, py = float(np.median(fx[:first])), float(np.median(fy[:first]))
    pts = [(ts[0], px, py)]
    off = lambda i: max(abs(fx[i] - px) / max(vw, 1e-3), abs(fy[i] - py) / max(vh, 1e-3)) > dead
    i, need = 0, max(1, int(react * fps))
    while i < n:
        if not off(i):
            i += 1
            continue
        j = i
        while j < n and off(j):
            j += 1
        if j - i >= need or j == n and j - i >= max(1, need // 2):
            nx, ny = float(np.median(fx[i:min(j, i + need)])), float(np.median(fy[i:min(j, i + need)]))
            t0 = max(pts[-1][0], ts[i] - 0.2)
            if t0 > pts[-1][0]:
                pts.append((t0, px, py))
            pts.append((min(t0 + pan, ts[-1]) if t0 + pan <= ts[-1] else t0 + 1e-3, nx, ny))
            px, py = nx, ny
        i = j
    if pts[-1][0] < ts[-1]:
        pts.append((ts[-1], px, py))
    return pts


def plan(times: list[float], dets: list[list[list[float]]], cuts: list[float], vw: float, vh: float,
         mode: str = "smooth", t_end: float | None = None) -> dict[str, Any]:
    """Camera path. vw/vh = visible part of the source in the new shape (fractions; 1 = whole axis)."""
    if not times:
        return {"keys": [[0.0, 0.5, 0.5]], "people": 0.0}
    fps = 1 / (times[1] - times[0]) if len(times) > 1 else 5.0
    t_end = t_end if t_end is not None else times[-1] + 1 / fps
    bounds = [times[0]] + [c for c in cuts if times[0] < c < t_end] + [t_end + 1e-6]
    lo_x, hi_x = (vw / 2, 1 - vw / 2) if vw < 1 else (0.5, 0.5)
    lo_y, hi_y = (vh / 2, 1 - vh / 2) if vh < 1 else (0.5, 0.5)
    keys: list[tuple[float, float, float]] = []
    seen = 0
    for a, b in zip(bounds, bounds[1:]):
        idx = [i for i, t in enumerate(times) if a <= t < b]
        if not idx:
            continue
        prev = None
        fx, fy = np.full(len(idx), np.nan), np.full(len(idx), np.nan)
        for k, i in enumerate(idx):
            f = _focus(dets[i], prev, vw, vh)
            if f:
                prev = f
                fx[k], fy[k] = f
        ok = ~np.isnan(fx)
        seen += int(ok.sum())
        if not ok.any():  # nobody in this shot: keep the centre
            fx[:], fy[:] = 0.5, 0.45
        else:
            xs = np.arange(len(idx))
            fx = np.interp(xs, xs[ok], fx[ok])
            fy = np.interp(xs, xs[ok], fy[ok])
        # faces sit on the upper third line when the picture is cut vertically
        fy = fy + vh * 0.17
        fx, fy = np.clip(fx, lo_x, hi_x), np.clip(fy, lo_y, hi_y)
        ts = [times[i] for i in idx]
        if mode == "follow":  # keep the subject centred all the time (sport, walking)
            fx, fy = _gauss(fx, 0.4 * fps), _gauss(fy, 0.4 * fps)
            pts = _rdp([(t, float(x), float(y)) for t, x, y in zip(ts, fx, fy)], 0.012)
        else:
            pts = _hold_and_pan(ts, fx, fy, vw, vh, fps)
        if keys:  # a cut: hold the last framing until the cut, then jump
            keys.append((a - 0.001, keys[-1][1], keys[-1][2]))
            pts[0] = (a, pts[0][1], pts[0][2])
        keys += pts
    return {"keys": [[round(t, 3), round(x, 4), round(y, 4)] for t, x, y in keys],
            "people": round(seen / max(1, len(times)), 2), "cuts": [c for c in cuts if times[0] < c < t_end]}
