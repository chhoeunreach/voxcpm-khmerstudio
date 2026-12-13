"""Plugin packs for Khmer Video Studio: overlays, LUTs, effects and motion-graphic templates.

A pack is a folder resources/packs/<packId>/ with a pack.json and its files (see TEAM_SPEC "Pack format").
Sources:
  * builtin  - the "starter" pack, generated offline and procedurally (numpy / PIL / ffmpeg), CC0-1.0
  * catalog  - curated free footage from Wikimedia Commons (licence checked, credit stored), installed on demand
  * import   - a .zip made by "export" (or by hand)

Pure functions only (no FastAPI); server.py wraps them in HTTP endpoints.
"""
from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
PACKS_DIR = ROOT / "resources" / "packs"
CATALOG_CACHE = PACKS_DIR / ".catalog_cache.json"
EXPORT_DIR = Path(tempfile.gettempdir()) / "kvs_pack_exports"

KINDS = ("overlay", "lut", "effect", "mogrt")
ALLOWED_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".webm", ".mp4", ".mov", ".cube", ".json", ".txt", ".md"}
OVERLAY_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".webm", ".mp4", ".mov"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
MAX_ZIP = 500 * 1024 * 1024
MOTIONS = ("zoomin", "zoomout", "panleft", "panright", "drift", "punch", "bounce", "shake", "slam")
TRANSITIONS = ("dissolve", "dip", "zoom", "slideleft", "slideright", "slideup", "slidedown")
FX_KEYS = ("brightness", "contrast", "saturate", "grayscale", "sepia", "hue", "blur", "vignette")
STARTER_VERSION = "1.0"

_lock = threading.Lock()


class PackError(Exception):
    """User-facing error (message in Khmer/English)."""


# ------------------------------------------------------------------ helpers
def sanitize_id(s: str, fallback: str = "pack") -> str:
    s = re.sub(r"[^a-z0-9_\-]+", "_", (s or "").lower()).strip("_-")
    return (s or fallback)[:48]


def pack_dir(pack_id: str) -> Path:
    if not re.fullmatch(r"[a-z0-9_\-]{1,48}", pack_id or ""):
        raise PackError("Bad pack id")
    return PACKS_DIR / pack_id


def safe_rel(rel: str) -> str | None:
    """Normalise a pack-relative path; None when it escapes the pack (zip-slip, absolute, drive)."""
    rel = (rel or "").replace("\\", "/").strip()
    if not rel or rel.startswith("/") or re.match(r"^[A-Za-z]:", rel) or "\x00" in rel:
        return None
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        return None
    return "/".join(parts)


def pack_file(pack_id: str, rel: str) -> Path:
    """Resolved path of a file inside an installed pack (raises on traversal / missing)."""
    base = pack_dir(pack_id).resolve()
    r = safe_rel(rel)
    if r is None:
        raise PackError("Bad path")
    p = (base / r).resolve()
    if base not in p.parents or not p.is_file():
        raise FileNotFoundError(rel)
    return p


def _write_json(path: Path, data: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def _ffmpeg(args: list[str], timeout: int = 600) -> None:
    out = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-v", "error", *args], capture_output=True,
                         text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip()[-500:])


def _probe_duration(p: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                         capture_output=True, text=True)
    try:
        return round(float(out.stdout.strip()), 3)
    except ValueError:
        return 0.0


# ------------------------------------------------------------------ validation
def _clean_tags(v: Any) -> list[str]:
    if not isinstance(v, list):
        return []
    return [re.sub(r"[^a-z0-9\-]", "", str(t).lower())[:24] for t in v if str(t).strip()][:20]


def validate_pack(data: Any, root: Path | None = None) -> tuple[dict[str, Any], list[str]]:
    """Clean a pack.json dict. Unknown kinds / bad files are dropped and listed in the warnings.
    root: folder holding the pack files (checked for existence) or None."""
    if not isinstance(data, dict):
        raise PackError("pack.json មិនត្រឹមត្រូវ (not an object)")
    warn: list[str] = []
    pack = {
        "id": sanitize_id(str(data.get("id") or data.get("name") or "pack")),
        "name": str(data.get("name") or data.get("id") or "Pack")[:80],
        "version": str(data.get("version") or "1.0")[:20],
        "author": str(data.get("author") or "")[:120],
        "license": str(data.get("license") or "")[:60],
        "credit": str(data.get("credit") or "")[:2000],
        "source": str(data.get("source") or "import"),
        "items": [],
    }
    if data.get("desc"):
        pack["desc"] = str(data["desc"])[:500]

    def file_ok(rel: Any, exts: set[str], what: str, iid: str) -> str | None:
        r = safe_rel(str(rel or ""))
        if not r:
            warn.append(f"{iid}: {what} path មិនត្រឹមត្រូវ")
            return None
        if Path(r).suffix.lower() not in exts:
            warn.append(f"{iid}: {what} extension {Path(r).suffix} not allowed")
            return None
        if root is not None and not (root / r).is_file():
            warn.append(f"{iid}: {what} '{r}' missing")
            return None
        return r

    seen: set[str] = set()
    items = data.get("items") if isinstance(data.get("items"), list) else []
    for raw in items:
        if not isinstance(raw, dict):
            warn.append("item ignored (not an object)")
            continue
        kind = raw.get("kind")
        iid = sanitize_id(str(raw.get("id") or raw.get("name") or ""), "item")
        if kind not in KINDS:
            warn.append(f"{iid}: unknown kind '{kind}' dropped")
            continue
        base = iid
        n = 2
        while iid in seen:
            iid = f"{base}_{n}"
            n += 1
        it: dict[str, Any] = {"id": iid, "kind": kind, "name": str(raw.get("name") or iid)[:80],
                              "tags": _clean_tags(raw.get("tags"))}
        for k in ("license", "credit", "desc"):
            if raw.get(k):
                it[k] = str(raw[k])[:1000]
        if raw.get("thumb"):
            t = file_ok(raw["thumb"], IMAGE_EXT, "thumb", iid)
            if t:
                it["thumb"] = t
        if kind == "overlay":
            f = file_ok(raw.get("file"), OVERLAY_EXT, "file", iid)
            if not f:
                continue
            it["file"] = f
            it["blend"] = "screen" if raw.get("blend") == "screen" else "normal"
            it["alpha"] = bool(raw.get("alpha"))
            try:
                it["duration"] = max(0.0, float(raw.get("duration") or 0))
            except (TypeError, ValueError):
                it["duration"] = 0.0
        elif kind == "lut":
            f = file_ok(raw.get("file"), {".cube"}, "file", iid)
            if not f:
                continue
            if root is not None:
                try:
                    head = (root / f).read_text(encoding="utf-8", errors="replace")[:4000]
                    m = re.search(r"LUT_3D_SIZE\s+(\d+)", head)
                    if not m or not (2 <= int(m.group(1)) <= 65):
                        warn.append(f"{iid}: LUT_3D_SIZE missing or > 65")
                        continue
                except OSError:
                    continue
            it["file"] = f
        elif kind == "effect":
            e = raw.get("effect") if isinstance(raw.get("effect"), dict) else {}
            eff: dict[str, Any] = {}
            if isinstance(e.get("fx"), dict):
                fx = {}
                for k in FX_KEYS:
                    if k in e["fx"]:
                        try:
                            fx[k] = float(e["fx"][k])
                        except (TypeError, ValueError):
                            pass
                if fx:
                    eff["fx"] = fx
            if e.get("motion") in MOTIONS:
                eff["motion"] = e["motion"]
            if e.get("transition") in TRANSITIONS:
                eff["transition"] = e["transition"]
            for k in ("fadeIn", "fadeOut"):
                if e.get(k):
                    try:
                        eff[k] = max(0.0, min(5.0, float(e[k])))
                    except (TypeError, ValueError):
                        pass
            for k in ("lut", "overlay"):
                if e.get(k):
                    eff[k] = sanitize_id(str(e[k]), "")
            if e.get("transDur") is not None:
                try:
                    eff["transDur"] = max(0.05, min(5.0, float(e["transDur"])))
                except (TypeError, ValueError):
                    pass
            # exact keyframes: {prop: [[t (fraction of clip), value], ...]}
            if isinstance(e.get("kfr"), dict):
                kfr = {}
                for p, keys in list(e["kfr"].items())[:16]:
                    if not (isinstance(p, str) and p.isalnum() and len(p) <= 16 and isinstance(keys, list)):
                        continue
                    pts = []
                    for kv in keys[:200]:
                        try:
                            pts.append([max(0.0, min(1.0, float(kv[0]))), float(kv[1])])
                        except (TypeError, ValueError, IndexError):
                            pass
                    if pts:
                        kfr[p] = pts
                if kfr:
                    eff["kfr"] = kfr
                    eff["kfEase"] = bool(e.get("kfEase"))
            if not eff:
                warn.append(f"{iid}: empty effect dropped")
                continue
            it["effect"] = eff
        elif kind == "mogrt":
            try:
                it["dur"] = max(0.2, min(120.0, float(raw.get("dur") or 4)))
            except (TypeError, ValueError):
                it["dur"] = 4.0
            fields = []
            for fd in raw.get("fields") or []:
                if isinstance(fd, dict) and fd.get("key"):
                    fields.append({"key": re.sub(r"\W", "", str(fd["key"]))[:30], "label": str(fd.get("label") or fd["key"])[:60],
                                   "default": str(fd.get("default") or "")[:300]})
            clips = []
            for c in raw.get("clips") or []:
                if not isinstance(c, dict) or not isinstance(c.get("text"), str):
                    continue
                cc: dict[str, Any] = {"layer": int(c.get("layer") or 0), "start": float(c.get("start") or 0),
                                      "dur": float(c.get("dur") or it["dur"]), "text": c["text"][:500],
                                      "props": c.get("props") if isinstance(c.get("props"), dict) else {},
                                      "xr": float(c.get("xr", 0.5)), "yr": float(c.get("yr", 0.5))}
                if isinstance(c.get("kfr"), dict):
                    kfr = {}
                    for k in ("x", "y", "scale", "opacity", "rot"):
                        v = c["kfr"].get(k)
                        if isinstance(v, list):
                            kfr[k] = [[float(a), float(b)] for a, b in (p for p in v if isinstance(p, list) and len(p) == 2)]
                    if kfr:
                        cc["kfr"] = kfr
                if c.get("kfEase"):
                    cc["kfEase"] = True
                if c.get("sizer"):
                    cc["sizer"] = float(c["sizer"])
                clips.append(cc)
            if not clips:
                warn.append(f"{iid}: mogrt without text clips dropped")
                continue
            it["fields"], it["clips"] = fields, clips
        seen.add(iid)
        pack["items"].append(it)
    return pack, warn


# ------------------------------------------------------------------ listing
def _with_urls(pack: dict[str, Any]) -> dict[str, Any]:
    p = dict(pack)
    pid = p["id"]
    items = []
    for it in p.get("items", []):
        it = dict(it)
        if it.get("file"):
            it["url"] = f"/packs/{pid}/{urllib.parse.quote(it['file'])}"
        if it.get("thumb"):
            it["thumb_url"] = f"/packs/{pid}/{urllib.parse.quote(it['thumb'])}"
        it["ref"] = f"{pid}/{it['id']}"
        items.append(it)
    p["items"] = items
    return p


def read_pack(pack_id: str) -> dict[str, Any]:
    f = pack_dir(pack_id) / "pack.json"
    if not f.is_file():
        raise FileNotFoundError(pack_id)
    return json.loads(f.read_text(encoding="utf-8"))


def list_packs() -> list[dict[str, Any]]:
    ensure_starter()
    out = []
    for d in sorted(PACKS_DIR.iterdir()):
        if not d.is_dir() or d.name.startswith((".", "_")) or not (d / "pack.json").is_file():
            continue
        try:
            out.append(_with_urls(json.loads((d / "pack.json").read_text(encoding="utf-8"))))
        except Exception:
            continue
    out.sort(key=lambda p: (p.get("source") != "builtin", p.get("source") != "catalog", p.get("name", "")))
    return out


def find_item(ref: str) -> tuple[dict[str, Any], dict[str, Any]]:
    if not isinstance(ref, str) or "/" not in ref:
        raise PackError("Bad ref")
    pid, iid = ref.split("/", 1)
    pack = read_pack(sanitize_id(pid))
    for it in pack.get("items", []):
        if it.get("id") == iid:
            return pack, it
    raise FileNotFoundError(ref)


def delete_pack(pack_id: str) -> None:
    if pack_id == "starter":
        raise PackError("មិនអាចលុប Starter pack បានទេ")
    d = pack_dir(pack_id)
    if not (d / "pack.json").is_file():
        raise FileNotFoundError(pack_id)
    shutil.rmtree(d)


# ================================================================== builtin starter pack
TW, TH = 320, 180  # thumbnails


def _checker(w: int = TW, h: int = TH):
    from PIL import Image
    yy, xx = np.mgrid[0:h, 0:w]
    c = np.where(((xx // 12) + (yy // 12)) % 2 == 0, 34, 46).astype(np.uint8)
    return Image.fromarray(np.stack([c, c, c + 4], -1), "RGB")


def _thumb_rgba(im, dst: Path) -> None:
    """RGBA image -> small JPG on a dark checker."""
    from PIL import Image
    t = im.convert("RGBA").resize((TW, TH), Image.LANCZOS)
    bg = _checker().convert("RGBA")
    bg.alpha_composite(t)
    bg.convert("RGB").save(dst, quality=85)


def sample_image(w: int = TW, h: int = TH) -> np.ndarray:
    """Built-in sample picture (sky, sun, hills, skin tones, colour chart, grey ramp) -> float RGB 0..1."""
    from PIL import Image, ImageDraw
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    t = (yy / h)[..., None]
    sky = np.array([0.28, 0.52, 0.86]) * (1 - t) + np.array([0.98, 0.72, 0.45]) * t
    img = Image.fromarray((np.clip(sky, 0, 1) * 255).astype(np.uint8), "RGB")
    dr = ImageDraw.Draw(img)
    s = w / 320
    dr.ellipse([60 * s, 40 * s, 100 * s, 80 * s], fill=(255, 226, 150))
    dr.polygon([(0, 125 * s), (70 * s, 95 * s), (140 * s, 118 * s), (200 * s, 100 * s), (200 * s, h), (0, h)], fill=(52, 122, 60))
    dr.polygon([(0, 150 * s), (90 * s, 128 * s), (200 * s, 145 * s), (200 * s, h), (0, h)], fill=(34, 86, 44))
    # temple-like silhouette
    dr.polygon([(120 * s, 128 * s), (132 * s, 88 * s), (138 * s, 70 * s), (144 * s, 88 * s), (156 * s, 128 * s)], fill=(70, 52, 40))
    # skin tones
    for i, col in enumerate([(241, 194, 160), (198, 134, 96), (141, 85, 54)]):
        dr.ellipse([(12 + i * 22) * s, 150 * s, (30 + i * 22) * s, 168 * s], fill=col)
    # colour chart 3x4
    chart = [(115, 82, 68), (194, 150, 130), (98, 122, 157), (87, 108, 67), (133, 128, 177), (103, 189, 170),
             (214, 126, 44), (80, 91, 166), (193, 90, 99), (94, 60, 108), (157, 188, 64), (224, 163, 46)]
    cw = 28 * s
    for i, col in enumerate(chart):
        x0, y0 = 205 * s + (i % 4) * cw, 8 * s + (i // 4) * cw
        dr.rectangle([x0, y0, x0 + cw - 3 * s, y0 + cw - 3 * s], fill=col)
    for i in range(8):
        g = int(i * 255 / 7)
        x0 = 205 * s + i * 14 * s
        dr.rectangle([x0, 100 * s, x0 + 14 * s, 125 * s], fill=(g, g, g))
    for i, col in enumerate([(220, 40, 40), (40, 190, 60), (40, 80, 220), (240, 220, 40)]):
        x0 = 205 * s + i * 28 * s
        dr.rectangle([x0, 132 * s, x0 + 25 * s, 172 * s], fill=col)
    return np.asarray(img).astype(np.float32) / 255.0


# ---- LUT maths (x: [...,3] float 0..1)
def _luma(x):
    return (x[..., 0] * 0.2126 + x[..., 1] * 0.7152 + x[..., 2] * 0.0722)[..., None]


def _sat(x, s):
    l = _luma(x)
    return l + (x - l) * s


def _scurve(x, k):
    return x - k * np.sin(2 * np.pi * x) / (2 * np.pi)


def _lift(x, lo, hi):
    return lo + x * (hi - lo)


def _c(x):
    return np.clip(x, 0, 1)


def _lut_teal_orange(x):
    l = _luma(x)
    x = x + (1 - l) * np.array([-0.07, 0.025, 0.08]) + l * np.array([0.09, 0.02, -0.08])
    return _sat(_scurve(_c(x), 0.35), 1.15)


def _lut_warm_film(x):
    x = x * np.array([1.06, 1.0, 0.86]) + np.array([0.02, 0.01, 0.0])
    return _sat(_lift(_scurve(_c(x), 0.25), 0.05, 0.97), 0.9)


def _lut_cool_blue(x):
    x = x * np.array([0.9, 0.98, 1.1]) + np.array([0.0, 0.01, 0.03])
    return _sat(_scurve(_c(x), 0.2), 0.95)


def _lut_bw(x):
    l = _scurve(_scurve(_c(_luma(x) * 1.03), 0.75), 0.4)
    return np.repeat(l, 3, axis=-1)


def _lut_faded(x):
    x = _lift(_scurve(x, 0.15), 0.09, 0.92)
    return _sat(x, 0.75) * np.array([1.01, 1.0, 0.98])


def _lut_vintage(x):
    sep = np.stack([x @ np.array([0.393, 0.769, 0.189]), x @ np.array([0.349, 0.686, 0.168]),
                    x @ np.array([0.272, 0.534, 0.131])], -1)
    x = x * 0.65 + _c(sep) * 0.35
    l = _luma(x)
    x = x + l * np.array([0.04, 0.03, -0.05]) + (1 - l) * np.array([-0.01, 0.03, 0.02])
    return _sat(_lift(_c(x), 0.06, 0.93), 0.8)


def _lut_gold(x):
    l = _luma(x)
    x = x * np.array([1.08, 1.0, 0.82]) + l ** 2 * np.array([0.06, 0.03, -0.04])
    return _sat(_scurve(_c(x), 0.2), 1.15)


def _lut_bleach(x):
    l = _luma(x)
    x = x * 0.55 + l * 0.45
    return _scurve(_scurve(_c(x), 0.5), 0.25)


def _lut_sunset(x):
    l = _luma(x)
    x = x * np.array([1.04, 0.95, 1.0]) + l * np.array([0.08, -0.02, 0.04]) + (1 - l) * np.array([0.03, -0.02, 0.05])
    return _scurve(_sat(_c(x), 1.1), 0.15)


def _lut_green(x):
    x = _c(x * np.array([0.96, 1.05, 0.98]) + np.array([0.0, 0.01, 0.01])) ** 0.92
    return _sat(x, 1.1)


LUTS = [  # id, name, tags, fn
    ("teal_orange", "Teal & Orange · ភាពយន្ត", ["cinematic", "dramatic", "travel"], _lut_teal_orange),
    ("warm_film", "Warm Film · កក់ក្តៅ", ["warm", "memory", "happy"], _lut_warm_film),
    ("cool_blue", "Cool Blue · ត្រជាក់", ["cool", "calm", "night", "sad"], _lut_cool_blue),
    ("bw_contrast", "B&W Contrast · ស-ខ្មៅ", ["dramatic", "sad", "classic"], _lut_bw),
    ("faded_matte", "Faded Matte · ស្រាល", ["calm", "dream", "soft", "memory"], _lut_faded),
    ("vintage", "Vintage · បុរាណ", ["vintage", "memory", "old"], _lut_vintage),
    ("khmer_gold", "Khmer Gold · មាស", ["warm", "festive", "golden", "happy"], _lut_gold),
    ("bleach_bypass", "Bleach Bypass · ខ្លាំង", ["dramatic", "action", "gritty"], _lut_bleach),
    ("sunset_pink", "Sunset Pink · ថ្ងៃលិច", ["romantic", "warm", "dream", "happy"], _lut_sunset),
    ("fresh_green", "Fresh Green · ស្រស់", ["nature", "fresh", "calm", "happy"], _lut_green),
]


def write_cube(fn: Callable, dst: Path, title: str, n: int = 33) -> None:
    v = np.linspace(0, 1, n)
    b, g, r = np.meshgrid(v, v, v, indexing="ij")  # C-order flatten -> red fastest (cube convention)
    out = _c(fn(np.stack([r, g, b], -1)))
    lines = [f'TITLE "{title}"', f"LUT_3D_SIZE {n}", "DOMAIN_MIN 0 0 0", "DOMAIN_MAX 1 1 1"]
    lines += [f"{a:.6f} {bb:.6f} {cc:.6f}" for a, bb, cc in out.reshape(-1, 3)]
    dst.write_text("\n".join(lines) + "\n", encoding="ascii")


# ---- still overlays (1920x1080 RGBA)
def _ov_leak(W, H, warm=True):
    from PIL import Image
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    if warm:
        c1, c2, p1, p2 = (255, 140, 60), (255, 200, 90), (0.95, 0.05), (0.08, 1.0)
    else:
        c1, c2, p1, p2 = (255, 70, 160), (150, 80, 255), (0.05, 0.1), (0.95, 0.95)
    r1 = np.sqrt(((xx - W * p1[0]) / W) ** 2 + ((yy - H * p1[1]) / H) ** 2)
    r2 = np.sqrt(((xx - W * p2[0]) / W) ** 2 + ((yy - H * p2[1]) / H) ** 2)
    a1 = np.clip(1.15 - r1 * 1.6, 0, 1) ** 1.6 * 210
    a2 = np.clip(0.85 - r2 * 1.7, 0, 1) ** 2 * 170
    a = a1 + a2
    w1 = (a1 / np.maximum(a, 1e-3))[..., None]
    rgb = np.array(c1, np.float32) * w1 + np.array(c2, np.float32) * (1 - w1)
    rgba = np.concatenate([rgb, np.clip(a, 0, 215)[..., None]], -1).astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")


def _ov_vignette(W, H):
    from PIL import Image
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2) / math.sqrt(2)
    a = np.clip((r - 0.35) / 0.65, 0, 1) ** 1.8 * 235
    rgba = np.zeros((H, W, 4), np.uint8)
    rgba[..., 3] = a.astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")


def _ov_letterbox(W, H):
    from PIL import Image
    rgba = np.zeros((H, W, 4), np.uint8)
    bar = int(round((H - W / 2.39) / 2))
    rgba[:bar, :, 3] = 255
    rgba[H - bar:, :, 3] = 255
    return Image.fromarray(rgba, "RGBA")


def _ov_gold_frame(W, H):
    from PIL import Image, ImageDraw, ImageFilter
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    gold, light = (212, 175, 55, 255), (255, 228, 140, 255)
    m1, m2 = 36, 58
    dr.rectangle([m1, m1, W - m1, H - m1], outline=gold, width=8)
    dr.rectangle([m2, m2, W - m2, H - m2], outline=light, width=3)
    for cx, cy in ((m1, m1), (W - m1, m1), (m1, H - m1), (W - m1, H - m1)):
        r = 30
        dr.polygon([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)], fill=gold)
        dr.polygon([(cx, cy - r / 2), (cx + r / 2, cy), (cx, cy + r / 2), (cx - r / 2, cy)], fill=light)
    for cx in (W / 2,):
        for cy in (m1, H - m1):
            dr.ellipse([cx - 12, cy - 12, cx + 12, cy + 12], fill=gold)
    glow = im.filter(ImageFilter.GaussianBlur(6))
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    out.alpha_composite(glow)
    out.alpha_composite(im)
    return out


def _ov_confetti(W, H):
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    rng = np.random.default_rng(11)
    cols = [(255, 214, 10), (255, 79, 121), (0, 198, 255), (123, 63, 228), (46, 204, 113), (255, 159, 28)]
    s = min(W, H) / 1080
    for _ in range(170):
        x, y = rng.uniform(0, W), rng.uniform(0, H)
        w, h = rng.uniform(10, 22) * s, rng.uniform(5, 11) * s
        a = rng.uniform(0, math.pi)
        pts = [(x + math.cos(a) * dx - math.sin(a) * dy, y + math.sin(a) * dx + math.cos(a) * dy)
               for dx, dy in ((-w, -h), (w, -h), (w, h), (-w, h))]
        dr.polygon(pts, fill=cols[int(rng.integers(len(cols)))] + (235,))
    return im


# ---- animated loopable overlays (VP9 + alpha)
AW, AH, FPS = 960, 540, 24


def _over(C, A, col, a, y0, y1, x0, x1):
    """Composite colour `col` with alpha patch `a` over premultiplied accumulators C/A at the box."""
    C[y0:y1, x0:x1] = col * a[..., None] + C[y0:y1, x0:x1] * (1 - a[..., None])
    A[y0:y1, x0:x1] = a + A[y0:y1, x0:x1] * (1 - a)


def _soft_disc(C, A, cx, cy, r, col, alpha, ring=0.0, soft=0.25):
    x0, x1 = int(max(0, cx - r - 2)), int(min(AW, cx + r + 3))
    y0, y1 = int(max(0, cy - r - 2)), int(min(AH, cy + r + 3))
    if x1 <= x0 or y1 <= y0:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / max(r, 0.5)
    m = np.clip((1 - d) / soft, 0, 1)
    if ring:
        m = m * (1 - ring + ring * np.clip((d - 0.55) / 0.45, 0, 1) ** 2 * 1.6)
    _over(C, A, np.asarray(col, np.float32) / 255, np.clip(m * alpha, 0, 1), y0, y1, x0, x1)


def _frames_snow(n):
    T = n
    rng = np.random.default_rng(3)
    N = 230
    x0, y0 = rng.uniform(0, AW, N), rng.uniform(0, AH, N)
    size = rng.uniform(1.2, 4.6, N)
    k = np.where(size > 3.0, 2, 1)  # bigger (nearer) flakes fall faster; integer laps -> seamless loop
    amp, ph, m = rng.uniform(4, 22, N), rng.uniform(0, 2 * np.pi, N), rng.integers(1, 3, N)
    alpha = np.clip(0.45 + size / 8, 0, 0.95)
    for f in range(n):
        t = f / T
        C, A = np.zeros((AH, AW, 3), np.float32), np.zeros((AH, AW), np.float32)
        ys = (y0 + k * (AH + 20) * t) % (AH + 20) - 10
        xs = (x0 + amp * np.sin(2 * np.pi * m * t + ph)) % AW
        for i in range(N):
            _soft_disc(C, A, xs[i], ys[i], size[i], (255, 255, 255), alpha[i], soft=0.6)
        yield C, A


def _frames_bokeh(n):
    rng = np.random.default_rng(5)
    N = 26
    cols = [(255, 214, 140), (255, 170, 90), (255, 140, 190), (140, 200, 255), (255, 240, 200)]
    x0, y0 = rng.uniform(0, AW, N), rng.uniform(0, AH, N)
    r = rng.uniform(18, 60, N)
    ax, ay = rng.uniform(10, 40, N), rng.uniform(15, 45, N)
    ph, ph2 = rng.uniform(0, 2 * np.pi, N), rng.uniform(0, 2 * np.pi, N)
    col = [cols[int(i)] for i in rng.integers(0, len(cols), N)]
    for f in range(n):
        t = f / n
        C, A = np.zeros((AH, AW, 3), np.float32), np.zeros((AH, AW), np.float32)
        for i in range(N):
            a = 0.18 + 0.22 * (0.5 + 0.5 * math.sin(2 * math.pi * t + ph2[i]))
            _soft_disc(C, A, x0[i] + ax[i] * math.sin(2 * math.pi * t + ph[i]),
                       y0[i] + ay[i] * math.cos(2 * math.pi * t + ph[i]), r[i], col[i], a, ring=0.5, soft=0.08)
        yield C, A


def _frames_sparkles(n):
    rng = np.random.default_rng(9)
    N = 46
    x0, y0 = rng.uniform(20, AW - 20, N), rng.uniform(20, AH - 20, N)
    L = rng.uniform(10, 30, N)
    ph, m = rng.uniform(0, 2 * np.pi, N), rng.integers(1, 3, N)
    for f in range(n):
        t = f / n
        C, A = np.zeros((AH, AW, 3), np.float32), np.zeros((AH, AW), np.float32)
        for i in range(N):
            a = max(0.0, math.sin(2 * math.pi * m[i] * t + ph[i])) ** 3
            if a < 0.02:
                continue
            ln = L[i] * (0.6 + 0.4 * a)
            xa, xb = int(max(0, x0[i] - ln)), int(min(AW, x0[i] + ln + 1))
            ya, yb = int(max(0, y0[i] - ln)), int(min(AH, y0[i] + ln + 1))
            yy, xx = np.mgrid[ya:yb, xa:xb].astype(np.float32)
            dx, dy = np.abs(xx - x0[i]), np.abs(yy - y0[i])
            star = np.exp(-dx ** 2 / 2.0) * np.clip(1 - dy / ln, 0, 1) ** 2 + np.exp(-dy ** 2 / 2.0) * np.clip(1 - dx / ln, 0, 1) ** 2
            star += np.exp(-(dx ** 2 + dy ** 2) / (ln * 0.12) ** 2) * 0.9
            aa = np.clip(star * a, 0, 1)
            core = np.clip(np.exp(-(dx ** 2 + dy ** 2) / 6.0), 0, 1)[..., None]
            colr = np.array([1.0, 0.82, 0.42], np.float32) * (1 - core) + core
            C[ya:yb, xa:xb] = colr * aa[..., None] + C[ya:yb, xa:xb] * (1 - aa[..., None])
            A[ya:yb, xa:xb] = aa + A[ya:yb, xa:xb] * (1 - aa)
        yield C, A


def _frames_dust(n):
    from PIL import Image, ImageDraw
    for f in range(n):
        rng = np.random.default_rng(100 + f)  # every frame random (film grain-like) -> loops by construction
        im = Image.new("RGBA", (AW, AH), (0, 0, 0, 0))
        dr = ImageDraw.Draw(im)
        for _ in range(int(rng.integers(8, 22))):
            x, y, r = rng.uniform(0, AW), rng.uniform(0, AH), rng.uniform(0.6, 2.6)
            c = (20, 16, 12, int(rng.uniform(120, 220))) if rng.random() < 0.7 else (245, 240, 225, int(rng.uniform(90, 180)))
            dr.ellipse([x - r, y - r * rng.uniform(0.6, 1.4), x + r, y + r], fill=c)
        if rng.random() < 0.35:  # hair
            x, y = rng.uniform(0, AW), rng.uniform(0, AH)
            pts = [(x, y)]
            for _ in range(6):
                x, y = x + rng.uniform(-8, 8), y + rng.uniform(2, 9)
                pts.append((x, y))
            dr.line(pts, fill=(25, 20, 15, 200), width=1)
        base = np.random.default_rng(7)
        sx = base.uniform(0, AW, 3)
        for j in range(3):  # scratches wander slowly but keep a periodic path
            if rng.random() < 0.75:
                x = sx[j] + 14 * math.sin(2 * math.pi * f / n * (j + 1)) + rng.uniform(-1.5, 1.5)
                y0 = rng.uniform(-50, AH * 0.4)
                dr.line([(x, y0), (x + rng.uniform(-3, 3), y0 + rng.uniform(AH * 0.4, AH))],
                        fill=(235, 230, 215, int(rng.uniform(60, 140))), width=1)
        a = np.asarray(im).astype(np.float32) / 255
        flick = rng.uniform(0.0, 0.05)  # light flicker veil
        A = a[..., 3] + flick * (1 - a[..., 3])
        C = a[..., :3] * a[..., 3:4] + np.array([1.0, 0.96, 0.88], np.float32) * flick * (1 - a[..., 3:4])
        yield C, A


def _encode_anim(frames, n: int, dst: Path, mid: int) -> Any:
    """Pipe RGBA frames to ffmpeg (VP9 + alpha). Returns the middle frame (PIL RGBA)."""
    from PIL import Image
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-hide_banner", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{AW}x{AH}",
         "-r", str(FPS), "-i", "-", "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", "34",
         "-deadline", "good", "-cpu-used", "4", "-row-mt", "1", "-auto-alt-ref", "0", "-an", str(dst)],
        stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    keep = None
    try:
        for i, (C, A) in enumerate(frames):
            rgb = np.where(A[..., None] > 1e-4, C / np.maximum(A[..., None], 1e-4), 0)
            rgba = np.concatenate([np.clip(rgb, 0, 1), np.clip(A, 0, 1)[..., None]], -1)
            buf = (rgba * 255 + 0.5).astype(np.uint8)
            if i == mid:
                keep = Image.fromarray(buf, "RGBA")
            proc.stdin.write(buf.tobytes())
        proc.stdin.close()
    except BrokenPipeError:
        pass
    err = proc.stderr.read().decode("utf-8", "replace")
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg vp9 failed: {err[-400:]}")
    return keep


ANIMS = [  # id, name, tags, generator, seconds
    ("dust_scratches", "Old film dust · ធូលីខ្សែភាពយន្តចាស់", ["vintage", "old", "memory", "film"], _frames_dust, 3),
    ("snow", "Falling snow · ព្រិលធ្លាក់", ["calm", "winter", "nature", "festive"], _frames_snow, 4),
    ("bokeh", "Bokeh lights · ពន្លឺព្រិល", ["dream", "romantic", "night", "calm", "festive"], _frames_bokeh, 4),
    ("gold_sparkles", "Gold sparkles · ផ្កាយមាស", ["festive", "happy", "golden", "celebration"], _frames_sparkles, 3),
]


# ---- mogrt (motion graphic templates)
def _mogrts() -> list[dict[str, Any]]:
    BAT, KAN, MUOL = "Khmer OS Battambang", "Kantumruy Pro", "Khmer OS Muol Light"

    def clip(layer, start, dur, text, props, xr, yr, kfr=None, ease=True):
        c = {"layer": layer, "start": start, "dur": dur, "text": text, "props": props, "xr": xr, "yr": yr,
             "sizer": round(float(props.get("size", 64)) / 1080, 4)}
        if kfr:
            c["kfr"] = kfr
            c["kfEase"] = ease
        return c

    return [
        {"id": "mg_lower_third", "kind": "mogrt", "name": "Lower third · ឈ្មោះ និងតួនាទី", "dur": 5,
         "tags": ["news", "interview", "calm", "corporate"],
         "fields": [{"key": "name", "label": "ឈ្មោះ", "default": "សុខ ដារ៉ា"},
                    {"key": "role", "label": "តួនាទី", "default": "អ្នកយកព័ត៌មាន"}],
         "clips": [clip(1, 0, 5, "{{name}}", {"font": KAN, "size": 60, "bold": True, "color": "#ffffff", "box": True,
                                               "boxColor": "#1f5fd6", "boxOpacity": 0.95, "boxPad": 18, "fadeOut": 0.4}, 0.24, 0.80,
                        {"x": [[0, -0.25], [0.45, 0.24]], "opacity": [[0, 0], [0.2, 1]]}),
                   clip(0, 0.15, 4.85, "{{role}}", {"font": BAT, "size": 38, "color": "#1b1b1b", "box": True,
                                                     "boxColor": "#ffffff", "boxOpacity": 0.95, "boxPad": 12, "fadeOut": 0.4}, 0.22, 0.885,
                        {"x": [[0, -0.25], [0.5, 0.22]], "opacity": [[0, 0], [0.2, 1]]})]},
        {"id": "mg_title_pop", "kind": "mogrt", "name": "Big title pop · ចំណងជើងធំ", "dur": 4,
         "tags": ["energetic", "happy", "title", "festive"],
         "fields": [{"key": "title", "label": "ចំណងជើង", "default": "ចំណងជើងធំ"}],
         "clips": [clip(0, 0, 4, "{{title}}", {"font": KAN, "size": 120, "bold": True, "color": "#ffffff", "outline": 6,
                                                "outlineColor": "#000000", "shadow": True, "fadeOut": 0.3}, 0.5, 0.5,
                        {"scale": [[0, 0.2], [0.25, 1.15], [0.4, 1.0]], "opacity": [[0, 0], [0.12, 1]]})]},
        {"id": "mg_chapter", "kind": "mogrt", "name": "Chapter number · ជំពូក", "dur": 4,
         "tags": ["chapter", "calm", "documentary", "news"],
         "fields": [{"key": "num", "label": "លេខ", "default": "01"},
                    {"key": "title", "label": "ចំណងជើង", "default": "ការចាប់ផ្ដើម"}],
         "clips": [clip(1, 0, 4, "{{num}}", {"font": KAN, "size": 180, "bold": True, "color": "#ffd34d", "shadow": True,
                                              "fadeOut": 0.4}, 0.5, 0.40,
                        {"scale": [[0, 0.6], [0.3, 1.05], [0.45, 1.0]], "opacity": [[0, 0], [0.2, 1]]}),
                   clip(0, 0.25, 3.75, "{{title}}", {"font": BAT, "size": 64, "color": "#ffffff", "shadow": True,
                                                      "fadeOut": 0.4}, 0.5, 0.6,
                        {"y": [[0, 0.68], [0.45, 0.6]], "opacity": [[0, 0], [0.35, 1]]})]},
        {"id": "mg_subscribe", "kind": "mogrt", "name": "Subscribe · ចុចតាមដាន", "dur": 5,
         "tags": ["energetic", "cta", "social", "happy"],
         "fields": [{"key": "cta", "label": "ពាក្យ", "default": "ចុច Subscribe"},
                    {"key": "channel", "label": "ឆាណែល", "default": "កុំភ្លេចចុចកណ្ដឹង"}],
         "clips": [clip(1, 0, 5, "{{cta}}", {"font": KAN, "size": 72, "bold": True, "color": "#ffffff", "box": True,
                                              "boxColor": "#e5302f", "boxOpacity": 1, "boxPad": 22, "fadeOut": 0.3}, 0.5, 0.78,
                        {"scale": [[0, 0.3], [0.2, 1.2], [0.32, 0.95], [0.42, 1.0], [2.5, 1.0], [2.6, 1.08], [2.7, 1.0]],
                         "opacity": [[0, 0], [0.1, 1]]}),
                   clip(0, 0.3, 4.7, "{{channel}}", {"font": BAT, "size": 40, "color": "#ffffff", "outline": 3,
                                                      "outlineColor": "#000000", "fadeOut": 0.3}, 0.5, 0.88,
                        {"opacity": [[0, 0], [0.3, 1]], "y": [[0, 0.91], [0.3, 0.88]]})]},
        {"id": "mg_quote", "kind": "mogrt", "name": "Quote card · សម្រង់សម្ដី", "dur": 6,
         "tags": ["calm", "inspiring", "quote", "sad"],
         "fields": [{"key": "quote", "label": "សម្រង់", "default": "ការអប់រំ គឺជាគន្លឹះនៃអនាគត"},
                    {"key": "author", "label": "អ្នកនិយាយ", "default": "— អ្នកប្រាជ្ញខ្មែរ"}],
         "clips": [clip(2, 0, 6, "“", {"font": "Arial", "size": 220, "bold": True, "color": "#ffd34d", "opacity": 0.85,
                                        "fadeIn": 0.5, "fadeOut": 0.6}, 0.5, 0.28),
                   clip(1, 0.2, 5.8, "{{quote}}", {"font": BAT, "size": 62, "color": "#ffffff", "box": True, "boxColor": "#000000",
                                                    "boxOpacity": 0.55, "boxPad": 28, "fadeIn": 0.6, "fadeOut": 0.6}, 0.5, 0.5,
                        {"scale": [[0, 0.96], [5.8, 1.02]]}, ease=False),
                   clip(0, 0.8, 5.2, "{{author}}", {"font": BAT, "size": 40, "color": "#ffd34d", "fadeIn": 0.6,
                                                     "fadeOut": 0.6}, 0.5, 0.66)]},
        {"id": "mg_khmer_new_year", "kind": "mogrt", "name": "Khmer New Year · ចូលឆ្នាំខ្មែរ", "dur": 6,
         "tags": ["festive", "happy", "khmer", "celebration", "golden"],
         "fields": [{"key": "line1", "label": "ជួរទី១", "default": "រីករាយបុណ្យចូលឆ្នាំថ្មី"},
                    {"key": "line2", "label": "ជួរទី២", "default": "ប្រពៃណីជាតិខ្មែរ"},
                    {"key": "wish", "label": "ពរជ័យ", "default": "សូមជូនពរ សុខភាពល្អ សំណាងល្អ"}],
         "clips": [clip(2, 0, 6, "{{line1}}", {"font": MUOL, "size": 92, "color": "#ffd34d", "outline": 5,
                                                "outlineColor": "#7a1010", "shadow": True, "fadeOut": 0.6}, 0.5, 0.36,
                        {"scale": [[0, 0.7], [0.5, 1.05], [0.7, 1.0]], "opacity": [[0, 0], [0.35, 1]]}),
                   clip(1, 0.4, 5.6, "{{line2}}", {"font": MUOL, "size": 70, "color": "#ffe9a8", "outline": 4,
                                                    "outlineColor": "#7a1010", "shadow": True, "fadeOut": 0.6}, 0.5, 0.52,
                        {"opacity": [[0, 0], [0.5, 1]], "y": [[0, 0.56], [0.5, 0.52]]}),
                   clip(0, 1.0, 5.0, "{{wish}}", {"font": BAT, "size": 46, "color": "#ffffff", "box": True, "boxColor": "#7a1010",
                                                   "boxOpacity": 0.8, "boxPad": 14, "fadeIn": 0.5, "fadeOut": 0.6}, 0.5, 0.70)]},
        {"id": "mg_news_ticker", "kind": "mogrt", "name": "News ticker · ព័ត៌មានរត់", "dur": 12,
         "tags": ["news", "info", "corporate"],
         "fields": [{"key": "label", "label": "ស្លាក", "default": "ព័ត៌មានថ្មី"},
                    {"key": "text", "label": "អត្ថបទរត់", "default": "ព័ត៌មានចុងក្រោយ៖ សូមតាមដានព័ត៌មានថ្មីៗ ជារៀងរាល់ថ្ងៃ • ចុច Subscribe ដើម្បីទទួលបានព័ត៌មានមុនគេ"}],
         "clips": [clip(1, 0, 12, "{{label}}", {"font": KAN, "size": 44, "bold": True, "color": "#ffffff", "box": True,
                                                 "boxColor": "#d71920", "boxOpacity": 1, "boxPad": 14, "fadeIn": 0.3, "fadeOut": 0.3}, 0.09, 0.93),
                   clip(0, 0, 12, "{{text}}", {"font": BAT, "size": 40, "color": "#ffffff", "box": True, "boxColor": "#0d1b3d",
                                                "boxOpacity": 0.92, "boxPad": 14, "fadeIn": 0.3, "fadeOut": 0.3}, 1.4, 0.93,
                        {"x": [[0, 1.4], [12, -0.6]]}, ease=False)]},
        {"id": "mg_end_card", "kind": "mogrt", "name": "End card · សូមអរគុណ", "dur": 5,
         "tags": ["ending", "calm", "happy", "thanks"],
         "fields": [{"key": "thanks", "label": "អរគុណ", "default": "សូមអរគុណ"},
                    {"key": "sub", "label": "បន្ទាត់ក្រោម", "default": "សម្រាប់ការទស្សនា"}],
         "clips": [clip(1, 0, 5, "{{thanks}}", {"font": MUOL, "size": 120, "color": "#ffd34d", "shadow": True,
                                                 "fadeOut": 0.8}, 0.5, 0.45,
                        {"scale": [[0, 1.15], [1.2, 1.0]], "opacity": [[0, 0], [0.6, 1]]}),
                   clip(0, 0.6, 4.4, "{{sub}}", {"font": BAT, "size": 52, "color": "#ffffff", "fadeIn": 0.6, "fadeOut": 0.8}, 0.5, 0.62)]},
    ]


def _ass_color(hexs: str, alpha: float = 1.0) -> str:
    h = (hexs or "#ffffff").lstrip("#")
    if len(h) != 6:
        h = "ffffff"
    a = int(round((1 - max(0.0, min(1.0, alpha))) * 255))
    return f"&H{a:02X}{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def mogrt_thumb(item: dict[str, Any], dst: Path, work: Path) -> None:
    """Render the template's final state with libass (ffmpeg), so Khmer text is shaped correctly."""
    W, H, k = 640, 360, 360 / 1080
    vals = {f["key"]: f["default"] for f in item.get("fields", [])}
    lines = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "", "[V4+ Styles]",
             "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
             "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
             "MarginR, MarginV, Encoding",
             "Style: Plain,Arial,40,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1",
             "Style: Box,Arial,40,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,3,0,0,5,0,0,0,1",
             "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    for c in sorted(item["clips"], key=lambda c: c["layer"]):
        p = c["props"]
        kfr = c.get("kfr") or {}
        tmid = min(c["dur"] * 0.35, 2.0)  # sample the clip after its intro
        def at(key, default):
            pts = kfr.get(key)
            if not pts:
                return default
            if tmid <= pts[0][0]:
                return pts[0][1]
            for (t0, v0), (t1, v1) in zip(pts, pts[1:]):
                if t0 <= tmid <= t1:
                    return v0 + (v1 - v0) * (tmid - t0) / max(t1 - t0, 1e-6)
            return pts[-1][1]
        x, y, sc = at("x", c["xr"]) * W, at("y", c["yr"]) * H, at("scale", 1.0)
        text = re.sub(r"\{\{(\w+)\}\}", lambda m: vals.get(m.group(1), ""), c["text"]).replace("\n", "\\N")
        box = bool(p.get("box"))
        tags = [f"\\an5\\pos({x:.1f},{y:.1f})\\fn{p.get('font', 'Kantumruy Pro')}\\fs{p.get('size', 64) * k * sc:.1f}",
                "\\b1" if p.get("bold") else "\\b0", f"\\c{_ass_color(p.get('color', '#ffffff'))}"]
        if box:
            tags.append(f"\\3c{_ass_color(p.get('boxColor', '#000000'), float(p.get('boxOpacity', 0.6)))}\\bord{p.get('boxPad', 16) * k:.1f}")
        else:
            tags.append(f"\\3c{_ass_color(p.get('outlineColor', '#000000'))}\\bord{float(p.get('outline', 0)) * k:.1f}")
        tags.append("\\shad2" if p.get("shadow") else "\\shad0")
        if p.get("opacity") is not None:
            tags.append(f"\\1a&H{int((1 - float(p['opacity'])) * 255):02X}&")
        lines.append(f"Dialogue: {c['layer']},0:00:00.00,0:00:05.00,{'Box' if box else 'Plain'},,0,0,0,,{{{''.join(tags)}}}{text}")
    ass = work / "t.ass"
    ass.write_text("\n".join(lines) + "\n", encoding="utf-8")
    out = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-v", "error", "-f", "lavfi", "-i",
                          f"color=c=0x1d2433:s={W}x{H}:d=1", "-vf", "subtitles=t.ass,scale=320:180", "-frames:v", "1",
                          str(dst.resolve())], cwd=str(work), capture_output=True, text=True, encoding="utf-8", errors="replace")
    if out.returncode != 0:
        raise RuntimeError(out.stderr[-300:])


def _effects(stills: dict[str, Any]) -> list[dict[str, Any]]:
    names = {"zoomin": ("ពង្រីកយឺតៗ · Zoom in", ["calm", "cinematic", "news"]),
             "zoomout": ("បង្រួមយឺតៗ · Zoom out", ["calm", "ending", "sad"]),
             "panleft": ("រំកិលទៅឆ្វេង · Pan left", ["calm", "travel", "nature"]),
             "panright": ("រំកិលទៅស្តាំ · Pan right", ["calm", "travel", "nature"]),
             "drift": ("រសាត់ថ្នមៗ · Drift", ["calm", "dream", "memory"]),
             "punch": ("ពង្រីកភ្លាម · Punch zoom", ["energetic", "happy", "festive"]),
             "bounce": ("លោត · Bounce", ["energetic", "happy", "fun"]),
             "shake": ("ញ័រ · Shake", ["energetic", "action", "fun"]),
             "slam": ("បុកខ្លាំង · Slam", ["energetic", "action", "dramatic"])}
    out = [{"id": f"fx_{m}", "kind": "effect", "name": n, "tags": t, "effect": {"motion": m}} for m, (n, t) in names.items()]
    out += [
        {"id": "look_cinematic", "kind": "effect", "name": "Cinematic · ភាពយន្ត", "tags": ["cinematic", "dramatic", "travel"],
         "effect": {"lut": "lut_teal_orange", "overlay": "ov_letterbox", "fx": {"vignette": 0.35}, "motion": "drift"}},
        {"id": "look_memory", "kind": "effect", "name": "Memory · អនុស្សាវរីយ៍", "tags": ["memory", "warm", "calm", "happy"],
         "effect": {"lut": "lut_warm_film", "overlay": "ov_leak_warm", "fadeIn": 0.6, "transition": "dissolve"}},
        {"id": "look_news", "kind": "effect", "name": "News · ព័ត៌មាន", "tags": ["news", "info", "calm"],
         "effect": {"motion": "zoomin", "transition": "dissolve", "fx": {"contrast": 1.05}}},
        {"id": "look_party", "kind": "effect", "name": "Party · បុណ្យ", "tags": ["festive", "energetic", "happy"],
         "effect": {"motion": "punch", "overlay": "ov_confetti", "fx": {"saturate": 1.2}}},
        {"id": "look_old_film", "kind": "effect", "name": "Old film · ខ្សែភាពយន្តចាស់", "tags": ["vintage", "memory", "old"],
         "effect": {"lut": "lut_vintage", "overlay": "ov_dust_scratches", "fx": {"vignette": 0.4}}},
        {"id": "look_dream", "kind": "effect", "name": "Dream · សុបិន", "tags": ["dream", "romantic", "calm"],
         "effect": {"lut": "lut_faded_matte", "overlay": "ov_bokeh", "motion": "drift", "fadeIn": 0.8}},
        {"id": "look_khmer_gold", "kind": "effect", "name": "Khmer Gold · មាសខ្មែរ", "tags": ["festive", "golden", "happy", "khmer"],
         "effect": {"lut": "lut_khmer_gold", "overlay": "ov_gold_sparkles", "motion": "zoomin"}},
        {"id": "look_winter", "kind": "effect", "name": "Winter · រដូវរងា", "tags": ["calm", "winter", "sad", "cool"],
         "effect": {"lut": "lut_cool_blue", "overlay": "ov_snow", "motion": "drift"}},
        {"id": "look_drama", "kind": "effect", "name": "Drama · សោកសៅ", "tags": ["sad", "dramatic"],
         "effect": {"lut": "lut_bw_contrast", "overlay": "ov_vignette", "motion": "zoomin", "fadeIn": 0.5, "fadeOut": 0.5}},
    ]
    return out


def _arrow_thumb(base: np.ndarray, motion: str, dst: Path) -> None:
    from PIL import Image, ImageDraw
    im = Image.fromarray((base * 255).astype(np.uint8), "RGB").convert("RGBA")
    ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
    dr = ImageDraw.Draw(ov)
    w, h = im.size
    cx, cy = w / 2, h / 2
    col, lw = (255, 255, 255, 235), 5

    def arrow(x0, y0, x1, y1):
        dr.line([(x0, y0), (x1, y1)], fill=col, width=lw)
        a = math.atan2(y1 - y0, x1 - x0)
        for s in (2.5, -2.5):
            dr.line([(x1, y1), (x1 - 16 * math.cos(a + s / 3), y1 - 16 * math.sin(a + s / 3))], fill=col, width=lw)

    if motion in ("zoomin", "punch", "slam"):
        for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            arrow(cx + dx * 30, cy + dy * 18, cx + dx * 80, cy + dy * 50)
        if motion != "zoomin":
            dr.rectangle([cx - 30, cy - 18, cx + 30, cy + 18], outline=(255, 214, 10, 255), width=4)
    elif motion == "zoomout":
        for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            arrow(cx + dx * 90, cy + dy * 56, cx + dx * 35, cy + dy * 22)
    elif motion in ("panleft", "panright"):
        s = -1 if motion == "panleft" else 1
        arrow(cx - s * 70, cy, cx + s * 70, cy)
    elif motion == "drift":
        arrow(cx - 70, cy + 25, cx + 70, cy - 10)
    elif motion == "bounce":
        dr.arc([cx - 60, cy - 50, cx + 60, cy + 50], 200, 340, fill=col, width=lw)
        arrow(cx + 50, cy - 30, cx + 60, cy + 10)
    elif motion == "shake":
        pts = [(cx - 80 + i * 20, cy + (14 if i % 2 else -14)) for i in range(9)]
        dr.line(pts, fill=col, width=lw)
    im.alpha_composite(ov)
    im.convert("RGB").save(dst, quality=85)


def build_starter(dst: Path, log: Callable[[str], None] | None = None) -> dict[str, Any]:
    """Generate the builtin pack into dst (complete folder, pack.json written last)."""
    from PIL import Image
    t0 = time.time()
    W, H = 1920, 1080
    (dst / "overlays").mkdir(parents=True, exist_ok=True)
    (dst / "luts").mkdir(exist_ok=True)
    (dst / "thumbs").mkdir(exist_ok=True)
    items: list[dict[str, Any]] = []
    stills: dict[str, Any] = {}  # item id -> RGBA PIL (for effect thumbnails)

    def say(m):
        if log:
            log(m)

    for oid, name, tags, fn in [
        ("leak_warm", "Light leak warm · ពន្លឺកក់ក្តៅ", ["warm", "memory", "happy", "dream"], lambda: _ov_leak(W, H, True)),
        ("leak_pink", "Light leak pink · ពន្លឺផ្កាឈូក", ["romantic", "dream", "happy"], lambda: _ov_leak(W, H, False)),
        ("vignette", "Soft vignette · គែមងងឹត", ["cinematic", "calm", "sad", "dramatic"], lambda: _ov_vignette(W, H)),
        ("letterbox", "Cinema bars 2.39:1 · របារភាពយន្ត", ["cinematic", "dramatic"], lambda: _ov_letterbox(W, H)),
        ("gold_frame", "Gold frame · ស៊ុមមាស", ["festive", "golden", "elegant", "khmer"], lambda: _ov_gold_frame(W, H)),
        ("confetti", "Confetti · ក្រដាសពណ៌", ["festive", "happy", "energetic", "celebration"], lambda: _ov_confetti(W, H)),
    ]:
        im = fn()
        im.save(dst / "overlays" / f"{oid}.png", optimize=False, compress_level=6)
        _thumb_rgba(im, dst / "thumbs" / f"ov_{oid}.jpg")
        stills[f"ov_{oid}"] = im.resize((TW, TH), Image.LANCZOS)
        items.append({"id": f"ov_{oid}", "kind": "overlay", "name": name, "tags": tags, "file": f"overlays/{oid}.png",
                      "blend": "normal", "alpha": False, "duration": 0, "thumb": f"thumbs/ov_{oid}.jpg"})
    say(f"stills {time.time() - t0:.1f}s")
    for aid, name, tags, gen, secs in ANIMS:
        n = secs * FPS
        f = dst / "overlays" / f"{aid}.webm"
        mid = _encode_anim(gen(n), n, f, n // 2)
        _thumb_rgba(mid, dst / "thumbs" / f"ov_{aid}.jpg")
        stills[f"ov_{aid}"] = mid.resize((TW, TH), Image.LANCZOS)
        items.append({"id": f"ov_{aid}", "kind": "overlay", "name": name, "tags": tags, "file": f"overlays/{aid}.webm",
                      "blend": "normal", "alpha": True, "duration": float(secs), "loop": True, "thumb": f"thumbs/ov_{aid}.jpg"})
        say(f"anim {aid} {time.time() - t0:.1f}s")
    base = sample_image()
    lut_fn = {}
    for lid, name, tags, fn in LUTS:
        write_cube(fn, dst / "luts" / f"{lid}.cube", name.split(" · ")[0])
        Image.fromarray((_c(fn(base)) * 255).astype(np.uint8), "RGB").save(dst / "thumbs" / f"lut_{lid}.jpg", quality=88)
        lut_fn[f"lut_{lid}"] = fn
        items.append({"id": f"lut_{lid}", "kind": "lut", "name": name, "tags": tags, "file": f"luts/{lid}.cube",
                      "thumb": f"thumbs/lut_{lid}.jpg"})
    Image.fromarray((base * 255).astype(np.uint8), "RGB").save(dst / "thumbs" / "sample.jpg", quality=88)
    say(f"luts {time.time() - t0:.1f}s")
    for e in _effects(stills):
        eff = e["effect"]
        th = dst / "thumbs" / f"{e['id']}.jpg"
        img = _c(lut_fn[eff["lut"]](base)) if eff.get("lut") in lut_fn else base.copy()
        if "lut" not in eff and "motion" in eff and "overlay" not in eff:
            _arrow_thumb(img, eff["motion"], th)
        else:
            im = Image.fromarray((img * 255).astype(np.uint8), "RGB").convert("RGBA")
            if eff.get("overlay") in stills:
                im.alpha_composite(stills[eff["overlay"]])
            im.convert("RGB").save(th, quality=85)
        e["thumb"] = f"thumbs/{e['id']}.jpg"
        items.append(e)
    say(f"effects {time.time() - t0:.1f}s")
    with tempfile.TemporaryDirectory() as td:
        for m in _mogrts():
            th = dst / "thumbs" / f"{m['id']}.jpg"
            try:
                mogrt_thumb(m, th, Path(td))
                m["thumb"] = f"thumbs/{m['id']}.jpg"
            except Exception as exc:  # thumbnail is optional
                say(f"mogrt thumb {m['id']} failed: {exc}")
            items.append(m)
    say(f"mogrt {time.time() - t0:.1f}s")
    pack = {"id": "starter", "name": "Khmer Studio Starter", "version": STARTER_VERSION, "author": "Khmer Video Studio",
            "license": "CC0-1.0", "credit": "", "source": "builtin",
            "desc": "Overlays, LUTs, effects and motion-graphic templates generated on this computer (CC0).", "items": items}
    clean, warn = validate_pack(pack, dst)
    clean.update(source="builtin", desc=pack["desc"])
    if warn:
        say(f"warnings: {warn}")
    # keep extra flags the validator does not know (loop)
    extra = {it["id"]: it for it in items}
    for it in clean["items"]:
        if extra.get(it["id"], {}).get("loop"):
            it["loop"] = True
    _write_json(dst / "pack.json", clean)
    say(f"done {time.time() - t0:.1f}s")
    return clean


def ensure_starter(force: bool = False) -> None:
    d = PACKS_DIR / "starter"
    with _lock:
        if not force and (d / "pack.json").is_file():
            try:
                if json.loads((d / "pack.json").read_text(encoding="utf-8")).get("version") == STARTER_VERSION:
                    return
            except Exception:
                pass
        PACKS_DIR.mkdir(parents=True, exist_ok=True)
        tmp = PACKS_DIR / ".starter_build"
        if tmp.exists():
            shutil.rmtree(tmp)
        build_starter(tmp, log=lambda m: print(f"[packs] starter: {m}"))
        if d.exists():
            shutil.rmtree(d)
        tmp.rename(d)


# ================================================================== free catalog (Wikimedia Commons)
UA = "KhmerVideoStudio/1.0 (local video editor)"
API = "https://commons.wikimedia.org/w/api.php"
CATALOG = [
    {"id": "cf_light_leaks", "name": "Light Leaks · ពន្លឺលេចធ្លាយ",
     "desc": "ពន្លឺលេចធ្លាយពិតៗ (film light leaks) — ប្រើ blend screen លើវីដេអូ", "tags": ["warm", "memory", "dream", "cinematic"],
     "files": ["File:Light Leaks 1 --FREE FOOTAGE--.webm", "File:Light Leaks 2 --FREE FOOTAGE--.webm",
               "File:Light Leaks 5 --FREE FOOTAGE--.webm", "File:Light Leaks 6 --FREE FOOTAGE--.webm",
               "File:Light Leaks 7 --FREE FOOTAGE--.webm"]},
    {"id": "cf_dust_smoke", "name": "Dust & Smoke · ធូលី និងផ្សែង",
     "desc": "ធូលីអណ្ដែត និងផ្សែង (particles / smoke on black)", "tags": ["dramatic", "mystery", "cinematic", "dark"],
     "files": ["File:Dust Particles 1 --FREE FOOTAGE--.webm", "File:Dust Particles 2 --FREE FOOTAGE--.webm",
               "File:Dust Particles 5 --FREE FOOTAGE--.webm", "File:Smoke 1 --FREE FOOTAGE--.webm",
               "File:Smoke 2 --FREE FOOTAGE--.webm", "File:Smoke 3 --FREE FOOTAGE--.webm", "File:Smoke 4 --FREE FOOTAGE--.webm"]},
    {"id": "cf_bokeh_lights", "name": "Bokeh & Lights · ពន្លឺព្រិល",
     "desc": "ពន្លឺព្រិលៗ និងពន្លឺពណ៌ (bokeh / colour light)", "tags": ["dream", "romantic", "night", "calm"],
     "files": ["File:Unsharp Lights 1 --FREE FOOTAGE--.webm", "File:Unsharp Lights 2 --FREE FOOTAGE--.webm",
               "File:Blue Light --FREE FOOTAGE--.webm", "File:Red Light --FREE FOOTAGE--.webm"]},
    {"id": "cf_weather_celebration", "name": "Weather & Celebration · អាកាសធាតុ និងបុណ្យ",
     "desc": "ព្រិលធ្លាក់ កាំជ្រួច និងផ្លេកបន្ទោរ", "tags": ["festive", "celebration", "winter", "dramatic"],
     "files": ["File:Beachfront B-Roll- Snow Falling (Free to Use HD Stock Video Special Effects).webm",
               "File:Beachfront B-Roll- Fireworks (Free to Use HD Stock Video Footage).webm",
               "File:Lightning in Slow Motion (Free to Use HD Stock Video Footage).webm"]},
]
ITEM_TAGS = [(r"light leak", ["warm", "memory", "dream"]), (r"dust", ["vintage", "dramatic", "mystery"]),
             (r"smoke", ["dramatic", "mystery", "dark"]), (r"unsharp|bokeh", ["dream", "romantic", "night"]),
             (r"blue", ["cool", "night", "calm"]), (r"red", ["warm", "dramatic", "romantic"]),
             (r"snow", ["winter", "calm", "festive"]), (r"firework", ["festive", "celebration", "happy", "night"]),
             (r"lightning", ["dramatic", "storm", "night"])]
MAX_SECONDS = 12.0
_net_last = [0.0]


def _open(url: str, timeout: int = 60, job: dict[str, Any] | None = None, headers: dict[str, str] | None = None):
    """Polite fetch: 1.5 s between requests, back off on 429/503."""
    for attempt in range(6):
        wait = 1.5 - (time.time() - _net_last[0])
        if wait > 0:
            time.sleep(wait)
        _net_last[0] = time.time()
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})}), timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503) or attempt == 5:
                raise
            ra = e.headers.get("Retry-After") if e.headers else None
            pause = float(ra) if ra and ra.isdigit() else 5 * 2 ** attempt
            prev = job.get("stage") if job is not None else None
            if job is not None:
                job["stage"] = f"Wikimedia ឱ្យរង់ចាំ {int(pause)}s..."
            end = time.time() + min(pause, 240)
            while time.time() < end:
                if job is not None and job.get("cancel"):
                    raise RuntimeError("cancelled")
                time.sleep(1)
            if job is not None:
                job["stage"] = prev
    raise RuntimeError("unreachable")


def _strip(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html or "")).strip()


def license_free(lic: str) -> bool:
    """CC0 / public domain / CC BY / CC BY-SA (any version). Not NC/ND/fair use/GFDL-only."""
    l = (lic or "").strip().lower()
    if not l:
        return False
    if re.search(r"\b(nc|nd)\b|non-?commercial|no ?deriv|fair use|gfdl|gpl", l):
        return False
    return bool(re.match(r"^(cc0|cc-zero|public domain|pd\b|pdm|cc[- ]?by(\b|-sa\b|[- ]\d))", l))


def fetch_catalog_meta(job: dict[str, Any] | None = None) -> dict[str, Any]:
    """One API call for every curated file -> {title: meta}; cached in resources/packs/.catalog_cache.json."""
    titles = [t for c in CATALOG for t in c["files"]]
    q = urllib.parse.urlencode({
        "action": "query", "format": "json", "prop": "videoinfo", "titles": "|".join(titles),
        "viprop": "url|size|mime|extmetadata|derivatives",
        "viextmetadatafilter": "LicenseShortName|Artist|ObjectName|LicenseUrl|UsageTerms"})
    with _open(f"{API}?{q}", 40, job) as r:
        data = json.loads(r.read().decode("utf-8"))
    norm = {n["to"]: n["from"] for n in (data.get("query") or {}).get("normalized", [])}
    out: dict[str, Any] = {}
    for p in (data.get("query") or {}).get("pages", {}).values():
        title = norm.get(p.get("title"), p.get("title"))
        if "missing" in p or not p.get("videoinfo"):
            out[title] = {"missing": True}
            continue
        vi = p["videoinfo"][0]
        meta = vi.get("extmetadata") or {}
        lic = _strip((meta.get("LicenseShortName") or {}).get("value", ""))
        out[title] = {
            "title": title, "page": vi.get("descriptionurl", ""), "url": vi.get("url", ""), "size": int(vi.get("size") or 0),
            "width": vi.get("width"), "height": vi.get("height"), "duration": float(vi.get("duration") or 0),
            "mime": vi.get("mime", ""), "license": lic, "license_url": (meta.get("LicenseUrl") or {}).get("value", ""),
            "artist": _strip((meta.get("Artist") or {}).get("value", ""))[:120],
            "derivatives": [{k: d.get(k) for k in ("src", "transcodekey", "width", "height", "bandwidth")}
                            for d in vi.get("derivatives") or []],
        }
    PACKS_DIR.mkdir(parents=True, exist_ok=True)
    _write_json(CATALOG_CACHE, {"time": time.time(), "files": out})
    return out


def catalog_meta(refresh: bool = False) -> dict[str, Any]:
    if not refresh:
        try:
            return json.loads(CATALOG_CACHE.read_text(encoding="utf-8"))["files"]
        except Exception:
            pass
    try:
        return fetch_catalog_meta()
    except Exception:
        return {}


def _part_bytes(m: dict[str, Any]) -> int:
    """Bytes to fetch so the first 12 s are surely inside (0 = whole file)."""
    size, dur = int(m.get("size") or 0), float(m.get("duration") or 0)
    if not size or not dur or dur <= MAX_SECONDS + 4:
        return 0
    return int(min(size, size * (MAX_SECONDS + 4) / dur * 1.4 + 400_000))


def _download(url: str, dst: Path, job: dict[str, Any], i: int, n: int, limit: int = 0) -> int:
    hdr = {"Range": f"bytes=0-{limit - 1}"} if limit else None
    got = 0
    with _open(url, 120, job, hdr) as r, dst.open("wb") as fh:
        total = int(r.headers.get("Content-Length") or 0)
        while True:
            if job.get("cancel"):
                raise RuntimeError("cancelled")
            chunk = r.read(256 * 1024)
            if not chunk:
                break
            fh.write(chunk)
            got += len(chunk)
            if limit and got >= limit:
                break
            if total:
                job["progress"] = round(0.05 + 0.9 * (i + 0.8 * min(1.0, got / total)) / n, 3)
    job["downloaded"] = job.get("downloaded", 0) + got
    return got


def _pick_source(m: dict[str, Any]) -> tuple[str, int]:
    """Prefer the original when it is ≤ 720p and small, else the 720p/480p VP9 transcode. -> (url, est. bytes)"""
    if m.get("url") and (m.get("height") or 9999) <= 720 and m.get("size", 0) <= 60e6:
        return m["url"], m["size"]
    best = None
    for d in m.get("derivatives") or []:
        key = d.get("transcodekey") or ""
        if key.endswith(".webm") and "vp9" in key and (d.get("height") or 9999) <= 720:
            if best is None or (d.get("height") or 0) > (best.get("height") or 0):
                best = d
    if best:
        return best["src"], int((best.get("bandwidth") or 500000) * max(m.get("duration") or 60, 1) / 8)
    return m.get("url", ""), m.get("size", 0)


def nice_name(short: str) -> str:
    n = re.sub(r"--\s*free footage\s*--|\(free to use[^)]*\)|^beachfront b-roll-?", "", short, flags=re.I)
    return re.sub(r"\s+", " ", n).strip(" -")[:60] or short[:60]


def video_thumb(src: Path, dst: Path, dur: float) -> None:
    """320x180 JPG of the brightest of a few frames (footage on black often starts dark)."""
    from PIL import Image
    best, best_v = None, -1.0
    for t in np.linspace(0.5, max(0.6, dur - 0.5), 6):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(src), "-frames:v", "1", "-vf",
                              "scale=320:180:force_original_aspect_ratio=decrease,pad=320:180:(ow-iw)/2:(oh-ih)/2",
                              "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        if len(raw) != 320 * 180 * 3:
            continue
        a = np.frombuffer(raw, np.uint8).reshape(180, 320, 3)
        v = float(a.mean())
        if v > best_v:
            best, best_v = a, v
    if best is None:
        raise RuntimeError("thumbnail failed")
    Image.fromarray(best, "RGB").save(dst, quality=85)


def _credit(m: dict[str, Any]) -> str:
    return f"{m['title'].split(':', 1)[-1].rsplit('.', 1)[0]} — {m.get('artist') or 'unknown'} — {m['license']} — {m['page']}"


def catalog_list() -> list[dict[str, Any]]:
    meta = catalog_meta()
    out = []
    for c in CATALOG:
        ok, skipped, size, dl = [], [], 0.0, 0.0
        for t in c["files"]:
            m = meta.get(t)
            if not m:
                ok.append(t)  # unknown yet (offline): assume ok, checked at install
                size += 1.2e6
                continue
            if m.get("missing") or not license_free(m.get("license", "")):
                skipped.append({"title": t, "license": (m or {}).get("license", "missing")})
                continue
            ok.append(t)
            # after trimming to 12 s the kept file is a fraction of the source
            url, est = _pick_source(m)
            size += est * min(1.0, MAX_SECONDS / max(m.get("duration") or MAX_SECONDS, 1))
            dl += (_part_bytes(m) or est) if url == m.get("url") else est
        lics = sorted({meta[t]["license"] for t in ok if meta.get(t, {}).get("license")})
        out.append({"id": c["id"], "name": c["name"], "desc": c["desc"], "tags": c["tags"],
                    "license": ", ".join(lics) or "CC BY 3.0", "items": len(ok), "size_mb": round(size / 1e6, 1),
                    "download_mb": round((dl or size) / 1e6, 1),
                    "installed": (PACKS_DIR / c["id"] / "pack.json").is_file(), "skipped": skipped,
                    "source": "Wikimedia Commons"})
    return out


def install_catalog(cid: str, job: dict[str, Any]) -> dict[str, Any]:
    cat = next((c for c in CATALOG if c["id"] == cid), None)
    if not cat:
        raise PackError("Unknown catalog pack")
    job.update(stage="metadata", progress=0.02)
    meta = fetch_catalog_meta(job)
    tmp = PACKS_DIR / f".{cid}_install"
    if tmp.exists():
        shutil.rmtree(tmp)
    (tmp / "files").mkdir(parents=True)
    (tmp / "thumbs").mkdir()
    items, skipped, credits = [], [], []
    n = len(cat["files"])
    try:
        for i, title in enumerate(cat["files"]):
            if job.get("cancel"):
                raise RuntimeError("cancelled")
            m = meta.get(title) or {}
            if m.get("missing") or not m.get("url"):
                skipped.append({"title": title, "reason": "missing"})
                continue
            if not license_free(m.get("license", "")):
                skipped.append({"title": title, "reason": f"license {m.get('license')}"})
                continue
            short = m["title"].split(":", 1)[-1].rsplit(".", 1)[0]
            iid = sanitize_id(re.sub(r"--free footage--|\(.*?\)|beachfront b-roll-", "", short.lower()), f"item{i}")
            url, _ = _pick_source(m)
            job["stage"] = f"⬇ {i + 1}/{n} {short[:40]}"
            raw = tmp / f"_raw{i}{Path(urllib.parse.urlparse(url).path).suffix or '.webm'}"
            out = tmp / "files" / f"{iid}.webm"
            want = min(MAX_SECONDS, max((m.get("duration") or MAX_SECONDS) - 0.5, 1.0))
            part = _part_bytes(m) if url == m.get("url") else 0
            for attempt in (0, 1):  # first only the start of the file (HTTP Range), then the whole file
                rng = part if attempt == 0 else 0
                if attempt == 1 and not part:
                    break
                job["stage"] = f"⬇ {i + 1}/{n} {short[:40]}"
                _download(url, raw, job, i, n, rng)
                job["stage"] = f"✂ {i + 1}/{n} {short[:40]}"
                try:  # trim without re-encoding (VP8/VP9 stay as they are); drop audio
                    _ffmpeg(["-i", str(raw), "-t", str(MAX_SECONDS), "-map", "0:v:0", "-c:v", "copy", "-an", str(out)])
                except Exception:
                    _ffmpeg(["-i", str(raw), "-t", str(MAX_SECONDS), "-map", "0:v:0", "-c:v", "libvpx-vp9", "-b:v", "0",
                             "-crf", "33", "-deadline", "realtime", "-cpu-used", "8", "-vf", "scale=-2:'min(720,ih)'",
                             "-an", str(out)])
                if _probe_duration(out) >= want - 1.0:
                    break
            raw.unlink(missing_ok=True)
            dur = _probe_duration(out)
            th = tmp / "thumbs" / f"{iid}.jpg"
            video_thumb(out, th, dur)
            tags = sorted({t for pat, ts in ITEM_TAGS if re.search(pat, short, re.I) for t in ts}) or cat["tags"]
            credit = _credit(m)
            credits.append(credit)
            items.append({"id": iid, "kind": "overlay", "name": nice_name(short), "tags": tags, "file": f"files/{iid}.webm",
                          "blend": "screen", "alpha": False, "duration": dur, "license": m["license"], "credit": credit,
                          "page": m["page"], "thumb": f"thumbs/{iid}.jpg"})
            job["progress"] = round(0.05 + 0.9 * (i + 1) / n, 3)
        if not items:
            raise PackError("គ្មានឯកសារណាមួយទាញយកបាន")
        lics = sorted({it["license"] for it in items})
        pack = {"id": cid, "name": cat["name"], "version": "1.0", "author": "Wikimedia Commons contributors",
                "license": ", ".join(lics), "credit": "\n".join(credits), "source": "catalog", "desc": cat["desc"],
                "items": items}
        clean, warn = validate_pack(pack, tmp)
        clean.update(source="catalog", desc=cat["desc"])
        for it in clean["items"]:
            src = next(x for x in items if x["id"] == it["id"])
            it["page"] = src["page"]
        _write_json(tmp / "pack.json", clean)
        d = PACKS_DIR / cid
        if d.exists():
            shutil.rmtree(d)
        tmp.rename(d)
        return {"pack": _with_urls(clean), "skipped": skipped, "warnings": warn}
    finally:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)


# ================================================================== import / export
def _unique_id(pid: str) -> str:
    if not (PACKS_DIR / pid).exists() and pid != "starter":
        return pid
    n = 2
    while (PACKS_DIR / f"{pid}_{n}").exists():
        n += 1
    return f"{pid}_{n}"


def import_zip(zpath: Path) -> tuple[dict[str, Any], list[str]]:
    if zpath.stat().st_size > MAX_ZIP:
        raise PackError("ឯកសារធំពេក (> 500 MB)")
    try:
        zf = zipfile.ZipFile(zpath)
    except zipfile.BadZipFile:
        raise PackError("មិនមែនជា .zip ត្រឹមត្រូវ")
    warn: list[str] = []
    with zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        for i in zf.infolist():
            if safe_rel(i.filename) is None:
                raise PackError(f"Unsafe path in zip rejected: {i.filename}")
        if sum(i.file_size for i in infos) > MAX_ZIP:
            raise PackError("ទំហំក្រោយពន្លា ធំពេក (> 500 MB)")
        names = [safe_rel(i.filename) for i in infos]
        if "pack.json" in names:
            prefix = ""
        else:
            tops = {n.split("/")[0] for n in names if "/" in n}
            cands = [t for t in tops if f"{t}/pack.json" in names]
            if len(cands) != 1:
                raise PackError("រកមិនឃើញ pack.json (at root or in one top folder)")
            prefix = cands[0] + "/"
        try:
            data = json.loads(zf.read(prefix + "pack.json").decode("utf-8-sig"))
        except Exception:
            raise PackError("pack.json មិនត្រឹមត្រូវ")
        PACKS_DIR.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix=".import_", dir=PACKS_DIR))
        try:
            for info, rel in zip(infos, names):
                if not rel.startswith(prefix) or rel == prefix + "pack.json":
                    continue
                sub = rel[len(prefix):]
                if Path(sub).suffix.lower() not in ALLOWED_EXT:
                    warn.append(f"skipped file {sub} (extension not allowed)")
                    continue
                target = (tmp / sub).resolve()
                if tmp.resolve() not in target.parents:
                    raise PackError(f"Unsafe path in zip rejected: {info.filename}")
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
            pack, w2 = validate_pack(data, tmp)
            warn += w2
            if not pack["items"]:
                raise PackError("pack គ្មាន item ត្រឹមត្រូវ")
            pack["source"] = "import"
            pack["id"] = _unique_id(sanitize_id(pack["id"]))
            _write_json(tmp / "pack.json", pack)
            tmp.rename(PACKS_DIR / pack["id"])
        finally:
            if tmp.exists():
                shutil.rmtree(tmp, ignore_errors=True)
    return _with_urls(pack), warn


def _zip_folder(folder: Path, dst: Path) -> None:
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(folder.rglob("*")):
            if f.is_file():
                rel = f.relative_to(folder).as_posix()
                comp = zipfile.ZIP_STORED if f.suffix.lower() in {".webm", ".mp4", ".mov", ".jpg", ".jpeg", ".png", ".webp", ".gif"} else zipfile.ZIP_DEFLATED
                zf.write(f, rel, compress_type=comp)


def zip_installed(pack_id: str) -> Path:
    d = pack_dir(pack_id)
    if not (d / "pack.json").is_file():
        raise FileNotFoundError(pack_id)
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    out = EXPORT_DIR / f"{pack_id}.zip"
    _zip_folder(d, out)
    return out


def _resolve_src(rel: str, project: Path | None) -> Path | None:
    """An export item's file: '/packs/<id>/<path>' (installed pack) or a project-relative path."""
    rel = urllib.parse.unquote(str(rel or "")).replace("\\", "/")
    m = re.match(r"^/?packs/([a-z0-9_\-]+)/(.+)$", rel)
    if m:
        try:
            return pack_file(m.group(1), m.group(2))
        except Exception:
            return None
    if rel.startswith("/files/") and project is not None:
        rel = rel.split("/", 3)[-1] if rel.count("/") >= 3 else ""
    r = safe_rel(rel)
    if r is None or project is None:
        return None
    p = (project / r).resolve()
    if project.resolve() not in p.parents or not p.is_file():
        return None
    return p


def export_pack(body: dict[str, Any], project: Path | None) -> tuple[Path, list[str]]:
    """Build a pack zip from the given items; files are copied in. -> (zip path, warnings)"""
    warn: list[str] = []
    name = str(body.get("name") or "My pack")[:80]
    pid = sanitize_id(str(body.get("id") or name), "my_pack")
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    for old in EXPORT_DIR.glob("*.zip"):  # download links live one day
        if time.time() - old.stat().st_mtime > 86400:
            old.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(dir=EXPORT_DIR) as td:
        root = Path(td)
        items = []
        used: set[str] = set()
        for raw in body.get("items") or []:
            if not isinstance(raw, dict):
                continue
            it = dict(raw)
            for key, sub in (("file", "files"), ("thumb", "thumbs")):
                if not it.get(key):
                    continue
                src = _resolve_src(it[key], project)
                if src is None:
                    if key == "file":
                        warn.append(f"{it.get('id') or it.get('name')}: file '{it[key]}' not found")
                    it.pop(key, None)
                    continue
                if src.suffix.lower() not in ALLOWED_EXT:
                    warn.append(f"{it.get('id')}: extension {src.suffix} not allowed")
                    it.pop(key, None)
                    continue
                fn = safe_rel(re.sub(r"[^\w.\-]+", "_", src.name)) or f"f{len(used)}{src.suffix}"
                base, n = fn, 2
                while f"{sub}/{fn}" in used:
                    fn = f"{Path(base).stem}_{n}{Path(base).suffix}"
                    n += 1
                used.add(f"{sub}/{fn}")
                (root / sub).mkdir(exist_ok=True)
                shutil.copy2(src, root / sub / fn)
                it[key] = f"{sub}/{fn}"
            items.append(it)
        data = {"id": pid, "name": name, "version": str(body.get("version") or "1.0"),
                "author": str(body.get("author") or ""), "license": str(body.get("license") or ""),
                "credit": str(body.get("credit") or ""), "source": "import", "items": items}
        pack, w2 = validate_pack(data, root)
        warn += w2
        if not pack["items"]:
            raise PackError("គ្មាន item ត្រឹមត្រូវសម្រាប់ export")
        _write_json(root / "pack.json", pack)
        out = EXPORT_DIR / f"{pid}_{int(time.time())}.zip"
        _zip_folder(root, out)
    return out, warn


def export_file(name: str) -> Path:
    if not re.fullmatch(r"[a-z0-9_\-]+\.zip", name or ""):
        raise PackError("Bad name")
    p = EXPORT_DIR / name
    if not p.is_file():
        raise FileNotFoundError(name)
    return p
