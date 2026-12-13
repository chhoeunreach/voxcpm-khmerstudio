"""Free stock pictures for Text -> video: real photos from Wikimedia Commons, kept on this computer.

Only licences that allow use in any video are accepted (the same rule as the music library): CC0 / public domain
(no credit needed) and CC BY (credit line stored, shown in the export dialog and the publish text).
Share-alike, non-commercial and no-derivatives files are skipped, and so are maps, logos, diagrams, flags,
scans of documents and very small pictures.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import urllib.parse
from pathlib import Path
from typing import Any

import audiolib as AL  # polite Wikimedia fetch + licence rules

ROOT = Path(__file__).resolve().parents[2]
DIR = ROOT / "resources" / "stock_images"
INDEX = DIR / "index.json"
_lock = threading.Lock()

NOT_PHOTO = re.compile(
    r"\b(map|maps|aster|satellite|landsat|sentinel|logo|diagram|chart|graph|flag|coat of arms|emblem|seal|icon|symbol|scan|page|document|manuscript|"
    r"newspaper|stamp|banknote|coin|poster|cover|screenshot|plan|blueprint|svg|drawing|sketch|illustration|"
    r"locator|location|infographic|table|text|letter|signature|certificate|tomb ?stone|grave|rate|rates|statistics?|"
    r"plot|figure|fig|data|census|ration|catalogue|catalog|specimen|herbarium|engraving|lithograph|painting|"
    r"wellcome|national archives|library of congress|archive|archives|museum object|x-?ray|microscop\w*)\b", re.I)
_STOP = {"a", "an", "the", "of", "and", "or", "in", "on", "at", "with", "for", "to", "from", "by", "is", "are"}


def _load() -> dict[str, Any]:
    try:
        return json.loads(INDEX.read_text(encoding="utf-8"))
    except Exception:
        return {"items": {}}


def _save(d: dict[str, Any]) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = INDEX.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(INDEX)


# Wikidata licence items: CC0, CC BY 4.0 / 2.0 / 3.0 / 2.5, public domain
FREE_LICENSES = ("haswbstatement:P275=Q6938433|P275=Q20007257|P275=Q19125117|P275=Q14947546|P275=Q18810333"
                 "|P6216=Q19652")


def _words(s: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", (s or "").lower()) if w not in _STOP and len(w) > 1]


def search(query: str, limit: int = 12, width: int = 1920) -> list[dict[str, Any]]:
    """Licence-checked photos for `query`, best first: [{title, url (resized), width, height, license, credit, ...}]."""
    pages: dict[str, Any] = {}
    # first only files whose structured data says CC0 / CC BY / public domain (popular places such as
    # Angkor Wat are mostly CC BY-SA, which would crowd out every usable photo), then the plain search
    for extra in (FREE_LICENSES, ""):
        data = AL._get({"action": "query", "generator": "search", "gsrnamespace": 6, "gsrlimit": 40,
                        "gsrsearch": f"{query} filetype:bitmap {extra}".strip(), "prop": "imageinfo",
                        "iiprop": "url|size|mime|extmetadata", "iiurlwidth": width,
                        "iiextmetadatafilter": "LicenseShortName|Artist|ImageDescription|Categories|DateTimeOriginal"})
        for k, v in ((data.get("query") or {}).get("pages") or {}).items():
            pages.setdefault(k, v)
        if len(pages) >= 30:
            break
    q = set(_words(query))
    out = []
    for p in pages.values():
        ii = (p.get("imageinfo") or [{}])[0]
        meta = ii.get("extmetadata") or {}
        lic = AL._strip((meta.get("LicenseShortName") or {}).get("value", ""))
        title = re.sub(r"\.(jpe?g|png|webp|tiff?|gif)$", "", p["title"].split(":", 1)[-1], flags=re.I)
        desc = AL._strip((meta.get("ImageDescription") or {}).get("value", ""))[:300]
        cats = (meta.get("Categories") or {}).get("value", "")
        w, h = int(ii.get("width") or 0), int(ii.get("height") or 0)
        # photos are JPEG; PNG files on Commons are mostly charts, logos and screenshots
        if not AL.license_ok(lic) or ii.get("mime") != "image/jpeg":
            continue
        if w < 1000 or h < 650 or not ii.get("thumburl") or NOT_PHOTO.search(f"{title} {cats}"):
            continue
        hay = {w[:5] for w in _words(f"{title} {desc} {cats}")}
        rel = len({w[:5] for w in q} & hay) / max(1, len(q))  # 5-letter stems: tracker ~ tracking
        if rel < 0.5:  # most of the query must be in the picture's title/description
            continue
        ar = w / h
        year = re.search(r"(1[89]\d\d|20\d\d)", AL._strip((meta.get("DateTimeOriginal") or {}).get("value", "")))
        age = 0.0
        if year:  # old photos are often black and white or faded: prefer recent ones
            y = int(year.group(1))
            age = 0.5 if y >= 2005 else (-0.8 if y < 1975 else 0)
        score = (rel * 3 + min(1.0, w / 3000) + (0.5 if 1.2 <= ar <= 1.9 else 0) - (1 if ar > 2.6 or ar < 0.5 else 0)
                 + age)
        thumb = re.sub(r"/\d+px-", "/330px-", ii["thumburl"]) if "px-" in ii["thumburl"] else ii["thumburl"]
        entry = {"title": title[:90], "url": ii["thumburl"], "thumb": thumb, "page": ii.get("descriptionurl", ""), "width": w, "height": h,
                 "license": lic, "artist": AL._strip((meta.get("Artist") or {}).get("value", ""))[:80], "desc": desc,
                 "score": round(score, 3)}
        entry["credit"] = AL.credit_line(entry)
        out.append(entry)
    out.sort(key=lambda x: -x["score"])
    return out[:limit]


def download(item: dict[str, Any], job: dict[str, Any] | None = None) -> Path:
    """Keep one picture on this computer (once): resources/stock_images/<id>.jpg."""
    iid = hashlib.sha1(item["url"].encode()).hexdigest()[:12]
    ext = Path(urllib.parse.urlparse(item["url"]).path).suffix.lower() or ".jpg"
    dst = DIR / f"{iid}{ext if ext in ('.jpg', '.jpeg', '.png', '.webp') else '.jpg'}"
    if not dst.exists():
        DIR.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix(".part")
        with AL._open(item["url"], 60, job) as r, open(tmp, "wb") as f:
            f.write(r.read())
        tmp.replace(dst)
        with _lock:
            d = _load()
            d["items"][dst.name] = {k: item.get(k) for k in ("title", "page", "license", "artist", "credit", "width", "height")}
            _save(d)
    return dst


def downloaded() -> list[dict[str, Any]]:
    """Pictures already on this computer, newest first."""
    d = _load()["items"]
    out = []
    for name, x in d.items():
        p = DIR / name
        if p.exists():
            out.append({**x, "file": name, "mtime": p.stat().st_mtime})
    out.sort(key=lambda x: -x["mtime"])
    return out


def info(path: Path) -> dict[str, Any]:
    return _load()["items"].get(path.name, {})


def queries(visual: str, fallback: str = "") -> list[str]:
    """Each comma-separated phrase of the scene's keywords, then shorter versions, then the video topic."""
    out: list[str] = []
    phrases = [ph for ph in re.split(r"[,;/]| and ", visual or "") if _words(ph)]
    for ph in phrases:
        out.append(" ".join(_words(ph)[:4]))
    for ph in phrases:
        w = _words(ph)
        if len(w) > 2:
            out += [" ".join(w[-2:]), " ".join(w[:2])]
    fb = _words(fallback)
    if fb:
        out.append(" ".join(fb[:4]))
        if len(fb) > 2:
            out.append(" ".join(fb[-2:]))
    return list(dict.fromkeys(q for q in out if q))


def pick(visual: str, fallback: str = "", used: set[str] | None = None, n: int = 1,
         job: dict[str, Any] | None = None) -> list[tuple[Path, dict[str, Any]]]:
    """Up to n downloaded pictures for one scene, never one already used in this video."""
    used = used if used is not None else set()
    got: list[tuple[Path, dict[str, Any]]] = []
    for q in queries(visual, fallback):
        try:
            found = search(q)
        except Exception:
            continue
        for item in found:
            stem = "series:" + re.sub(r"[\d\s()_\-.]+", " ", item["title"].lower()).strip()
            if item["url"] in used or stem in used:  # also skip the next photo of the same series
                continue
            try:
                p = download(item, job)
            except Exception:
                continue
            used.update((item["url"], stem))
            got.append((p, item))
            if len(got) >= n:
                return got
    return got
