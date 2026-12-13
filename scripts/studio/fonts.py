"""Installed fonts for captions, titles and thumbnails.

Every font family on this computer that has Unicode Khmer letters (ក U+1780 and the coeng ្ U+17D2) is listed,
plus common Latin fonts. Legacy Khmer fonts (Limon, ABC...) that put Khmer glyphs on Latin codes are left out:
they would show garbage with Unicode text.

The scan reads ~500 files (~3 s), so it is cached in resources/font_cache.json and only changed files are read again.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "resources" / "font_cache.json"
FONT_EXTS = {".ttf", ".otf", ".ttc"}
USER_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts"
DIRS = [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts", USER_DIR]
# Latin fonts worth offering next to the Khmer ones (only if installed)
LATIN = ["Arial", "Arial Black", "Impact", "Segoe UI", "Segoe UI Black", "Leelawadee UI", "Bahnschrift", "Calibri",
         "Georgia", "Verdana", "Tahoma", "Trebuchet MS", "Times New Roman", "Comic Sans MS", "Consolas", "Montserrat",
         "Poppins", "Roboto", "Oswald", "Bebas Neue", "Anton", "Lobster"]
# the old built-in list keeps its order at the top of the picker
PREFERRED = ["Kantumruy Pro", "Khmer OS Battambang", "Khmer OS Siemreap", "Khmer OS Content", "Khmer OS Muol Light",
             "Khmer OS Muol", "Khmer OS Muol Pali", "Khmer OS Bokor", "Khmer OS Fasthand", "Khmer OS Freehand",
             "Khmer OS Metal Chrieng", "Khmer OS"]
_lock = threading.Lock()
logging.getLogger("fontTools").setLevel(logging.ERROR)  # old fonts have odd timestamps


def _name(font, ids=(1,)) -> str:
    """English Windows name record (falls back to any platform)."""
    table = font["name"]
    for nid in ids:
        for rec in table.names:
            if rec.nameID == nid and rec.platformID == 3 and rec.langID in (0x409, 0):
                try:
                    return rec.toUnicode().strip()
                except Exception:
                    pass
        rec = table.getName(nid, 3, 1) or table.getName(nid, 1, 0)
        if rec:
            try:
                return rec.toUnicode().strip()
            except Exception:
                pass
    return ""


def _read(path: Path) -> dict[str, Any] | None:
    from fontTools.ttLib import TTFont
    try:
        f = TTFont(str(path), lazy=True, fontNumber=0)
    except Exception:
        return None
    try:
        family = _name(f, (1,))
        if not family:
            return None
        sub = _name(f, (2,)) or "Regular"
        cmap = f.getBestCmap() or {}
        khmer = 0x1780 in cmap and 0x17D2 in cmap
        upm = f["head"].unitsPerEm or 1000
        os2 = f["OS/2"] if "OS/2" in f else None
        ratio = (os2.usWinAscent + os2.usWinDescent) / upm if os2 else 1.0
        return {"family": family, "sub": sub, "khmer": khmer, "ratio": round(ratio, 4),
                "latin": 0x41 in cmap}
    except Exception:
        return None
    finally:
        try:
            f.close()
        except Exception:
            pass


def _files() -> list[Path]:
    out = []
    for d in DIRS:
        try:
            out += [p for p in d.iterdir() if p.suffix.lower() in FONT_EXTS]
        except OSError:
            pass
    return out


def scan() -> dict[str, dict[str, Any]]:
    """{family: {file, ratio, khmer, styles}} for Khmer fonts and common Latin fonts, Khmer first."""
    with _lock:
        try:
            cache = json.loads(CACHE.read_text(encoding="utf-8"))
        except Exception:
            cache = {}
        fresh, changed = {}, False
        for p in _files():
            try:
                st = p.stat()
            except OSError:
                continue
            key = str(p)
            sig = f"{st.st_size}:{int(st.st_mtime)}"
            hit = cache.get(key)
            if not hit or hit.get("sig") != sig:
                hit = {"sig": sig, "info": _read(p)}
                changed = True
            fresh[key] = hit
        if changed or len(fresh) != len(cache):
            try:
                CACHE.parent.mkdir(parents=True, exist_ok=True)
                CACHE.write_text(json.dumps(fresh, ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
    fams: dict[str, dict[str, Any]] = {}
    latin = {n.lower() for n in LATIN}
    for path, hit in fresh.items():
        info = hit.get("info")
        if not info or not (info["khmer"] or info["family"].lower() in latin):
            continue
        fam = fams.setdefault(info["family"], {"file": path, "ratio": info["ratio"], "khmer": info["khmer"],
                                               "styles": [], "_regular": False})
        fam["styles"].append(info["sub"])
        regular = info["sub"].lower() in ("regular", "normal", "book", "roman")
        if regular and not fam["_regular"]:
            fam.update(file=path, ratio=info["ratio"], _regular=True)
    order = {n: i for i, n in enumerate(PREFERRED)}
    keys = sorted(fams, key=lambda n: (not fams[n]["khmer"], order.get(n, len(order)), n.lower()))
    out = {}
    for n in keys:
        v = fams[n]
        v.pop("_regular", None)
        v["styles"] = sorted(set(v["styles"]))
        out[n] = v
    return out


# ------------------------------------------------------------------ free Google Khmer fonts (SIL Open Font License)
GOOGLE_KHMER = {  # family -> folder in github.com/google/fonts/ofl
    "Kantumruy Pro": "kantumruypro", "Battambang": "battambang", "Siemreap": "siemreap", "Hanuman": "hanuman",
    "Noto Sans Khmer": "notosanskhmer", "Noto Serif Khmer": "notoserifkhmer", "Nokora": "nokora",
    "Kdam Thmor Pro": "kdamthmorpro", "Koulen": "koulen", "Moul": "moul", "Moulpali": "moulpali", "Bayon": "bayon",
    "Angkor": "angkor", "Bokor": "bokor", "Chenla": "chenla", "Content": "content", "Dangrek": "dangrek",
    "Fasthand": "fasthand", "Freehand": "freehand", "Metal": "metal", "Odor Mean Chey": "odormeanchey",
    "Preahvihear": "preahvihear", "Suwannaphum": "suwannaphum", "Taprom": "taprom",
    "Konkhmer Sleokchher": "konkhmersleokchher",
}
GOOGLE_STYLE = {  # what each one looks like, for the picker
    "Kantumruy Pro": "សាមញ្ញ ទំនើប", "Battambang": "អត្ថបទ", "Siemreap": "អត្ថបទ ទន់", "Hanuman": "អត្ថបទ Serif",
    "Noto Sans Khmer": "សាមញ្ញ", "Noto Serif Khmer": "Serif", "Nokora": "សាមញ្ញ ស្អាត", "Kdam Thmor Pro": "ចំណងជើង ក្រាស់",
    "Koulen": "ចំណងជើង ក្រាស់", "Moul": "មូល ពិធី", "Moulpali": "មូល ស្ដើង", "Bayon": "ចំណងជើង", "Angkor": "ចំណងជើង",
    "Bokor": "បុរាណ", "Chenla": "បុរាណ", "Content": "អត្ថបទ", "Dangrek": "ចំណងជើង", "Fasthand": "សរសេរដៃ",
    "Freehand": "សរសេរដៃ", "Metal": "លម្អ", "Odor Mean Chey": "ចំណងជើង", "Preahvihear": "អត្ថបទ",
    "Suwannaphum": "អត្ថបទ Serif", "Taprom": "លម្អ", "Konkhmer Sleokchher": "ចំណងជើង ទំនើប",
}
UA = {"User-Agent": "KhmerVideoStudio/1.0 (font download)"}


def google_list(installed: dict[str, Any]) -> list[dict[str, Any]]:
    have = {n.lower() for n in installed}
    return [{"family": f, "style": GOOGLE_STYLE.get(f, ""), "installed": f.lower() in have} for f in GOOGLE_KHMER]


def _http(url: str, timeout: int = 60) -> bytes:
    import urllib.request
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def _register(path: Path, family: str) -> None:
    """Install for this Windows user only (no admin): registry entry + tell running apps."""
    try:
        import winreg
        key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows NT\CurrentVersion\Fonts")
        winreg.SetValueEx(key, f"{path.stem} (TrueType)", 0, winreg.REG_SZ, str(path))
        winreg.CloseKey(key)
    except Exception:
        pass
    try:
        import ctypes
        ctypes.windll.gdi32.AddFontResourceW(str(path))
        ctypes.windll.user32.PostMessageW(0xFFFF, 0x001D, 0, 0)  # HWND_BROADCAST, WM_FONTCHANGE
    except Exception:
        pass


def install_google(families: list[str], job: dict[str, Any] | None = None, target: Path | None = None,
                   register: bool = True) -> list[str]:
    """Download the .ttf files of these Google Khmer fonts and install them for this user. Returns installed families."""
    target = target or USER_DIR
    target.mkdir(parents=True, exist_ok=True)
    done = []
    fams = [f for f in families if f in GOOGLE_KHMER]
    for i, fam in enumerate(fams):
        if job is not None:
            job.update(progress=i / max(1, len(fams)), message=f"⬇ {fam} ({i + 1}/{len(fams)})")
        listing = json.loads(_http(f"https://api.github.com/repos/google/fonts/contents/ofl/{GOOGLE_KHMER[fam]}"))
        files = [x for x in listing if str(x.get("name", "")).lower().endswith(".ttf") and x.get("download_url")]
        for x in files:
            url = str(x["download_url"])
            if not url.startswith("https://raw.githubusercontent.com/google/fonts/"):
                continue
            name = Path(x["name"]).name
            dst = target / name
            if not dst.exists():
                data = _http(url)
                if not data[:4] in (b"\x00\x01\x00\x00", b"true", b"OTTO"):
                    raise RuntimeError(f"{name}: not a font file")
                tmp = dst.with_suffix(".part")
                tmp.write_bytes(data)
                tmp.replace(dst)
            if register:
                _register(dst, fam)
        if files:
            done.append(fam)
    if job is not None:
        job.update(progress=1.0, message=f"✅ {len(done)} font")
    return done


if __name__ == "__main__":
    import time
    t = time.time()
    r = scan()
    print(f"{len(r)} families ({sum(v['khmer'] for v in r.values())} Khmer) in {time.time() - t:.1f}s")
    for n, v in list(r.items())[:40]:
        print(f"  {'KM' if v['khmer'] else '  '} {n}  {v['ratio']}  {Path(v['file']).name}  {v['styles']}")
