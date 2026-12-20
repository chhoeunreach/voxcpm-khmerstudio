"""Timeline -> FFmpeg renderer for Khmer Video Studio.

The project JSON describes a multi-track timeline (video / audio / text tracks).
This module turns it into one FFmpeg command (filter_complex in a script file)
plus an ASS subtitle file for every text clip. Keyframes (x, y, scale, rot,
opacity) become piecewise FFmpeg expressions / segmented ASS lines. Timing and transform maths here
must stay in step with `clipState()` in static/app.js (the live preview).
"""

from __future__ import annotations

import copy
import math
import re
import subprocess
from pathlib import Path
from typing import Any

SEPIA = ((0.393, 0.769, 0.189), (0.349, 0.686, 0.168), (0.272, 0.534, 0.131))
SLIDES = {"slideleft", "slideright", "slideup", "slidedown"}
OVERLAP_TRANS = {"dissolve", "zoom"} | SLIDES
ZOOM_TRANS = 0.3


# ------------------------------------------------------------------ helpers
def fnum(v: float) -> str:
    """Compact float formatting for filter strings."""
    s = f"{float(v):.4f}".rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def even(v: float) -> int:
    return max(2, int(round(v / 2.0)) * 2)


def escape_filter_path(path: Path) -> str:
    return str(path.resolve()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def ease_expr(q: str) -> str:
    return f"({q})*({q})*(3-2*({q}))"


def track_map(project: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {t["id"]: t for t in project.get("tracks", [])}


def clip_enabled(clip: dict[str, Any]) -> bool:
    return clip.get("enabled", True) and float(clip.get("dur", 0)) > 0


def timeline_duration(project: dict[str, Any]) -> float:
    end = 0.0
    for c in project.get("clips", []):
        if clip_enabled(c):
            end = max(end, float(c["start"]) + float(c["dur"]))
    return max(end, 0.1)


def slice_project(project: dict[str, Any], a: float, b: float) -> dict[str, Any]:
    """Deep copy of `project` containing only timeline range [a, b), shifted so `a` becomes 0.

    Clips are cut at the range edges (source `in` and keyframes move with a head cut) and
    markers outside the range are dropped. The input project is never mutated.
    """
    a, b = float(a), float(b)
    out = copy.deepcopy(project)
    clips: list[dict[str, Any]] = []
    for c in out.get("clips", []):
        start, dur = float(c["start"]), float(c["dur"])
        if dur <= 0 or start >= b or start + dur <= a:
            continue
        d = a - start
        if d > 0:
            c["start"] = 0.0
            c["dur"] = dur - d
            if "in" in c:
                c["in"] = float(c.get("in", 0) or 0) + d * float(c.get("speed", 1) or 1)
            kf = c.get("kf")
            if kf:
                for k in kf:
                    kf[k] = [[float(t) - d, v] for t, v in kf[k]]
            if c.get("capAnim", "none") != "none":
                # keep word timing anchored to the original caption
                c["capLen"] = float(c.get("capLen") or dur)
                c["capT0"] = float(c.get("capT0", 0) or 0) - d
            c["fadeIn"] = 0
            c["trans"] = {"type": "none", "dur": 0.5}
        else:
            c["start"] = start - a
        if float(c["start"]) + float(c["dur"]) > b - a:
            c["dur"] = b - a - float(c["start"])
            c["fadeOut"] = 0
        clips.append(c)
    out["clips"] = clips
    if "markers" in out:
        markers = []
        for mk in out.get("markers") or []:
            t = float(mk.get("t", 0) or 0)
            if a <= t < b:
                mk["t"] = t - a
                markers.append(mk)
        out["markers"] = markers
    return out


def transition_info(project: dict[str, Any]) -> tuple[dict[str, float], dict[str, float]]:
    """Return (tail extension per clip id, extra fade-out per clip id) caused by transitions.

    An overlap transition (dissolve/slide/zoom) on clip B keeps the previous clip A on the
    same track running for `d` more seconds underneath B. A 'dip' transition fades A out.
    """
    fps = float(project.get("fps", 30))
    ext: dict[str, float] = {}
    dip: dict[str, float] = {}
    by_track: dict[str, list[dict[str, Any]]] = {}
    for c in project.get("clips", []):
        if clip_enabled(c):
            by_track.setdefault(c["track"], []).append(c)
    for clips in by_track.values():
        clips.sort(key=lambda c: c["start"])
        for prev, cur in zip(clips, clips[1:]):
            tr = cur.get("trans") or {}
            ttype, d = tr.get("type", "none"), float(tr.get("dur", 0) or 0)
            if ttype == "none" or d <= 0:
                continue
            if abs(prev["start"] + prev["dur"] - cur["start"]) > 1.5 / fps:
                continue
            if ttype in OVERLAP_TRANS:
                ext[prev["id"]] = max(ext.get(prev["id"], 0.0), min(d, cur["dur"]))
            elif ttype == "dip":
                dip[prev["id"]] = max(dip.get(prev["id"], 0.0), min(d, prev["dur"]))
    return ext, dip


def atempo_chain(speed: float) -> list[str]:
    parts = []
    s = speed
    while s > 2.0:
        parts.append("atempo=2.0")
        s /= 2.0
    while s < 0.5:
        parts.append("atempo=0.5")
        s /= 0.5
    if abs(s - 1.0) > 1e-3:
        parts.append(f"atempo={fnum(s)}")
    return parts


def has_encoder(name: str) -> bool:
    try:
        out = subprocess.run(
            ["ffmpeg", "-hide_banner", "-v", "error", "-f", "lavfi", "-i",
             "color=black:s=256x256:d=0.1", "-c:v", name, "-f", "null", "-"],
            capture_output=True, timeout=30,
        )
        return out.returncode == 0
    except Exception:
        return False


# ------------------------------------------------------------------ keyframes
KF_PROPS = ("x", "y", "scale", "rot", "opacity")


def prop_default(c: dict[str, Any], k: str, W: int, H: int) -> float:
    if c.get(k) is not None:
        return float(c[k])
    return {"x": W / 2, "y": H / 2, "scale": 1.0, "rot": 0.0, "opacity": 1.0}[k]


def get_keys(c: dict[str, Any], k: str, W: int, H: int) -> list[tuple[float, float]] | None:
    """Keyframes [(local_time, value)] for a property, or None when not animated.

    Older projects stored a start->end 'anim' block; it is read as two keyframes.
    """
    kf = (c.get("kf") or {}).get(k)
    if kf:
        return sorted(((float(t), float(v)) for t, v in kf), key=lambda x: x[0])
    anim = c.get("anim") or {}
    if anim.get("on") and anim.get(k) is not None:
        v0, v1 = prop_default(c, k, W, H), float(anim[k])
        if abs(v1 - v0) > 1e-9:
            return [(0.0, v0), (float(c["dur"]), v1)]
    return None


def interp(keys: list[tuple[float, float]], u: float, ease: bool) -> float:
    if u <= keys[0][0]:
        return keys[0][1]
    for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
        if u < t1:
            q = (u - t0) / (t1 - t0) if t1 > t0 else 1.0
            if ease:
                q = q * q * (3 - 2 * q)
            return v0 + (v1 - v0) * q
    return keys[-1][1]


def value_at(c: dict[str, Any], k: str, u: float, W: int, H: int) -> float:
    keys = get_keys(c, k, W, H)
    return interp(keys, u, bool(c.get("kfEase"))) if keys else prop_default(c, k, W, H)


def kf_expr(keys: list[tuple[float, float]], T: str, ease: bool, mul: float = 1.0) -> str:
    """Piecewise FFmpeg expression for keyframes over the time expression T."""
    expr = fnum(keys[-1][1] * mul)
    for (t0, v0), (t1, v1) in reversed(list(zip(keys, keys[1:]))):
        q = f"clip(({T}-{fnum(t0)})/{fnum(max(t1 - t0, 1e-6))},0,1)"
        if ease:
            q = ease_expr(q)
        expr = f"if(lt({T},{fnum(t1)}),{fnum(v0 * mul)}+({fnum((v1 - v0) * mul)})*{q},{expr})"
    if len(keys) > 1:
        expr = f"if(lt({T},{fnum(keys[0][0])}),{fnum(keys[0][1] * mul)},{expr})"
    return expr


# ------------------------------------------------------------------ ASS text
def ass_time(t: float) -> str:
    cs = max(0, int(round(t * 100)))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def ass_color(hex_color: str) -> str:
    h = (hex_color or "#ffffff").lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{b}{g}{r}&".upper()


def ass_alpha(opacity: float) -> str:
    return f"&H{255 - int(round(max(0.0, min(1.0, opacity)) * 255)):02X}&"


def ass_escape(text: str) -> str:
    return (
        text.replace("\\", "⧵").replace("{", "(").replace("}", ")")
        .replace("\r\n", "\n").replace("\n", "\\N")
    )


# ------------------------------------------------------------------ animated captions
# Khmer is written without spaces between words, so captions are animated per
# orthographic syllable (consonant + subscripts + vowels/signs). A lone consonant is
# merged into the syllable before it (usually a final consonant: ខ្មែ + រ -> ខ្មែរ).
# Mirror of captionUnits() in static/core.js - keep both in step (test_captions.py).
CAP_ANIMS = ("none", "karaoke", "highlight", "reveal", "revealhl", "pop", "pill")
CAP_POP = 1.25  # "pop": the word being read is drawn this much bigger
CAP_PILL_PAD = 0.14  # "pill": coloured box around the word being read (x font size)
_EMPH_RE = re.compile("[0-9០-៩]")
CAP_SPAN = 0.95  # words finish slightly before the caption ends
_KH_SYL = "[ក-ឳ](?:្[ក-ឳ]|[឴-៑៓៝\u200C\u200D])*"
_TOKEN_RE = re.compile(f"({_KH_SYL})|([\\s\u200B]+)|((?:[^\\s\u200Bក-៿]|[០-៹])+)|(.)", re.S)
_PUNCT_RE = re.compile("^[.,!?;:)\\]}»\"'’”%…\\-–—។-ៜ]+$")
_LONE_RE = re.compile("^[ក-អ]$")
# consonant carrying only a final-type sign (e.g. ស់): closes a syllable started by a lone consonant
_FINAL_RE = re.compile("^[ក-អ][់-៏]+$")


def caption_units(text: str) -> list[dict[str, Any]]:
    """Split caption text into animation units: [{line, text, w}] (w = timing weight)."""
    units: list[dict[str, Any]] = []
    for li, line in enumerate(str(text or "").split("\n")):
        # token kinds: k = Khmer syllable, s = space, w = other word, x = stray char
        toks = [(m.group(0), "k" if m.group(1) is not None else "s" if m.group(2) is not None
                 else "w" if m.group(3) is not None else "x") for m in _TOKEN_RE.finditer(line)]
        cur: list[dict[str, Any]] = []
        lead = ""
        prev = ("", "s")
        for i, (tok, kind) in enumerate(toks):
            if kind == "s":  # whitespace / zero-width space: trails the previous unit
                if cur:
                    cur[-1]["text"] += tok
                else:
                    lead += tok
                prev = (tok, kind)
                continue
            after_khmer = prev[1] == "k"
            nxt = toks[i + 1] if i + 1 < len(toks) else ("", "s")
            lone = kind == "k" and _LONE_RE.match(tok) is not None
            attach = bool(cur) and (
                _PUNCT_RE.match(tok) is not None
                or kind == "x"
                # lone consonant = final of the previous syllable (ខ្មែ+រ) unless it starts អ+ស់
                or (lone and after_khmer and not (nxt[1] == "k" and _FINAL_RE.match(nxt[0])))
                or (kind == "k" and after_khmer and _FINAL_RE.match(tok) is not None)
            )
            if attach:
                cur[-1]["text"] += tok
            else:
                cur.append({"line": li, "text": lead + tok})
                lead = ""
            prev = (tok, kind)
        if lead and cur:
            cur[-1]["text"] += lead
        for u in cur:
            u["w"] = max(1, len(re.sub("[\\s\u200B]", "", u["text"])))
        units.extend(cur)
    return units


def caption_times(c: dict[str, Any], units: list[dict[str, Any]]) -> list[float]:
    """Local start time of every unit (spread over the caption by weight)."""
    total = sum(u["w"] for u in units) or 1
    span = float(c.get("capLen") or c["dur"]) * CAP_SPAN
    t0 = float(c.get("capT0", 0) or 0)
    out, acc = [], 0
    for u in units:
        out.append(t0 + span * acc / total)
        acc += u["w"]
    return out


def caption_unit_states(mode: str, times: list[float], u: float) -> list[tuple[bool, bool]]:
    """(visible, highlighted) for each unit at local time u."""
    cur = -1
    for i, t in enumerate(times):
        if t <= u + 1e-4:
            cur = i
    out = []
    for i in range(len(times)):
        spoken = i <= cur
        if mode == "karaoke":
            out.append((True, spoken))
        elif mode == "highlight":
            out.append((True, i == cur))
        elif mode == "reveal":
            out.append((spoken, False))
        elif mode in ("revealhl",):
            out.append((spoken, i == cur))
        elif mode in ("pop", "pill"):
            out.append((True, i == cur))
        else:
            out.append((True, False))
    return out


def caption_emph(c: dict[str, Any], units: list[dict[str, Any]]) -> list[bool]:
    """Units always drawn in the highlight colour: numbers (capEmph) - "2026", "១០០%", "$5"."""
    if not c.get("capEmph"):
        return [False] * len(units)
    return [_EMPH_RE.search(u["text"]) is not None for u in units]


def split_trailing_space(t: str) -> tuple[str, str]:
    core = t.rstrip(" \t\u200b")
    return core, t[len(core):]


def text_state(c: dict[str, Any], u: float, W: int, H: int, ext: float, dip_out: float) -> dict[str, float]:
    """Mirror of clipState() in static/core.js for text clips."""
    dur = float(c["dur"])
    total = dur + ext
    x, y = value_at(c, "x", u, W, H), value_at(c, "y", u, W, H)
    scale, rot = value_at(c, "scale", u, W, H), value_at(c, "rot", u, W, H)
    opacity = value_at(c, "opacity", u, W, H)
    tr = c.get("trans") or {}
    ttype, td = tr.get("type", "none"), min(float(tr.get("dur", 0) or 0), dur)
    if td <= 0:
        ttype = "none"
    fi = float(c.get("fadeIn", 0) or 0)
    if ttype in ("dissolve", "dip", "zoom"):
        fi = max(fi, td)
    fo = max(float(c.get("fadeOut", 0) or 0), dip_out)
    fade = 1.0
    if fi > 0:
        fade *= min(1.0, max(0.0, u / fi))
    if fo > 0:
        fade *= min(1.0, max(0.0, (total - u) / fo))
    if ttype in SLIDES:
        off = 1 - min(1.0, max(0.0, u / td))
        if ttype == "slideleft":
            x += W * off
        elif ttype == "slideright":
            x -= W * off
        elif ttype == "slideup":
            y += H * off
        else:
            y -= H * off
    return {"x": x, "y": y, "scale": max(0.01, scale), "rot": rot, "alpha": max(0.0, min(1.0, opacity)) * fade}


def text_breaks(c: dict[str, Any], W: int, H: int, total: float) -> list[float]:
    """Times where a text clip's motion changes slope (linear pieces in between)."""
    dur = float(c["dur"])
    pts = {0.0, total}
    keyed = False
    for k in KF_PROPS:
        keys = get_keys(c, k, W, H)
        if keys:
            keyed = True
            pts.update(t for t, _ in keys if 0 < t < total)
    tr = c.get("trans") or {}
    td = min(float(tr.get("dur", 0) or 0), dur)
    if tr.get("type", "none") != "none" and td > 0:
        pts.add(td)
    fi, fo = float(c.get("fadeIn", 0) or 0), float(c.get("fadeOut", 0) or 0)
    if fi > 0:
        pts.add(fi)
    if fo > 0:
        pts.add(total - fo)
    pts = sorted(p for p in pts if 0 <= p <= total)
    if keyed and c.get("kfEase"):
        fine = []
        for a, b in zip(pts, pts[1:]):
            fine += [a + (b - a) * i / 8 for i in range(8)]
        pts = fine + [pts[-1]]
    if c.get("capAnim", "none") in CAP_ANIMS[1:]:
        # every word change starts a new ASS line (static per-word styling inside a line)
        times = caption_times(c, caption_units(c.get("text", "")))
        pts = sorted(set(pts) | {t for t in times if 0 < t < total})
    return pts


_JOINED = re.compile("[\u0600-\u06ff\u0900-\u0dff\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u19e0-\u19ff]")


def build_ass(project: dict[str, Any], font_ratio: dict[str, float]) -> str | None:
    width, height = int(project["width"]), int(project["height"])
    tracks = project.get("tracks", [])
    text_tracks = [t for t in tracks if t["kind"] == "text" and not t.get("hidden")]
    if not text_tracks:
        return None
    ext_map, dip_map = transition_info(project)
    layer_of = {t["id"]: len(text_tracks) - i for i, t in enumerate(text_tracks)}
    lines = []
    for c in project.get("clips", []):
        if c.get("type") != "text" or not clip_enabled(c) or c["track"] not in layer_of:
            continue
        start = float(c["start"])
        ext, dip_out = ext_map.get(c["id"], 0.0), dip_map.get(c["id"], 0.0)
        total = float(c["dur"]) + ext
        font = c.get("font") or "Kantumruy Pro"
        ratio = font_ratio.get(font, 1.0)
        size = float(c.get("size", 64))
        spacing = float(c.get("letterSpacing", 0))
        box = bool(c.get("box"))
        pad = float(c.get("boxPad", 16))
        box_op = float(c.get("boxOpacity", 0.6))
        text = ass_escape(c.get("text", ""))
        # libass \fsp spaces every glyph apart, which tears Khmer (and Thai, Lao, Myanmar, Indic, Arabic)
        # clusters into dotted circles. For those scripts the spacing goes between words instead, as
        # extra plain spaces (same font, so the background box keeps one height; one text run, so it
        # stays one smooth block — a thin-space glyph from a fallback font pokes bumps into the box).
        if spacing and _JOINED.search(c.get("text", "")):
            if spacing > 0:
                extra = " " * min(6, round(3 * spacing / max(1.0, size * 0.25)))
                text = text.replace(" ", " " + extra) if extra else text
            spacing = 0.0
        style = "Box" if box else "Plain"
        cap_mode = c.get("capAnim", "none")
        if cap_mode not in CAP_ANIMS[1:]:
            cap_mode = None
        units = caption_units(c.get("text", "")) if cap_mode else []
        if not units:
            cap_mode = None
        unit_times = caption_times(c, units) if cap_mode else []
        base_col = ass_color(c.get("color", "#ffffff"))
        hl_col = ass_color(c.get("hlColor", "#ffd60a"))
        pts = text_breaks(c, width, height, total)
        for a, b in zip(pts, pts[1:]):
            if b - a < 0.005:
                continue
            sa = text_state(c, a, width, height, ext, dip_out)
            sb = text_state(c, b - 1e-4, width, height, ext, dip_out)
            tags = ["\\an5"]
            if abs(sa["x"] - sb["x"]) + abs(sa["y"] - sb["y"]) < 0.05:
                tags.append(f"\\pos({fnum(sa['x'])},{fnum(sa['y'])})")
            else:
                tags.append(f"\\move({fnum(sa['x'])},{fnum(sa['y'])},{fnum(sb['x'])},{fnum(sb['y'])})")
            tags.append(f"\\fn{font}\\fs{fnum(size * sa['scale'] * ratio)}")
            if spacing:
                tags.append(f"\\fsp{fnum(spacing * sa['scale'])}")  # ASS spacing is in pixels
            tags.append("\\b1" if c.get("bold") else "\\b0")
            tags.append(f"\\c{ass_color(c.get('color', '#ffffff'))}")

            def alpha_tags(s: dict[str, float]) -> str:
                al = s["alpha"]
                t = f"\\1a{ass_alpha(al)}"
                t += f"\\3a{ass_alpha(al * box_op)}" if box else f"\\3a{ass_alpha(al)}"
                if c.get("shadow"):
                    t += f"\\4a{ass_alpha(al * 0.6)}"
                return t

            def bord(s: dict[str, float]) -> str:
                return fnum((pad if box else float(c.get("outline", 0))) * s["scale"])

            if box:
                tags.append(f"\\3c{ass_color(c.get('boxColor', '#000000'))}")
            else:
                tags.append(f"\\3c{ass_color(c.get('outlineColor', '#000000'))}")
            tags.append(f"\\bord{bord(sa)}")
            tags.append(f"\\shad{fnum(max(2.0, size * sa['scale'] / 20))}" if c.get("shadow") else "\\shad0")
            tags.append(alpha_tags(sa))
            if abs(sa["rot"]) > 1e-4:
                tags.append(f"\\frz{fnum(-sa['rot'])}")
            change = ""
            if abs(sb["scale"] - sa["scale"]) > 1e-5:
                r = 100 * sb["scale"] / sa["scale"]
                change += f"\\fscx{fnum(r)}\\fscy{fnum(r)}\\bord{bord(sb)}"
            if abs(sb["rot"] - sa["rot"]) > 1e-4:
                change += f"\\frz{fnum(-sb['rot'])}"
            if abs(sb["alpha"] - sa["alpha"]) > 1e-4:
                change += alpha_tags(sb)
            if change:
                tags.append(f"\\t({change})")
            body = text
            layer = layer_of[c["track"]] * 3
            span = f"{ass_time(start + a)},{ass_time(start + b)},{style},,0,0,0,,"
            if cap_mode:
                alpha_change = abs(sb["alpha"] - sa["alpha"]) > 1e-4
                hidden = "\\1a&HFF&\\3a&HFF&\\4a&HFF&"
                shown = alpha_tags(sa) + (f"\\t({alpha_tags(sb)})" if alpha_change else "")
                if box:
                    # libass draws one box per styled run (overlaps show as dark stripes), so the
                    # box is a separate line underneath with invisible text, and the words carry none
                    shown += "\\3a&HFF&"
                    lines.append(f"Dialogue: {layer - 2},{span}{{{''.join(tags)}}}{{\\1a&HFF&\\4a&HFF&}}{text}")
                states = caption_unit_states(cap_mode, unit_times, a)
                emph = caption_emph(c, units)
                scale_t = change if "\\fscx" in change else ""
                pop_tag = ""
                if cap_mode == "pop":
                    pop_tag = f"\\fscx{fnum(100 * CAP_POP)}\\fscy{fnum(100 * CAP_POP)}"
                    if scale_t:
                        r = 100 * sb["scale"] / sa["scale"] * CAP_POP
                        pop_tag += f"\\t(\\fscx{fnum(r)}\\fscy{fnum(r)})"
                if cap_mode == "pill" and any(hl for _, hl in states):
                    # the word's box: a Box-style line under the text, only the current word's box shows
                    ppad = size * CAP_PILL_PAD
                    btags = [t for t in tags if not t.startswith(("\\bord", "\\3c", "\\1a", "\\t("))]
                    bparts, line_no = [], 0
                    for unit, (vis, hl) in zip(units, states):
                        if unit["line"] != line_no:
                            bparts.append("\\N" * (unit["line"] - line_no))
                            line_no = unit["line"]
                        core, sp = split_trailing_space(unit["text"])
                        box_a = f"\\3a{ass_alpha(sa['alpha'])}" if hl and vis else "\\3a&HFF&"
                        bparts.append(f"{{\\1a&HFF&\\4a&HFF&{box_a}}}{ass_escape(core)}")
                        if sp:
                            bparts.append(f"{{\\1a&HFF&\\4a&HFF&\\3a&HFF&}}{ass_escape(sp)}")
                    lines.append(f"Dialogue: {layer - 1},{span.replace(style, 'Box', 1)}"
                                 f"{{{''.join(btags)}\\3c{hl_col}\\bord{fnum(ppad * sa['scale'])}}}{''.join(bparts)}")
                parts, line_no = [], 0
                for i, (unit, (vis, hl)) in enumerate(zip(units, states)):
                    if unit["line"] != line_no:
                        parts.append("\\N" * (unit["line"] - line_no))
                        line_no = unit["line"]
                    # pill: the current word stays in the text colour (on its coloured box)
                    lit = (hl and cap_mode != "pill") or (emph[i] and not (hl and cap_mode == "pill"))
                    col = hl_col if lit else base_col
                    extra = pop_tag if (hl and pop_tag) else ""
                    parts.append(f"{{\\c{col}{extra}{shown if vis else hidden}}}{ass_escape(unit['text'])}")
                    if extra:  # back to normal size (and the clip's own zoom) for the next words
                        back = "\\fscx100\\fscy100"
                        if scale_t:
                            r = 100 * sb["scale"] / sa["scale"]
                            back += f"\\t(\\fscx{fnum(r)}\\fscy{fnum(r)})"
                        parts.append(f"{{{back}}}")
                body = "".join(parts)
            lines.append(f"Dialogue: {layer},{span}{{{''.join(tags)}}}{body}")
    if not lines:
        return None
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Plain,Kantumruy Pro,48,&H00FFFFFF,&H00FFFFFF,&H00000000,&H60000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1
Style: Box,Kantumruy Pro,48,&H00FFFFFF,&H00FFFFFF,&H60000000,&H60000000,0,0,0,0,100,100,0,0,3,12,0,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    return header + "\n".join(lines) + "\n"


def srt_time(t: float) -> str:
    ms = max(0, int(round(t * 1000)))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def build_srt(project: dict[str, Any]) -> str:
    tracks = track_map(project)
    sub_tracks = {tid for tid, t in tracks.items() if t["kind"] == "text" and t.get("subtitle")}
    clips = [
        c for c in project.get("clips", [])
        if c.get("type") == "text" and clip_enabled(c)
        and (not sub_tracks or c["track"] in sub_tracks)
    ]
    clips.sort(key=lambda c: c["start"])
    blocks = []
    for i, c in enumerate(clips, 1):
        blocks.append(f"{i}\n{srt_time(c['start'])} --> {srt_time(c['start'] + c['dur'])}\n{c.get('text', '').strip()}\n")
    return "\n".join(blocks)


# ------------------------------------------------------------------ video layers
def color_filters(fx: dict[str, Any], opacity: float, blur_scale: float) -> tuple[list[str], list[str]]:
    """Return (filters before format=rgba, filters after) for the colour/look settings."""
    pre: list[str] = []
    post: list[str] = []
    contrast = float(fx.get("contrast", 1))
    saturate = float(fx.get("saturate", 1))
    gray = float(fx.get("grayscale", 0))
    hue = float(fx.get("hue", 0))
    sepia = float(fx.get("sepia", 0))
    bright = float(fx.get("brightness", 1))
    blur = float(fx.get("blur", 0))
    vignette = float(fx.get("vignette", 0))
    if abs(contrast - 1) > 1e-3 or abs(saturate - 1) > 1e-3:
        pre.append(f"eq=contrast={fnum(contrast)}:saturation={fnum(saturate)}")
    if gray > 1e-3 or abs(hue) > 1e-3:
        pre.append(f"hue=h={fnum(hue)}:s={fnum(max(0.0, 1 - gray))}")
    if vignette > 1e-3:
        pre.append(f"vignette=angle={fnum(0.15 + 1.1 * min(1.0, vignette))}")
    if sepia > 1e-3 or abs(bright - 1) > 1e-3 or opacity < 0.999:
        m = []
        for r in range(3):
            row = []
            for col in range(3):
                ident = 1.0 if r == col else 0.0
                row.append(bright * ((1 - sepia) * ident + sepia * SEPIA[r][col]))
            m.append(row)
        names = "rgb"
        opts = []
        for r in range(3):
            for col in range(3):
                opts.append(f"{names[r]}{names[col]}={fnum(m[r][col])}")
        opts.append(f"aa={fnum(opacity)}")
        post.append("colorchannelmixer=" + ":".join(opts))
    if blur > 0.05:
        post.append(f"gblur=sigma={fnum(blur * blur_scale)}")
    return pre, post


def build_video_layer(
    c: dict[str, Any], media: dict[str, Any], idx: int, label: str,
    project: dict[str, Any], ext: float, dip_out: float,
    project_dir: Path | None = None,
) -> tuple[list[str], str]:
    """Return (filter lines, overlay filter args) for a single visual clip."""
    W, H = int(project["width"]), int(project["height"])
    fps = float(project.get("fps", 30))
    start, dur = float(c["start"]), float(c["dur"])
    total = dur + ext
    speed = float(c.get("speed", 1) or 1)
    crop = c.get("crop") or {}
    cl, cr = float(crop.get("l", 0)), float(crop.get("r", 0))
    ct, cb = float(crop.get("t", 0)), float(crop.get("b", 0))
    sw, sh = float(media.get("width") or W), float(media.get("height") or H)
    cw, ch = sw * max(0.05, 1 - cl - cr), sh * max(0.05, 1 - ct - cb)
    key = c.get("key") or {}
    keyed = bool(key.get("on"))
    fit = c.get("fit", "fit")
    if keyed and fit == "blur":
        fit = "fit"
    ease = bool(c.get("kfEase"))
    keys = {k: get_keys(c, k, W, H) for k in KF_PROPS}
    s0 = prop_default(c, "scale", W, H)
    r0 = prop_default(c, "rot", W, H)
    x0, y0 = prop_default(c, "x", W, H), prop_default(c, "y", W, H)
    s_vals = [v for _, v in keys["scale"]] if keys["scale"] else [s0]
    tr = c.get("trans") or {}
    ttype = tr.get("type", "none")
    td = min(float(tr.get("dur", 0) or 0), dur)
    if td <= 0:
        ttype = "none"
    zoom = ttype == "zoom"
    smax = max(max(s_vals), 0.01) * (1 + ZOOM_TRANS if zoom else 1)

    f: list[str] = []
    src = f"[{idx}:v]"
    chain: list[str] = []
    if c["type"] == "video":
        chain.append(f"setpts=(PTS-STARTPTS)/{fnum(speed)}")
    else:
        chain.append("setpts=PTS-STARTPTS")
    chain.append(f"fps={fnum(fps)}")
    chain.append(f"tpad=stop_mode=clone:stop_duration={fnum(total + 1)}")
    chain.append(f"trim=duration={fnum(total)}")
    chain.append("setpts=PTS-STARTPTS")
    if cl or cr or ct or cb:
        chain.append(
            f"crop=iw*{fnum(1 - cl - cr)}:ih*{fnum(1 - ct - cb)}:iw*{fnum(cl)}:ih*{fnum(ct)}"
        )
    if c.get("flipH"):
        chain.append("hflip")
    if c.get("flipV"):
        chain.append("vflip")
    if keyed:
        col = (key.get("color") or "#00ff00").lstrip("#")
        chain.append(
            f"chromakey=color=0x{col}:similarity={fnum(max(0.01, float(key.get('similarity', 0.3))))}:"
            f"blend={fnum(float(key.get('blend', 0.1)))}"
        )
        if key.get("spill", True):
            r, g, b = (int(col[i:i + 2], 16) for i in (0, 2, 4))
            chain.append(f"despill=type={'blue' if b > g else 'green'}")

    if fit == "blur":
        pw, ph = even(W * smax), even(H * smax)
        f.append(f"{src}{','.join(chain)},split[{label}a][{label}b]")
        f.append(
            f"[{label}a]scale={pw}:{ph}:force_original_aspect_ratio=increase,crop={pw}:{ph},"
            f"gblur=sigma={fnum(30 * smax)},eq=brightness=-0.08[{label}bg]"
        )
        f.append(f"[{label}b]scale={pw}:{ph}:force_original_aspect_ratio=decrease[{label}fg]")
        f.append(f"[{label}bg][{label}fg]overlay=(W-w)/2:(H-h)/2[{label}base]")
    else:
        k = min(W / cw, H / ch) if fit == "fit" else max(W / cw, H / ch)
        pw, ph = even(cw * k * smax), even(ch * k * smax)
        chain.append(f"scale={pw}:{ph}:flags=bicubic")
        f.append(f"{src}{','.join(chain)}[{label}base]")

    static_op = 1.0 if keys["opacity"] else prop_default(c, "opacity", W, H)
    pre, post = color_filters(c.get("fx") or {}, static_op, smax)
    lut_f: list[str] = []
    if c.get("lut") and project_dir is not None:
        lut_path = (Path(project_dir) / str(c["lut"])).resolve()
        if (lut_path.is_file() and lut_path.suffix.lower() == ".cube"
                and lut_path.is_relative_to(Path(project_dir).resolve())):
            lut_f.append(f"lut3d=file='{escape_filter_path(lut_path)}':interp=tetrahedral")
    # blend=screen: footage shot on black -> alpha = brightest channel, colour un-premultiplied,
    # so a normal "over" gives c + bg*(1-max(c)) (exact screen for neutral/grey light, close for colour)
    screen_f = [
        "geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='max(max(r(X,Y),g(X,Y)),b(X,Y))'",
        "unpremultiply=inplace=1",
    ] if c.get("blend") == "screen" else []
    chain2 = lut_f + pre + ["format=rgba"] + screen_f + post
    if keys["opacity"]:
        op = kf_expr(keys["opacity"], "T", ease)
        chain2.append(f"geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='alpha(X,Y)*clip({op},0,1)'")
    fi = float(c.get("fadeIn", 0) or 0)
    if ttype in ("dissolve", "zoom", "dip"):
        fi = max(fi, td)
    fo = max(float(c.get("fadeOut", 0) or 0), dip_out)
    if fi > 0:
        chain2.append(f"fade=t=in:st=0:d={fnum(fi)}:alpha=1")
    if fo > 0:
        chain2.append(f"fade=t=out:st={fnum(max(0.0, total - fo))}:d={fnum(fo)}:alpha=1")
    box_w, box_h = pw, ph
    if keys["rot"] or abs(r0) > 1e-3:
        angle = kf_expr(keys["rot"], "t", ease, math.pi / 180) if keys["rot"] else fnum(math.radians(r0))
        chain2.append(f"rotate=a='{angle}':ow='hypot(iw,ih)':oh='hypot(iw,ih)':c=black@0")
        box_w = box_h = even(math.hypot(pw, ph))
    dyn_scale = bool(keys["scale"]) or zoom
    if dyn_scale:
        s_expr = f"({kf_expr(keys['scale'], 't', ease) if keys['scale'] else fnum(s0)})"
        if zoom:
            q = f"clip(t/{fnum(td)},0,1)"
            s_expr += f"*(1+{fnum(ZOOM_TRANS)}*(1-{ease_expr(q)}))"
        chain2.append(
            f"scale=w='max(2,trunc({box_w}*{s_expr}/{fnum(smax)}/2)*2)':"
            f"h='max(2,trunc({box_h}*{s_expr}/{fnum(smax)}/2)*2)':eval=frame"
        )
    elif abs(smax - s0) > 1e-4:
        chain2.append(f"scale={even(box_w * s0 / smax)}:{even(box_h * s0 / smax)}")
    chain2.append(f"setpts=PTS+{fnum(start)}/TB")
    f.append(f"[{label}base]{','.join(chain2)}[{label}]")

    T = f"(t-{fnum(start)})"
    x_expr = kf_expr(keys["x"], T, ease) if keys["x"] else fnum(x0)
    y_expr = kf_expr(keys["y"], T, ease) if keys["y"] else fnum(y0)
    dynamic = dyn_scale or bool(keys["x"]) or bool(keys["y"])
    if ttype in SLIDES:
        q = f"clip({T}/{fnum(td)},0,1)"
        off = f"(1-{ease_expr(q)})"
        if ttype == "slideleft":
            x_expr = f"{x_expr}+{W}*{off}"
        elif ttype == "slideright":
            x_expr = f"{x_expr}-{W}*{off}"
        elif ttype == "slideup":
            y_expr = f"{y_expr}+{H}*{off}"
        else:
            y_expr = f"{y_expr}-{H}*{off}"
        dynamic = True
    overlay = (
        f"overlay=x='{x_expr}-overlay_w/2':y='{y_expr}-overlay_h/2':"
        f"eval={'frame' if dynamic else 'init'}:eof_action=pass:format=auto"
    )
    return f, overlay


# ------------------------------------------------------------------ main builder
def build_command(
    project: dict[str, Any],
    media_dir: Path,
    out_path: Path,
    work_dir: Path,
    kind: str = "video",
    encoder: str = "libx264",
    quality: str = "high",
    font_ratio: dict[str, float] | None = None,
) -> tuple[list[str], float]:
    """Build the full FFmpeg command for the project. Returns (cmd, duration)."""
    font_ratio = font_ratio or {}
    W, H = int(project["width"]), int(project["height"])
    fps = float(project.get("fps", 30))
    total = timeline_duration(project)
    tracks = track_map(project)
    media = project.get("media", {})
    ext, dip = transition_info(project)
    audio_cfg = project.get("audio") or {}

    inputs: list[str] = []
    graph: list[str] = []
    n_inputs = 0

    def add_input(args: list[str]) -> int:
        nonlocal n_inputs
        inputs.extend(args)
        n_inputs += 1
        return n_inputs - 1

    # Track order in the project is top -> bottom in the UI; composite bottom-up.
    track_order = [t["id"] for t in project.get("tracks", [])]
    order_index = {tid: i for i, tid in enumerate(track_order)}
    clips = [c for c in project.get("clips", []) if clip_enabled(c) and c["track"] in tracks]

    video_clips = [
        c for c in clips
        if c["type"] in ("video", "image") and tracks[c["track"]]["kind"] == "video"
        and not tracks[c["track"]].get("hidden") and c.get("media") in media
    ]
    video_clips.sort(key=lambda c: (-order_index[c["track"]], c["start"]))

    audio_sources: list[tuple[dict[str, Any], str]] = []  # (clip, role)
    for c in clips:
        tr = tracks[c["track"]]
        m = media.get(c.get("media", ""))
        if not m or tr.get("muted") or c.get("mute"):
            continue
        if c["type"] == "audio" and tr["kind"] == "audio":
            audio_sources.append((c, tr.get("role", "voice")))
        elif c["type"] == "video" and m.get("hasAudio") and tr["kind"] == "video":
            audio_sources.append((c, "sfx"))

    clip_input: dict[str, int] = {}

    def input_for(c: dict[str, Any]) -> int:
        if c["id"] in clip_input:
            return clip_input[c["id"]]
        m = media[c["media"]]
        path = str((media_dir / m["file"]).resolve())
        e = ext.get(c["id"], 0.0)
        # VP9 alpha WebM: the native decoder drops alpha, libvpx-vp9 keeps it
        dec = ["-c:v", "libvpx-vp9"] if m.get("alpha") and path.lower().endswith(".webm") else []
        if c["type"] == "image":
            idx = add_input(["-loop", "1", "-framerate", fnum(fps), "-t", fnum(c["dur"] + e + 0.5), "-i", path])
        else:
            speed = float(c.get("speed", 1) or 1)
            idx = add_input([
                "-ss", fnum(c.get("in", 0)), "-t", fnum((c["dur"] + e) * speed + 0.5), *dec, "-i", path,
            ])
        clip_input[c["id"]] = idx
        return idx

    # ---------------- video
    if kind == "video":
        bg = (project.get("bg") or "#000000").lstrip("#")
        graph.append(f"color=c=0x{bg}:s={W}x{H}:r={fnum(fps)}:d={fnum(total)},format=yuv420p[base0]")
        cur = "base0"
        for i, c in enumerate(video_clips):
            idx = input_for(c)
            label = f"v{i}"
            lines, overlay = build_video_layer(
                c, media[c["media"]], idx, label, project, ext.get(c["id"], 0.0), dip.get(c["id"], 0.0),
                project_dir=media_dir,
            )
            graph.extend(lines)
            nxt = f"base{i + 1}"
            graph.append(f"[{cur}][{label}]{overlay}[{nxt}]")
            cur = nxt
        ass = build_ass(project, font_ratio)
        vtail = []
        if ass:
            ass_path = work_dir / "text.ass"
            ass_path.write_text(ass, encoding="utf-8")
            vtail.append(f"ass='{escape_filter_path(ass_path)}'")
        vtail.append("format=yuv420p")
        graph.append(f"[{cur}]{','.join(vtail)}[vout]")

    # ---------------- audio
    groups: dict[str, list[str]] = {"voice": [], "music": [], "sfx": []}
    for i, (c, role) in enumerate(audio_sources):
        idx = input_for(c)
        e = ext.get(c["id"], 0.0)
        dur = float(c["dur"]) + e
        speed = float(c.get("speed", 1) or 1)
        chain = ["asetpts=PTS-STARTPTS"] + atempo_chain(speed)
        chain.append("aformat=sample_rates=48000:channel_layouts=stereo")
        if c.get("denoise"):
            chain.append("afftdn=nf=-25")
        vol = float(c.get("volume", 1))
        if abs(vol - 1) > 1e-3:
            chain.append(f"volume={fnum(vol)}")
        tr = c.get("trans") or {}
        fi = float(c.get("fadeIn", 0) or 0)
        if tr.get("type", "none") != "none":
            fi = max(fi, min(float(tr.get("dur", 0) or 0), c["dur"]))
        fo = max(float(c.get("fadeOut", 0) or 0), e, dip.get(c["id"], 0.0))
        chain.append("apad")
        chain.append(f"atrim=0:{fnum(dur)}")
        if fi > 0:
            chain.append(f"afade=t=in:st=0:d={fnum(fi)}")
        if fo > 0:
            chain.append(f"afade=t=out:st={fnum(max(0.0, dur - fo))}:d={fnum(fo)}")
        ms = int(round(float(c["start"]) * 1000))
        chain.append(f"adelay=delays={ms}:all=1")
        label = f"a{i}"
        graph.append(f"[{idx}:a]{','.join(chain)}[{label}]")
        groups.setdefault(role, []).append(label)

    graph.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{fnum(total)}[asil]")
    mix_inputs = ["asil"]

    def mix(labels: list[str], out: str) -> str:
        if len(labels) == 1:
            graph.append(f"[{labels[0]}]anull[{out}]")
        else:
            ins = "".join(f"[{x}]" for x in labels)
            graph.append(f"{ins}amix=inputs={len(labels)}:normalize=0:duration=longest[{out}]")
        return out

    voice = mix(groups["voice"], "gvoice") if groups["voice"] else None
    music = mix(groups["music"], "gmusic") if groups["music"] else None
    sfx = mix(groups["sfx"], "gsfx") if groups["sfx"] else None
    if voice and music and audio_cfg.get("duck", True):
        # the key is padded with silence: sidechaincompress stops at the end of its shorter input,
        # which used to cut the music off as soon as the last voice clip ended
        graph.append("[gvoice]asplit[gvoice2][vkey0]")
        graph.append("[vkey0]apad[vkey]")
        amount = float(audio_cfg.get("duckAmount", 0.25))
        ratio = max(1.5, min(20.0, 1.0 / max(0.05, amount)))
        graph.append(
            f"[gmusic][vkey]sidechaincompress=threshold=0.015:ratio={fnum(ratio)}:"
            f"attack=30:release=500:makeup=1[gmusicd]"
        )
        voice, music = "gvoice2", "gmusicd"
    mix_inputs += [x for x in (voice, music, sfx) if x]
    ins = "".join(f"[{x}]" for x in mix_inputs)
    master = []
    if audio_cfg.get("loudnorm", True):
        master.append(f"loudnorm=I={fnum(audio_cfg.get('lufs', -14))}:TP=-1.5:LRA=11")
        master.append("aresample=48000")
    master.append("alimiter=limit=0.97:level=false")
    master.append(f"atrim=0:{fnum(total)}")
    graph.append(
        f"{ins}amix=inputs={len(mix_inputs)}:normalize=0:duration=first,{','.join(master)}[aout]"
    )

    script = work_dir / "filter.txt"
    script.write_text(";\n".join(graph), encoding="utf-8")

    cmd = ["ffmpeg", "-y", "-hide_banner", "-nostats", "-progress", "pipe:1", *inputs,
           "-/filter_complex", str(script)]
    if kind == "video":
        cmd += ["-map", "[vout]", "-map", "[aout]"]
        q = {"high": (18, 19), "medium": (22, 24), "small": (26, 28)}.get(quality, (18, 19))
        if encoder == "h264_nvenc":
            cmd += ["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr",
                    "-cq", str(q[1]), "-b:v", "0", "-spatial-aq", "1"]
        else:
            cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", str(q[0])]
        cmd += ["-pix_fmt", "yuv420p", "-r", fnum(fps), "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart"]
    else:
        cmd += ["-map", "[aout]"]
        if out_path.suffix.lower() == ".mp3":
            cmd += ["-c:a", "libmp3lame", "-b:a", "192k"]
        else:
            cmd += ["-c:a", "pcm_s16le"]
    cmd += ["-t", fnum(total), str(out_path)]
    return cmd, total
