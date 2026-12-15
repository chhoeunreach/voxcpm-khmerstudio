"""Tutorial look for a recorded step: zoom to the target, a red box round it and a mouse pointer that travels to it and clicks.

Everything is made of ordinary clips with keyframes (V1 picture, V2 box, V3 pointer), so it can be changed in the timeline.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageDraw

MAX_ZOOM = 1.8
RED = (255, 59, 48, 255)


def view(rect: list[float], W: int, H: int) -> tuple[float, float, float]:
    """(scale, x, y) of the picture so that the rectangle is large and near the middle, never showing the picture's edge."""
    x, y, w, h = rect
    s = max(1.0, min(MAX_ZOOM, 0.42 / max(w, 0.01), 0.42 / max(h, 0.01)))
    room_x, room_y = (s - 1) * W / 2, (s - 1) * H / 2
    px = W / 2 - s * (x + w / 2 - 0.5) * W
    # a little above the middle: the captions are at the bottom
    py = H * 0.45 - s * (y + h / 2 - 0.5) * H
    return s, min(max(px, W / 2 - room_x), W / 2 + room_x), min(max(py, H / 2 - room_y), H / 2 + room_y)


def place(point: tuple[float, float], v: tuple[float, float, float], W: int, H: int) -> tuple[float, float]:
    """Where a point of the picture (fractions) is on the screen in that view."""
    s, x, y = v
    return x + s * (point[0] - 0.5) * W, y + s * (point[1] - 0.5) * H


def box_picture(path: Path, w: int, h: int, line: int) -> Path:
    im = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((line, line, w * 2 - line - 1, h * 2 - line - 1), radius=line * 3,
                                         outline=RED, width=line * 2)
    im.resize((w, h), Image.LANCZOS).save(path)
    return path


def pointer_picture(path: Path, size: int) -> Path:
    """A mouse arrow whose tip is exactly in the middle of the picture: the clip's x, y are then the tip."""
    k, c = size / 24, size * 2  # drawn at twice the size
    shape = [(0, 0), (0, 17), (4, 13.2), (6.6, 19.2), (9.4, 18), (6.8, 12.2), (12.2, 12.2)]
    pts = [(c + x * k * 2, c + y * k * 2) for x, y in shape]
    im = Image.new("RGBA", (c * 2, c * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.line([*pts, pts[0], pts[1]], fill=(0, 0, 0, 255), width=max(4, round(k * 3.4)), joint="curve")
    d.polygon(pts, fill=(255, 255, 255, 255))
    im.resize((size * 2, size * 2), Image.LANCZOS).save(path)
    return path


def add(clips: list[dict[str, Any]], focus: dict[Any, dict[str, Any]], W: int, H: int, *, work: Path,
        add_media: Callable[[Path, str], dict[str, Any]], visual_clip: Callable[..., dict[str, Any]]) -> None:
    """focus = {scene number: {"rect": [x, y, w, h], "click": bool}}; the V1 clips are one picture per scene, in order."""
    pictures = [c for c in clips if c["track"] == "V1"]
    size = round(min(W, H) * 0.05)
    arrow = None
    tip = (0.5, 0.6)  # where the pointer rests, in fractions of the picture
    for i, pic in enumerate(pictures):
        f = focus.get(i) or focus.get(str(i))
        dur = float(pic["dur"])
        if not f or dur < 2:
            continue
        x, y, w, h = rect = [float(v) for v in f["rect"]]
        v1 = view(rect, W, H)
        v0 = (1.0, W / 2, H / 2)
        if v1[0] < 1.02:
            v1 = v0
        a, b = 0.5, min(1.5, dur * 0.5)  # the zoom
        pic.update(scale=1, x=W / 2, y=H / 2, kfEase=True)
        pic["kf"] = {} if v1 == v0 else {
            "scale": [[a, v0[0]], [b, v1[0]]], "x": [[a, v0[1]], [b, v1[1]]], "y": [[a, v0[2]], [b, v1[2]]]}

        def put(media: dict[str, Any], track: str, at: float, px_w: int, px_h: int, name: str) -> dict[str, Any]:
            c = visual_clip(media, track, round(pic["start"] + at, 4), round(dur - at, 4), W, H, "fit")
            c["name"] = name
            c["base"] = 1 / min(W / px_w, H / px_h)  # "fit" fills the frame: this scale shows the picture at its own size
            c["kfEase"] = True
            c["fadeIn"] = c["fadeOut"] = 0.2
            return c

        # red box: shown when the zoom has ended, so it never has to move with the picture
        line = max(4, round(min(W, H) / 160))
        (x0, y0), (x1, y1) = place((x, y), v1, W, H), place((x + w, y + h), v1, W, H)
        x0, y0, x1, y1 = max(x0 - line * 3, 0), max(y0 - line * 3, 0), min(x1 + line * 3, W), min(y1 + line * 3, H)
        bw, bh = max(16, round(x1 - x0)), max(16, round(y1 - y0))
        box = put(add_media(box_picture(work / f"box_{bw}x{bh}.png", bw, bh, line), "🟥 Box"), "V2",
                  round(b, 4) if pic["kf"] else 0.4, bw, bh, "Box")
        box.update(x=(x0 + x1) / 2, y=(y0 + y1) / 2, scale=box.pop("base"))
        clips.append(box)

        # pointer: from where it was to the target, then a click
        if arrow is None:
            arrow = add_media(pointer_picture(work / f"pointer_{size}.png", size), "🖱 Pointer")
        target = (x + w * (0.5 if w < 0.25 else 0.2), y + h * 0.6)
        end = min(dur - 0.6, max(b + 0.5, dur * 0.55))
        hand = put(arrow, "V3", 0.2, size * 2, size * 2, "Pointer")
        k = hand.pop("base")
        t0, t1 = round(a - 0.2, 4), round(end - 0.2, 4)
        s0, s1 = place(tip, v0, W, H), place(target, v1, W, H)
        hand.update(x=s1[0], y=s1[1], scale=k)
        hand["kf"] = {"x": [[t0, s0[0]], [t1, s1[0]]], "y": [[t0, s0[1]], [t1, s1[1]]]}
        if f.get("click"):
            hand["kf"]["scale"] = [[t1, k], [round(t1 + 0.12, 4), k * 0.72], [round(t1 + 0.3, 4), k]]
        clips.append(hand)
        tip = target

        # captions and title must not cover the target
        top = place((x, y), v1, W, H)[1]
        bottom = place((x, y + h), v1, W, H)[1]
        for c in clips:
            if c["type"] != "text" or not pic["start"] - 0.01 <= c["start"] < pic["start"] + dur - 0.01:
                continue
            if c["track"] == "T1" and bottom > c["y"] - H * 0.06 and top > H - bottom:
                shift = H * 0.12 - c["y"]
                c["y"] += shift
                for key in (c.get("kf") or {}).get("y") or []:
                    key[1] += shift
        if top < H * 0.22 or bottom > H * 0.72:  # the heading box would hide it, or meet the moved captions
            clips[:] = [c for c in clips if not (c["track"] == "T2" and abs(c["start"] - pic["start"]) < 0.01)]
