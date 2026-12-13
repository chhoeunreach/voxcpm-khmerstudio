"""Music & sound-effect library: real recordings, free to use, kept on this computer (offline after download).

Sources: Wikimedia Commons (every file carries its licence). Only licences that allow use in any video are
accepted: CC0 / public domain (no credit needed) and CC BY (credit the author - the credit line is stored).
Share-alike (BY-SA), non-commercial (NC) and no-derivatives (ND) files are skipped.

Every track is tagged with moods (from its album/category/title and from listening to it: tempo, major/minor,
drums, energy), so it can be found by feeling, and templates can pick music for their mood automatically.
Your own music/SFX can be added too (resources/audio_library/files + library.json).
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
LIB = ROOT / "resources" / "audio_library"
FILES = LIB / "files"
INDEX = LIB / "library.json"
UA = "KhmerVideoStudio/1.0 (offline video editor; audio library download)"
API = "https://commons.wikimedia.org/w/api.php"
_lock = threading.Lock()

MOODS = {
    "happy": "😊 សប្បាយ", "energetic": "⚡ ស្វាហាប់", "funny": "🤪 កំប្លែង", "calm": "😌 ស្ងប់",
    "sad": "😢 សោកសៅ", "romantic": "💕 មនោសញ្ចេតនា", "epic": "🔥 អស្ចារ្យ / Trailer", "dramatic": "😱 តានតឹង",
    "corporate": "💼 ធុរកិច្ច / បទបង្ហាញ", "world": "🌏 ប្រពៃណី / ពិភពលោក",
}
SFX_KINDS = {
    "whoosh": "💨 Whoosh", "pop": "🫧 Pop", "boom": "💥 Boom / Impact", "riser": "📈 Riser", "ding": "🔔 Ding / Bell",
    "click": "🖱 Click", "applause": "👏 ទះដៃ", "laugh": "😂 សើច", "success": "🏆 ជោគជ័យ", "error": "❌ ខុស",
    "nature": "🌿 ធម្មជាតិ", "people": "👥 មនុស្ស", "tech": "💻 បច្ចេកវិទ្យា", "other": "🔊 ផ្សេងៗ",
}
# template families (music_label in templates.py) -> moods
LABEL_MOODS = {
    "quirky / comedy": ["funny", "happy"], "upbeat pop": ["happy", "energetic"],
    "emotional / piano": ["sad", "romantic", "calm"], "happy / energetic": ["happy", "energetic"],
    "epic / trailer": ["epic", "dramatic"], "corporate / clean": ["corporate", "calm", "happy"],
}
_KEYWORDS = {
    "happy": r"happy|joy|sunny|cheer|ukulele|bright|fun\b|celebrat|party|summer",
    "energetic": r"energ|action|rock|funk|dance|electro|drive|power|upbeat|run|chase",
    "funny": r"funny|comed|quirk|silly|odd|clown|cartoon|whimsical|monkey|weasel|scheming",
    "calm": r"calm|relax|ambient|peace|medit|soft|gentle|lullaby|sleep|chill|piano",
    "sad": r"sad|melanchol|sorrow|lament|tragic|grief|tears|lonely|blues|elegy|requiem",
    "romantic": r"love|romant|tender|waltz|serenade|nocturne",
    "epic": r"epic|heroic|battle|trailer|cinematic|anthem|triumph|march|overture|impact|symphon",
    "dramatic": r"dark|suspense|tension|horror|scary|mystery|thriller|danger|ominous|creep",
    "corporate": r"corporate|business|inspir|motivat|technolog|presentation|news",
    "world": r"world|global|folk|ethnic|asian|celtic|african|latin|village|tribal",
}
_ALBUM_MOODS = {
    "calming": ["calm", "romantic"], "impact": ["epic", "dramatic", "energetic"], "oddities": ["funny"],
    "funk": ["energetic", "happy"], "jazz": ["calm", "romantic"], "blues": ["sad", "calm"],
    "contemporary": ["corporate", "happy"], "global": ["world"], "thatched villagers": ["world", "funny"],
    "classical": ["romantic", "calm"], "musopen": [],
}
_SFX_WORDS = {
    "whoosh": r"whoosh|swoosh|swish|woosh|swipe|wind\s?by|fly\s?by|transition",
    "pop": r"\bpops?\b|bubble|pluck|boing",
    "boom": r"boom|explos|impact|\bhit\b|punch|thud|crash|bang|blast|gunshot|thunder|slam",
    "riser": r"riser|rise|build.?up|sweep|tension|crescendo|drum ?roll",
    "ding": r"\bding|\bbells?\b|chime|\bgong|triangle|notification|\balert|\bring(ing)?\b",
    "click": r"click|\btap\b|button|switch|typing|keyboard|\bmouse|camera|shutter",
    "applause": r"applause|clap|cheer|ovation",
    "laugh": r"laugh|giggle|chuckle",
    "success": r"success|\bwin\b|victory|achievement|level up|\bcoins?\b|\bcash\b|fanfare|\bcorrect",
    "error": r"error|\bfail|wrong|buzzer|\blose\b|denied",
    "nature": r"\brain|bird|water|\bwaves?\b|ocean|river|forest|\bwind\b|storm|insect|frog|cricket|animal|\bdogs?\b|\bcats?\b|\bcows?\b|rooster",
    "people": r"footstep|\bsteps?\b|\bdoors?\b|crowd|breath|heart|kiss|scream|\bwalk|\beat(ing)?\b|\bdrink",
    "tech": r"beep|robot|computer|digital|phone|sci-?fi|laser|glitch|engine|\bcars?\b|\btrain\b|clock|\btick",
}
OK_LICENSE = re.compile(r"^(cc0|public domain|pd\b|pdm|cc[- ]?by[- ]?(\d|$))", re.I)
BAD_LICENSE = re.compile(r"sa|nc|nd|gfdl|gpl|fair use", re.I)


# ------------------------------------------------------------------ index
def load() -> list[dict[str, Any]]:
    if INDEX.exists():
        try:
            return json.loads(INDEX.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
    return []


def save(items: list[dict[str, Any]]) -> None:
    LIB.mkdir(parents=True, exist_ok=True)
    tmp = INDEX.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(INDEX)


def get(item_id: str) -> dict[str, Any] | None:
    return next((x for x in load() if x["id"] == item_id), None)


def path_of(item: dict[str, Any]) -> Path:
    return FILES / item["file"]


def update(item_id: str, **fields: Any) -> dict[str, Any] | None:
    with _lock:
        items = load()
        for x in items:
            if x["id"] == item_id:
                x.update({k: v for k, v in fields.items() if v is not None})
                save(items)
                return x
    return None


def remove(item_id: str) -> bool:
    with _lock:
        items = load()
        keep = [x for x in items if x["id"] != item_id]
        for x in items:
            if x["id"] == item_id:
                path_of(x).unlink(missing_ok=True)
        save(keep)
        return len(keep) != len(items)


# ------------------------------------------------------------------ Wikimedia Commons
_last = [0.0]


def _open(url: str, timeout: int, job: dict[str, Any] | None = None):
    """Polite fetch: at most one request every ~1.5 s, and wait when Wikimedia asks us to slow down (429)."""
    import urllib.error
    for attempt in range(6):
        wait = 1.5 - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503) or attempt == 5:
                raise
            ra = e.headers.get("Retry-After") if e.headers else None
            pause = float(ra) if ra and ra.isdigit() else 10 * 2 ** attempt
            if job is not None:
                job["current"] = f"⏳ Wikimedia ឱ្យរង់ចាំ {int(pause)}s..."
            end = time.time() + min(pause, 300)
            while time.time() < end:
                if job is not None and job.get("cancel"):
                    raise RuntimeError("cancelled")
                time.sleep(1)
    raise RuntimeError("unreachable")


def _get(params: dict[str, Any]) -> dict[str, Any]:
    q = urllib.parse.urlencode({**params, "format": "json"})
    with _open(f"{API}?{q}", 30) as r:
        return json.loads(r.read().decode("utf-8"))


def _strip(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html or "")).strip()


def _pages(data: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for p in (data.get("query") or {}).get("pages", {}).values():
        ii = (p.get("imageinfo") or [{}])[0]
        meta = ii.get("extmetadata") or {}
        lic = _strip((meta.get("LicenseShortName") or {}).get("value", ""))
        if not ii.get("url"):
            continue
        out.append({
            "title": re.sub(r"\.(ogg|oga|opus|wav|flac|mp3|m4a|webm)$", "", p["title"].split(":", 1)[-1], flags=re.I),
            "url": ii["url"], "page": ii.get("descriptionurl", ""), "mime": ii.get("mime", ""),
            "size": int(ii.get("size") or 0), "duration": float(ii.get("duration") or 0),
            "license": lic, "artist": _strip((meta.get("Artist") or {}).get("value", ""))[:80],
            "desc": _strip((meta.get("ImageDescription") or {}).get("value", ""))[:300],
            "cats": (meta.get("Categories") or {}).get("value", ""),
        })
    return out


_IIPROP = {"prop": "imageinfo", "iiprop": "url|size|mime|extmetadata",
           "iiextmetadatafilter": "LicenseShortName|Artist|ImageDescription|Categories"}


def license_ok(lic: str) -> bool:
    lic = (lic or "").strip()
    if not lic or not OK_LICENSE.search(lic):
        return False
    rest = re.sub(r"^cc[- ]?by", "", lic, flags=re.I)
    return not BAD_LICENSE.search(rest) if lic.lower().startswith("cc") and "by" in lic.lower() else True


def _fits(x: dict[str, Any], kind: str) -> bool:
    if not license_ok(x["license"]) or not x["mime"].startswith(("audio/", "application/ogg")):
        return False
    if x["size"] > 40e6:
        return False
    d = x["duration"]
    return (25 <= d <= 600) if kind == "music" else (0.1 <= d <= 30)


def search_online(q: str, kind: str = "music", limit: int = 30) -> list[dict[str, Any]]:
    """Find free audio on Wikimedia Commons (licence-checked)."""
    extra = "" if kind == "music" else ' -"music"'
    data = _get({"action": "query", "generator": "search", "gsrnamespace": 6, "gsrlimit": min(50, limit * 2),
                 "gsrsearch": f"{q} filetype:audio{extra}", **_IIPROP})
    have = {x.get("source") for x in load()}
    out = [dict(x, kind=kind, have=x["url"] in have) for x in _pages(data) if _fits(x, kind)]
    return out[:limit]


def category_files(cat: str, kind: str, limit: int = 20) -> list[dict[str, Any]]:
    data = _get({"action": "query", "generator": "categorymembers", "gcmtitle": f"Category:{cat}",
                 "gcmtype": "file", "gcmlimit": 50, **_IIPROP})
    return [dict(x, kind=kind) for x in _pages(data) if _fits(x, kind)][:limit]


# ------------------------------------------------------------------ tagging
def guess_moods_text(text: str) -> list[str]:
    t = (text or "").lower()
    out = []
    for album, moods in _ALBUM_MOODS.items():
        if re.search(rf"\b{album}\b", t):
            out += moods
    for mood, rx in _KEYWORDS.items():
        if re.search(rx, t):
            out.append(mood)
    return list(dict.fromkeys(out))


def guess_sfx_kind(text: str, title: str = "") -> str:
    """The title says most about a sound; the description/categories only when the title says nothing."""
    for t in ((title or "").lower().replace("_", " "), (text or "").lower().replace("_", " ")):
        for k, rx in _SFX_WORDS.items():
            if t and re.search(rx, t):
                return k
    return "other"


_MAJ = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_MIN = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


def listen(path: Path) -> dict[str, Any]:
    """Musical features + moods from the sound itself (tempo, major/minor, drums, brightness, dynamics)."""
    import librosa
    y, sr = librosa.load(str(path), sr=22050, mono=True, duration=150)
    if y.size < sr:
        return {"moods": []}
    harm, perc = librosa.effects.hpss(y)
    pr = float(np.sum(perc ** 2) / (np.sum(y ** 2) + 1e-9))
    tempo = float(np.atleast_1d(librosa.beat.beat_track(y=y, sr=sr)[0])[0])
    onsets = librosa.onset.onset_detect(y=y, sr=sr)
    rate = len(onsets) / (y.size / sr)
    chroma = librosa.feature.chroma_cqt(y=harm, sr=sr).mean(1)
    maj = max(np.corrcoef(np.roll(_MAJ, k), chroma)[0, 1] for k in range(12))
    mnr = max(np.corrcoef(np.roll(_MIN, k), chroma)[0, 1] for k in range(12))
    major = maj >= mnr
    rms = librosa.feature.rms(y=y)[0]
    db = 20 * np.log10(rms + 1e-6)
    dyn = float(np.percentile(db, 95) - np.percentile(db, 20))
    bright = float(librosa.feature.spectral_centroid(y=y, sr=sr).mean())
    s = {
        "energetic": (tempo >= 118) + (pr > 0.3) + (rate > 3.2) + (bright > 2600),
        "happy": 1.2 * major + (92 <= tempo <= 150) + (pr > 0.18) + (bright > 2000),
        "calm": (rate < 2.0) + (pr < 0.15) + (tempo < 100) + (dyn < 14),
        "sad": 1.3 * (not major) + (tempo < 95) + (pr < 0.2) + (bright < 1900),
        "romantic": 1.2 * major + (tempo < 105) + (pr < 0.18) + (rate < 2.6),
        "epic": (dyn > 18) + (pr > 0.2) + 0.8 * (not major) + (bright < 2400) * 0.5,
        "dramatic": 1.2 * (not major) + (pr > 0.22) + (rate > 2.2),
        "corporate": 1.1 * major + (98 <= tempo <= 130) + (0.12 < pr < 0.4) + (dyn < 16),
    }
    moods = [k for k, v in sorted(s.items(), key=lambda kv: -kv[1]) if v >= 2.6][:3]
    return {"moods": moods, "bpm": round(tempo), "major": bool(major), "drums": round(pr, 2),
            "pace": round(rate, 1), "dynamics": round(dyn, 1)}


# ------------------------------------------------------------------ add to the library
def _new_id(src: str) -> str:
    return hashlib.sha1(src.encode("utf-8")).hexdigest()[:10]


def _ffmpeg(args: list[str]) -> None:
    r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-v", "error", *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=900)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[-400:])


def _probe_dur(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def _store(raw: Path, entry: dict[str, Any]) -> dict[str, Any]:
    """Convert (music: AAC, loudness -16 LUFS; SFX: WAV, peak -1 dB), listen, tag, and index it."""
    FILES.mkdir(parents=True, exist_ok=True)
    if entry["kind"] == "music":
        dst = FILES / f"{entry['id']}.m4a"
        _ffmpeg(["-i", str(raw), "-vn", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "44100", "-c:a", "aac",
                 "-b:a", "160k", str(dst)])
    else:
        dst = FILES / f"{entry['id']}.wav"
        _ffmpeg(["-i", str(raw), "-vn", "-ar", "44100", "-t", "30", str(dst)])
        import soundfile as sf
        x, sr = sf.read(str(dst))
        peak = float(np.abs(x).max()) if x.size else 0.0
        if peak > 1e-4:
            sf.write(str(dst), (x / peak * 0.89).astype(np.float32), sr)
    entry["file"] = dst.name
    entry["duration"] = round(_probe_dur(dst), 2)
    text = " ".join(str(entry.get(k, "")) for k in ("title", "desc", "cats", "album"))
    if entry["kind"] == "music":
        feat = listen(dst)
        hint = entry.pop("hint_moods", None) or []
        # album / title words first (people chose them), the listening fills in
        entry["moods"] = list(dict.fromkeys(hint + guess_moods_text(text) + feat.pop("moods")))[:3]
        entry.update(feat)
    else:
        entry.setdefault("sfx", guess_sfx_kind(text, entry.get("title", "")))
    entry.setdefault("added", time.time())
    with _lock:
        items = [x for x in load() if x["id"] != entry["id"]]
        items.append(entry)
        save(items)
    return entry


def credit_line(x: dict[str, Any]) -> str:
    lic = x.get("license") or ""
    if re.match(r"cc0|public domain|pd", lic, re.I) or x.get("user"):
        return ""
    return f"\"{x.get('title', '')}\" — {x.get('artist') or 'unknown'} ({lic}) via Wikimedia Commons"


def download(item: dict[str, Any], hint_moods: list[str] | None = None,
             job: dict[str, Any] | None = None) -> dict[str, Any]:
    """Fetch one search result into the library (skips files already there)."""
    iid = _new_id(item["url"])
    have = get(iid)
    if have:
        return have
    tmp = LIB / "tmp" / f"{iid}{Path(urllib.parse.urlparse(item['url']).path).suffix or '.bin'}"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    with _open(item["url"], 120, job) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    try:
        entry = {"id": iid, "kind": item.get("kind", "music"), "title": item["title"][:90], "artist": item.get("artist", ""),
                 "license": item.get("license", ""), "source": item["url"], "page": item.get("page", ""),
                 "desc": item.get("desc", ""), "cats": item.get("cats", ""), "album": item.get("album", ""),
                 "hint_moods": hint_moods or []}
        entry["credit"] = credit_line(entry)
        return _store(tmp, entry)
    finally:
        tmp.unlink(missing_ok=True)


def add_own(src: Path, name: str, kind: str) -> dict[str, Any]:
    """The user's own music / sound effect (their responsibility for the rights)."""
    iid = _new_id(f"user:{name}:{src.stat().st_size}:{time.time()}")
    entry = {"id": iid, "kind": kind, "title": Path(name).stem[:90], "artist": "", "license": "ផ្ទាល់ខ្លួន",
             "source": "", "user": True, "credit": ""}
    return _store(src, entry)


# ------------------------------------------------------------------ starter pack
STARTER_MUSIC = [  # (Commons category, moods hint, how many)
    ("Calming by Kevin MacLeod (album)", ["calm"], 6),
    ("Impact by Kevin MacLeod (album)", ["epic"], 5),
    ("Oddities by Kevin MacLeod (album)", ["funny"], 5),
    ("Funk Sampler by Kevin MacLeod (album)", ["energetic"], 4),
    ("Contemporary Sampler by Kevin MacLeod (album)", ["corporate"], 4),
    ("Jazz Sampler by Kevin MacLeod (album)", ["romantic"], 3),
    ("Blues Sampler by Kevin MacLeod (album)", ["sad"], 3),
    ("Global Sampler by Kevin MacLeod (album)", ["world"], 3),
    ("Classical Sampler by Kevin MacLeod (album)", [], 3),
    ("Audio files of music by Kevin MacLeod", [], 8),
]
STARTER_SFX = ["whoosh", "swoosh", "pop sound", "bubble pop", "explosion", "impact", "drum roll", "bell ding",
               "chime", "click", "camera shutter", "applause", "laughter", "success", "fanfare", "error buzzer",
               "cash register", "typing keyboard", "footsteps", "door", "thunder", "rain", "birds", "crowd cheering",
               "heartbeat", "clock ticking", "water splash", "notification", "magic", "glass breaking"]


def starter_pack(job: dict[str, Any], on_item: Callable[[dict[str, Any]], None] | None = None) -> dict[str, int]:
    """~45 music tracks + ~45 sound effects (≈ 150 MB)."""
    plan: list[tuple[dict[str, Any], list[str]]] = []
    job.update(stage="list")
    for cat, moods, n in STARTER_MUSIC:
        try:
            for x in category_files(cat, "music", n):
                x["album"] = cat
                plan.append((x, moods))
        except Exception:
            continue
    seen: set[str] = set()
    for q in STARTER_SFX:
        try:
            for x in search_online(q, "sfx", 3)[:2]:
                if x["url"] not in seen:
                    seen.add(x["url"])
                    plan.append((x, []))
        except Exception:
            continue
    done = failed = 0
    job.update(stage="download", total=len(plan))
    for i, (x, moods) in enumerate(plan):
        if job.get("cancel"):
            break
        job.update(done=i, current=x["title"][:50], progress=i / max(1, len(plan)))
        try:
            e = download(x, moods, job)
            done += 1
            if on_item:
                on_item(e)
        except Exception:
            failed += 1
    return {"added": done, "failed": failed}


# ------------------------------------------------------------------ choosing
def pick_music(moods: list[str], min_dur: float = 0.0, avoid: set[str] | None = None) -> dict[str, Any] | None:
    """Best music for these moods (first mood counts most), long enough if possible; varies between calls."""
    items = [x for x in load() if x.get("kind") == "music" and path_of(x).exists()]
    if not items:
        return None

    def score(x: dict[str, Any]) -> float:
        m = x.get("moods") or []
        s = sum((3 - i) * (2 if mo in m[:2] else 1) for i, mo in enumerate(moods[:3]) if mo in m)
        if min_dur and x.get("duration", 0) < min_dur:
            s -= 1.5
        if avoid and x["id"] in avoid:
            s -= 2
        return s + (hash((x["id"], int(time.time() // 60))) % 100) / 400  # a little variety
    best = max(items, key=score)
    return best if score(best) > 0.3 else None


def pick_sfx(kind: str) -> dict[str, Any] | None:
    items = [x for x in load() if x.get("kind") == "sfx" and x.get("sfx") == kind and path_of(x).exists()
             and 0.1 <= x.get("duration", 0) <= (6 if kind != "riser" else 10)]
    if not items:
        return None
    items.sort(key=lambda x: (not x.get("fav"), x.get("duration", 0)))
    return items[0]
