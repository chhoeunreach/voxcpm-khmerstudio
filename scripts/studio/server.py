"""Khmer Video Studio - a local, Premiere-style multi-track video editor.

Run:  double-click start_studio.bat   (or)   python scripts/studio/server.py
Open: http://127.0.0.1:7870
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import tempfile
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import uuid
import webbrowser
import asyncio
from pathlib import Path
from typing import Any, Callable

import numpy as np
import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

STUDIO_DIR = Path(__file__).resolve().parent
SCRIPT_DIR = STUDIO_DIR.parent
ROOT_DIR = SCRIPT_DIR.parent
PROJECTS_DIR = ROOT_DIR / "projects"
STATIC_DIR = STUDIO_DIR / "static"
sys.path.insert(0, str(SCRIPT_DIR))
sys.path.insert(0, str(STUDIO_DIR))

import render  # noqa: E402

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".wmv", ".flv", ".mts", ".ts"}
AUDIO_EXTS = {".wav", ".mp3", ".m4a", ".aac", ".ogg", ".flac", ".opus", ".wma"}
BROWSER_VCODECS = {"h264", "vp8", "vp9", "av1"}
BROWSER_ACODECS = {"aac", "mp3", "opus", "vorbis", "flac", "pcm_s16le", "pcm_s24le", "pcm_f32le", None}

# Khmer + common fonts: family name -> candidate font files
FONT_FILES = {
    "Kantumruy Pro": ["KantumruyPro-Regular.ttf", "KantumruyPro[wght].ttf"],
    "Khmer OS Battambang": ["KhmerOSbattambang.ttf"],
    "Khmer OS Siemreap": ["KhmerOSsiemreap.ttf"],
    "Khmer OS Content": ["KhmerOScontent.ttf"],
    "Khmer OS Muol Light": ["KhmerOSmuollight.ttf"],
    "Khmer OS Muol": ["KhmerOSmuol.ttf"],
    "Khmer OS Muol Pali": ["KhmerOSmuolpali.ttf"],
    "Khmer OS Bokor": ["KhmerOSbokor.ttf"],
    "Khmer OS Fasthand": ["KhmerOSfasthand.ttf"],
    "Khmer OS Freehand": ["KhmerOSfreehand.ttf"],
    "Khmer OS Metal Chrieng": ["KhmerOSmetalchrieng.ttf"],
    "Khmer OS": ["KhmerOS.ttf"],
    "Leelawadee UI": ["LeelawUI.ttf"],
    "Arial": ["arial.ttf"],
    "Impact": ["impact.ttf"],
}

app = FastAPI(title="Khmer Video Studio")


@app.middleware("http")
async def _no_cache_static(request, call_next):
    resp = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return resp
JOBS: dict[str, dict[str, Any]] = {}
_tts_lock = threading.Lock()
_model_cache: dict[tuple, Any] = {}
NVENC = None
FONT_INFO: dict[str, dict[str, Any]] = {}


# ------------------------------------------------------------------ utils
def new_id() -> str:
    return uuid.uuid4().hex[:10]


def safe_name(name: str) -> str:
    name = re.sub(r"[^\w.\-\u1780-\u17FF ]+", "_", name).strip() or "file"
    return name[:80]


def project_dir(pid: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_\-]+", pid):
        raise HTTPException(400, "Bad project id")
    d = PROJECTS_DIR / pid
    if not d.exists():
        raise HTTPException(404, "Project not found")
    return d


def read_project(pid: str) -> dict[str, Any]:
    return json.loads((project_dir(pid) / "project.json").read_text(encoding="utf-8"))


def write_project(pid: str, data: dict[str, Any]) -> None:
    d = project_dir(pid)
    tmp = d / "project.json.tmp"
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, d / "project.json")


def default_project(name: str, width: int = 1920, height: int = 1080, fps: int = 30) -> dict[str, Any]:
    return {
        "version": 1,
        "name": name,
        "width": width,
        "height": height,
        "fps": fps,
        "bg": "#000000",
        "media": {},
        "tracks": [
            {"id": "T2", "kind": "text", "name": "Titles"},
            {"id": "T1", "kind": "text", "name": "Subtitles", "subtitle": True},
            {"id": "V3", "kind": "video", "name": "V3"},
            {"id": "V2", "kind": "video", "name": "V2"},
            {"id": "V1", "kind": "video", "name": "V1"},
            {"id": "A1", "kind": "audio", "name": "Voice", "role": "voice"},
            {"id": "A2", "kind": "audio", "name": "Music", "role": "music"},
            {"id": "A3", "kind": "audio", "name": "SFX", "role": "sfx"},
        ],
        "clips": [],
        "markers": [],
        "audio": {"loudnorm": True, "lufs": -14, "duck": True, "duckAmount": 0.25},
        "created": time.time(),
    }


def ffprobe(path: Path) -> dict[str, Any]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if out.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {out.stderr.strip()[:300]}")
    return json.loads(out.stdout or "{}")


def run_ffmpeg(args: list[str], timeout: int = 1800) -> None:
    out = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-v", "error", *args],
                         capture_output=True, text=True, encoding="utf-8", errors="replace",
                         timeout=timeout)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip()[-600:])


def make_waveform(src: Path, dst: Path) -> None:
    """Peaks at 100 values / second (0-255) for timeline drawing."""
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "4000", "-f", "s16le", "-"],
        capture_output=True,
    )
    data = np.frombuffer(proc.stdout, dtype=np.int16)
    if data.size == 0:
        dst.write_text("[]")
        return
    hop = 40
    n = data.size // hop
    peaks = np.abs(data[: n * hop].reshape(n, hop).astype(np.int32)).max(axis=1)
    top = max(1, int(np.percentile(peaks, 99.5)))
    vals = np.clip(peaks * 255 // top, 0, 255).astype(int).tolist()
    dst.write_text(json.dumps(vals))


def analyze_media(pdir: Path, file_path: Path, name: str) -> dict[str, Any]:
    """Probe media, build thumbnails/waveform/proxy, return the media entry."""
    mid = new_id()
    cache = pdir / "cache"
    cache.mkdir(exist_ok=True)
    ext = file_path.suffix.lower()
    info = ffprobe(file_path)
    streams = info.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"
              and not (s.get("disposition") or {}).get("attached_pic")), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = float(info.get("format", {}).get("duration") or 0)

    if ext in IMAGE_EXTS or (v and ext not in VIDEO_EXTS and not a and duration < 0.2):
        kind = "image"
    elif v and ext not in AUDIO_EXTS:
        kind = "video"
    elif a:
        kind = "audio"
    else:
        raise RuntimeError("Unsupported media (no audio/video streams)")

    entry: dict[str, Any] = {
        "id": mid, "name": name, "file": f"media/{file_path.name}", "kind": kind,
        "duration": duration if kind != "image" else 0, "hasAudio": bool(a) and kind != "image",
    }
    if v:
        w, h = int(v.get("width", 0)), int(v.get("height", 0))
        rot = 0
        for sd in v.get("side_data_list", []) or []:
            if "rotation" in sd:
                rot = int(float(sd["rotation"]))
        rot = int((v.get("tags") or {}).get("rotate", rot) or rot)
        if abs(rot) % 180 == 90:
            w, h = h, w
        entry["width"], entry["height"] = w, h
        vtags = {str(k).lower(): str(val) for k, val in (v.get("tags") or {}).items()}
        if ext == ".webm" and vtags.get("alpha_mode") == "1":
            entry["alpha"] = True  # VP9 alpha WebM (transparent overlay)

    if kind == "image":
        thumb = cache / f"{mid}_thumb.jpg"
        run_ffmpeg(["-i", str(file_path), "-frames:v", "1", "-vf", "scale=-2:90", str(thumb)])
        entry["thumb"] = f"cache/{thumb.name}"
        entry["strip"] = entry["thumb"]
    if kind == "video":
        thumb = cache / f"{mid}_thumb.jpg"
        strip = cache / f"{mid}_strip.jpg"
        t_mid = min(1.0, duration / 3) if duration else 0
        run_ffmpeg(["-ss", f"{t_mid:.2f}", "-i", str(file_path), "-frames:v", "1", "-vf", "scale=-2:90", str(thumb)])
        n = 10
        rate = n / max(duration, 0.1)
        try:
            run_ffmpeg(["-i", str(file_path), "-vf", f"fps={rate:.5f},scale=-2:54,tile={n}x1",
                        "-frames:v", "1", "-an", str(strip)], timeout=600)
            entry["strip"] = f"cache/{strip.name}"
        except Exception:
            entry["strip"] = entry["thumb"] = f"cache/{thumb.name}"
        entry["thumb"] = f"cache/{thumb.name}"
        vcodec = v.get("codec_name")
        acodec = a.get("codec_name") if a else None
        if vcodec not in BROWSER_VCODECS or acodec not in BROWSER_ACODECS or ext in {".avi", ".wmv", ".flv", ".mts", ".ts"}:
            proxy = cache / f"{mid}_proxy.mp4"
            enc = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "26"] if NVENC else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "26"]
            run_ffmpeg(["-i", str(file_path), "-vf", "scale=-2:'min(720,ih)'", *enc,
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(proxy)],
                       timeout=3600)
            entry["proxy"] = f"cache/{proxy.name}"
    if kind == "audio":
        acodec = a.get("codec_name") if a else None
        if acodec not in BROWSER_ACODECS or ext in {".wma"}:
            proxy = cache / f"{mid}_proxy.m4a"
            run_ffmpeg(["-i", str(file_path), "-vn", "-c:a", "aac", "-b:a", "160k", str(proxy)])
            entry["proxy"] = f"cache/{proxy.name}"
    if entry["hasAudio"]:
        wave = cache / f"{mid}_wave.json"
        make_waveform(file_path, wave)
        entry["wave"] = f"cache/{wave.name}"
    return entry


def parse_srt(text: str) -> list[dict[str, Any]]:
    def ts(s: str) -> float:
        h, m, rest = s.strip().replace(".", ",").split(":")
        sec, ms = rest.split(",")
        return int(h) * 3600 + int(m) * 60 + int(sec) + int(ms) / 1000

    subs = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip()):
        lines = [ln for ln in block.split("\n") if ln.strip()]
        for i, ln in enumerate(lines):
            if "-->" in ln:
                a, b = ln.split("-->")
                body = "\n".join(lines[i + 1:]).strip()
                body = re.sub(r"<[^>]+>", "", body)
                if body:
                    subs.append({"start": ts(a), "end": ts(b.split()[0]), "text": body})
                break
    return subs


def font_metrics() -> dict[str, dict[str, Any]]:
    """Find installed fonts and the libass size ratio ((winAscent+winDescent)/unitsPerEm)."""
    dirs = [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts"]
    result: dict[str, dict[str, Any]] = {}
    try:
        from fontTools.ttLib import TTFont
    except Exception:
        TTFont = None
    for family, files in FONT_FILES.items():
        for fname in files:
            hit = next((d / fname for d in dirs if (d / fname).exists()), None)
            if not hit:
                continue
            ratio = 1.0
            if TTFont:
                try:
                    f = TTFont(str(hit), lazy=True, fontNumber=0)
                    upm = f["head"].unitsPerEm
                    os2 = f["OS/2"]
                    ratio = (os2.usWinAscent + os2.usWinDescent) / upm
                    f.close()
                except Exception:
                    pass
            result[family] = {"file": str(hit), "ratio": round(ratio, 4)}
            break
    return result


def load_fonts() -> dict[str, dict[str, Any]]:
    """Every installed Khmer font + common Latin ones (fonts.py); the old fixed list if the scan fails."""
    try:
        import fonts as FS
        found = FS.scan()
        if found:
            return found
    except Exception:
        traceback.print_exc()
    return font_metrics()


@app.get("/api/fonts")
def fonts_list():
    """Fresh font list (picks up fonts installed while the Studio runs) + the free Google Khmer fonts."""
    global FONT_INFO
    import fonts as FS
    FONT_INFO = load_fonts()
    return {"fonts": FONT_INFO, "google": FS.google_list(FONT_INFO)}


@app.post("/api/fonts/google")
def fonts_google(body: dict[str, Any]):
    """Download free Google Khmer fonts (OFL) and install them for this Windows user."""
    import fonts as FS
    fams = [f for f in (body.get("families") or []) if f in FS.GOOGLE_KHMER]
    if not fams:
        raise HTTPException(400, "សូមជ្រើស Font")
    job_id = new_id()
    JOBS[job_id] = {"id": job_id, "status": "running", "progress": 0.0, "message": ""}

    def run():
        global FONT_INFO
        job = JOBS[job_id]
        try:
            done = FS.install_google(fams, job)
            FONT_INFO = load_fonts()
            job.update(status="done", progress=1.0, result={"installed": done})
        except Exception as exc:
            traceback.print_exc()
            job.update(status="error", error=f"ទាញយក Font មិនបាន: {exc}")
    threading.Thread(target=run, daemon=True).start()
    return {"job": job_id}


@app.get("/api/fonts/file/{family}")
def fonts_file(family: str):
    """The font file of a listed family, so the browser preview can load a font installed after it started."""
    info = FONT_INFO.get(family)
    if not info or not Path(info.get("file", "")).exists():
        raise HTTPException(404, "No such font")
    return FileResponse(info["file"], media_type="font/ttf", headers={"Cache-Control": "max-age=86400"})


# ------------------------------------------------------------------ projects
@app.get("/api/info")
def api_info():
    presets = {}
    try:
        from khmer_tts import load_presets
        presets = load_presets()
    except Exception:
        pass
    return {"nvenc": NVENC, "fonts": FONT_INFO, "presets": presets,
            "models": ["openbmb/VoxCPM2", "ravuthz/VoxCPM2-khmer"], "asr_models": ASR_MODELS,
            "langs": {k: v["label"] for k, v in __import__("translate").LANGS.items()}}


@app.get("/api/projects")
def list_projects():
    PROJECTS_DIR.mkdir(exist_ok=True)
    items = []
    for d in PROJECTS_DIR.iterdir():
        pj = d / "project.json"
        if pj.exists():
            try:
                data = json.loads(pj.read_text(encoding="utf-8"))
                items.append({"id": d.name, "name": data.get("name", d.name), "mtime": pj.stat().st_mtime,
                              "width": data.get("width"), "height": data.get("height")})
            except Exception:
                continue
    items.sort(key=lambda x: -x["mtime"])
    return items


def new_project(name: str, width: int = 1920, height: int = 1080, fps: int = 30) -> tuple[str, Path, dict[str, Any]]:
    name = (name or "Untitled").strip()[:60]
    pid = time.strftime("%Y%m%d_%H%M%S_") + new_id()[:4]
    d = PROJECTS_DIR / pid
    (d / "media").mkdir(parents=True)
    (d / "cache").mkdir()
    (d / "exports").mkdir()
    data = default_project(name, width, height, fps)
    (d / "project.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return pid, d, data


@app.post("/api/projects")
def create_project(body: dict[str, Any]):
    pid, _, data = new_project(body.get("name") or "Untitled", int(body.get("width", 1920)),
                               int(body.get("height", 1080)), int(body.get("fps", 30)))
    return {"id": pid, "project": data}


@app.post("/api/projects/{pid}/duplicate")
def duplicate_project(pid: str, body: dict[str, Any]):
    """Copy a project (e.g. a 9:16 version next to the 16:9 one). Media files are hard-linked: no extra disk space."""
    src = project_dir(pid)
    data = json.loads(json.dumps(body.get("project") or read_project(pid)))
    data["name"] = (body.get("name") or f"{data.get('name', 'Project')} (copy)").strip()[:60]
    new_pid, d, _ = new_project(data["name"])
    for f in (src / "media").iterdir():
        if f.is_file():
            try:
                os.link(f, d / "media" / f.name)
            except OSError:
                shutil.copy2(f, d / "media" / f.name)
    for f in (src / "cache").glob("*.json"):  # waveforms / analysis: cheap to keep
        shutil.copy2(f, d / "cache" / f.name)
    write_project(new_pid, data)
    return {"id": new_pid, "project": data}


def run_reframe(job_id: str, pdir: Path, items: list[dict[str, Any]], W: int, H: int, mode: str) -> None:
    """Find people in every clip and plan a camera path for the new picture shape."""
    import reframe as RF
    job = JOBS[job_id]
    project = json.loads((pdir / "project.json").read_text(encoding="utf-8"))
    out = []
    try:
        for n, it in enumerate(items):
            if job.get("cancel"):
                raise RuntimeError("cancelled")
            m = project["media"].get(it.get("media") or "")
            if not m:
                continue
            src = pdir / m["file"]
            if not src.exists():
                raise RuntimeError(f"រកមិនឃើញឯកសារ {m.get('name', '')}")
            sw, sh = float(m.get("width") or W), float(m.get("height") or H)
            image = m.get("kind") == "image"
            t0 = 0.0 if image else max(0.0, float(it.get("in") or 0))
            t1 = t0 + max(0.1, float(it.get("len") or m.get("duration") or 1))
            k = max(W / sw, H / sh)  # "fill": the picture covers the whole frame
            vw, vh = min(1.0, W / (sw * k)), min(1.0, H / (sh * k))
            job.update(current=m.get("name", ""), done=n, stage="people")
            ck = pdir / "cache" / f"reframe_{m['id']}_{t0:.2f}_{t1:.2f}.json"
            if ck.exists():
                a = json.loads(ck.read_text(encoding="utf-8"))
            else:
                with _asr_lock:  # one GPU job at a time
                    cuts = [] if image else RF.scene_cuts(src, t0, t1)
                    times, dets = RF.detect_people(src, t0, t1, int(sw), int(sh), image=image, job=job,
                                                   progress=(n / len(items), (n + 1) / len(items)))
                if not times:
                    raise RuntimeError(f"អានរូបភាពពី {m.get('name', '')} មិនបាន")
                a = {"times": times, "dets": dets, "cuts": cuts}
                ck.write_text(json.dumps(a), encoding="utf-8")
            plan = RF.plan(a["times"], a["dets"], a["cuts"], vw, vh, mode, t1)
            out.append({"clip": it.get("clip"), "vw": vw, "vh": vh, **plan})
        job.update(status="done", progress=1.0, results=out, done=len(out))
    except Exception as exc:
        traceback.print_exc()
        job.update(status="cancelled" if job.get("cancel") else "error", error=str(exc), results=out)
    finally:
        unload("det")


@app.post("/api/projects/{pid}/reframe")
def reframe(pid: str, body: dict[str, Any]):
    pdir = project_dir(pid)
    items = [i for i in (body.get("items") or []) if i.get("media")][:200]
    if not items:
        raise HTTPException(400, "គ្មាន Clip វីដេអូ/រូបភាព សម្រាប់ Reframe")
    W, H = int(body.get("width") or 1080), int(body.get("height") or 1920)
    job_id = new_id()
    JOBS[job_id] = {"id": job_id, "status": "running", "progress": 0.0, "stage": "load", "done": 0, "total": len(items)}
    threading.Thread(target=run_reframe, args=(job_id, pdir, items, W, H, body.get("mode") or "smooth"),
                     daemon=True).start()
    return {"job": job_id}


# ------------------------------------------------------------------ auto highlights
def run_highlights(job_id: str, src: Path, duration: float, opts: dict[str, Any]) -> None:
    """Long video -> the best 30-60 s moments (sentence-aligned) with titles and captions."""
    import highlights as HL
    import dubfit as DF
    import translate as TR
    job = JOBS[job_id]
    try:
        job["stage"] = "audio"
        audio = load_audio16k(src)
        if audio.size < 16000 * 10:
            raise RuntimeError("វីដេអូខ្លីពេក ឬគ្មានសំឡេងនិយាយ")
        lang = opts.get("source") or "auto"
        if lang == "auto":
            job["stage"] = "detect"
            with _asr_lock:
                asr = get_asr(ASR_MULTI)
                regs = speech_regions(audio)
                speech = np.concatenate([audio[int(a * 16000):int(b * 16000)] for a, b in regs[:12]]) if regs else audio
                lang = TR.detect_language(asr, speech) or "en"
            job["detected"] = lang
        model_id = ASR_MODELS[0] if lang == "km" else ASR_MULTI
        regions, texts = transcribe_audio(audio, model_id, lang, job, (0.03, 0.55))
        if job.get("cancel"):
            raise RuntimeError("cancelled")
        if lang == "km":
            texts = [join_khmer(t) for t in texts]
        rows = TR.group_sentences(regions, texts)
        if len(rows) < 3:
            raise RuntimeError("រកឃើញការនិយាយតិចពេក សម្រាប់កាត់ Highlight")
        job.update(stage="energy", progress=0.6)
        with _asr_lock:
            emo = DF.emotions(audio, [(r["start"], r["end"]) for r in rows])
        arousal = np.array([e["arousal"] for e in emo], np.float32)
        job.update(stage="motion", progress=0.7)
        mfps = 2.0
        motion = HL.motion_curve(src, duration, mfps)
        min_len, max_len = float(opts.get("min_len") or 30), float(opts.get("max_len") or 60)
        n = max(1, min(12, int(opts.get("count") or 5)))
        cands = HL.candidates(rows, arousal, motion, mfps, min_len, max_len)
        if not cands:  # a short video: allow shorter clips
            min_len = max(10.0, min(min_len, rows[-1]["end"] * 0.5))
            cands = HL.candidates(rows, arousal, motion, mfps, min_len, max_len)
        picks = []
        if opts.get("ai", True):
            job.update(stage="ai", progress=0.78)
            try:
                picks = HL.llm_picks(rows, lang, n, min_len, max_len, job)
            except Exception:
                traceback.print_exc()
        chosen = HL.choose(rows, cands, picks, n, min_len, max_len)
        job.update(stage="titles", progress=0.88)
        HL.titles(chosen, rows, lang)
        cap = opts.get("caption_lang") or lang
        out = []
        for k, c in enumerate(chosen):
            rr = [dict(rows[i]) for i in range(c["i"], c["j"] + 1)]
            if cap != lang and cap in TR.LANGS and lang in TR.LANGS:
                for r, t in zip(rr, TR.translate([r["text"] for r in rr], lang, cap, opts.get("mt_model") or "1.3B")):
                    r["tr"] = t
            title_tr = c["title"]
            if cap != lang and cap in TR.LANGS and lang in TR.LANGS:
                title_tr = TR.translate([c["title"]], lang, cap, opts.get("mt_model") or "1.3B")[0]
            out.append({"n": k + 1, "start": round(max(0.0, c["start"] - 0.15), 2), "end": round(min(duration, c["end"] + 0.35), 2),
                        "title": c["title"], "title_tr": title_tr, "why": c.get("why", ""), "ai": bool(c.get("ai")),
                        "score": round(c["score"], 2), "parts": c.get("parts", {}), "rows": rr})
            job["progress"] = 0.9 + 0.09 * (k + 1) / max(1, len(chosen))
        job.update(status="done", progress=1.0, highlights=out, source=lang, caption_lang=cap)
    except Exception as exc:
        traceback.print_exc()
        job.update(status="cancelled" if job.get("cancel") else "error", error=str(exc))
    finally:
        unload("llm", "emo")


@app.post("/api/projects/{pid}/highlights")
def highlights(pid: str, body: dict[str, Any]):
    pdir = project_dir(pid)
    m = read_project(pid)["media"].get(body.get("media") or "")
    if not m or not (m.get("hasAudio") or m.get("kind") == "audio") or m.get("kind") not in ("video", "audio"):
        raise HTTPException(400, "សូមជ្រើសវីដេអូដែលមានសំឡេងនិយាយ")
    job_id = new_id()
    JOBS[job_id] = {"id": job_id, "status": "running", "progress": 0.0, "stage": "audio"}
    threading.Thread(target=run_highlights, args=(job_id, pdir / m["file"], float(m.get("duration") or 0), body),
                     daemon=True).start()
    return {"job": job_id}


# ------------------------------------------------------------------ music & SFX library
@app.get("/api/audiolib")
def audiolib_list():
    import audiolib as AL
    items = [x for x in AL.load() if AL.path_of(x).exists()]
    for x in items:
        x.pop("cats", None)
    return {"items": items, "moods": AL.MOODS, "sfx_kinds": AL.SFX_KINDS}



DL_DIR = Path(os.environ.get("TEMP", tempfile.gettempdir())) / "opencode" / "studio_downloads"
DL_DIR.mkdir(parents=True, exist_ok=True)
_dl_cache: dict[str, dict[str, Any]] = {}


def _yt_dlp(args: list[str], timeout: int = 300) -> subprocess.CompletedProcess:
    exe = shutil.which("yt-dlp") or shutil.which("yt-dlp.exe") or "yt-dlp"
    return subprocess.run([exe, *args], capture_output=True, text=True, timeout=timeout)


def _has_yt_dlp_lib() -> bool:
    try:
        import yt_dlp  # noqa: F401
        return True
    except Exception:
        return False


DL_JOBS: dict[str, dict[str, Any]] = {}


def _run_download_job(job_id: str, url: str, start: float = 0.0, end: float = 0.0, only_part: bool = False) -> None:
    job = DL_JOBS[job_id]
    try:
        job["status"] = "running"
        job["progress"] = 1
        job["stage"] = "info"
        did = new_id()[:10]
        out = DL_DIR / f"{did}.mp4"

        # Prefer Python yt_dlp library (download manager style progress hooks)
        if _has_yt_dlp_lib():
            import yt_dlp

            def _hook(d):
                st = d.get("status")
                if st == "downloading":
                    total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                    downloaded = d.get("downloaded_bytes") or 0
                    pct = (downloaded * 100 / total) if total else 0.0
                    job.update({
                        "status": "running",
                        "stage": "download",
                        "progress": max(5, min(95, round(pct * 0.9 + 5, 1))),
                    })
                    if total: job["total"] = f"{total/1024/1024:.2f}MiB"
                    if downloaded: job["downloaded"] = f"{downloaded/1024/1024:.2f}MiB"
                    sp = d.get("speed")
                    if sp: job["speed"] = f"{sp/1024/1024:.2f}MiB/s"
                    eta = d.get("eta")
                    if eta is not None:
                        m, sec = divmod(int(eta), 60); h, m = divmod(m, 60)
                        job["eta"] = f"{h:02d}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"
                elif st == "finished":
                    job.update({"stage": "processing", "progress": 96})

            ydl_opts = {
                "format": "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/best",
                "merge_output_format": "mp4",
                "outtmpl": str(out.with_suffix(".%(ext)s")),
                "noplaylist": True,
                "quiet": True,
                "no_warnings": True,
                "progress_hooks": [_hook],
            }
            if only_part and (start > 0 or end > 0):
                try:
                    from yt_dlp.utils import download_range_func
                    end_v = end if end > 0 else float('inf')
                    ydl_opts["download_ranges"] = download_range_func(None, [(start, end_v)])
                    ydl_opts["force_keyframes_at_cuts"] = False
                    job["stage"] = "download (trim part)"
                except Exception:
                    pass
            try:
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    infoj = ydl.extract_info(url, download=True)
                    job["title"] = (infoj or {}).get("title") or "video"
                    if (infoj or {}).get("duration"): job["duration"] = float(infoj.get("duration") or 0)
                # yt-dlp may choose different ext; find result
                cand = list(DL_DIR.glob(f"{did}.*"))
                pick = None
                for c in cand:
                    if c.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}:
                        pick = c; break
                if not pick and cand: pick = cand[0]
                if not pick or not pick.exists():
                    raise RuntimeError("Download finished but file not found")
                if pick.suffix.lower() != ".mp4":
                    mp4 = DL_DIR / f"{did}.mp4"
                    run_ffmpeg(["-y", "-i", str(pick), "-c", "copy", "-movflags", "+faststart", str(mp4)])
                    pick = mp4
                out = pick
                dur = float((infoj or {}).get("duration") or ffprobe(out)["format"].get("duration") or 0)
                info = {"id": did, "url": url, "title": (infoj or {}).get("title") or "video", "duration": dur, "file": out.name, "partial": bool(only_part and (start>0 or end>0)), "req_start": start, "req_end": end}
                _dl_cache[did] = info
                job.update({"status": "done", "progress": 100, "result": info})
                return
            except Exception as lib_err:
                # fall through to subprocess/direct fallback
                job["lib_error"] = str(lib_err)[-500]
                job["progress"] = 2

        # Fallback: yt-dlp executable
        p = _yt_dlp(["--dump-single-json", "--no-playlist", "--no-warnings", url], timeout=120)
        if p.returncode != 0:
            # direct URL fallback (download direct media URL via ffmpeg)
            try:
                job["stage"] = "download (direct)"
                job["progress"] = 10
                probe = ffprobe(url)
                dur = float(probe.get("format", {}).get("duration") or 0)
                out = DL_DIR / f"{did}.mp4"
                job["title"] = Path(url.split("?")[0]).name or "video"
                cmd = ["-y"]
                if only_part and start > 0:
                    cmd += ["-ss", f"{start:.3f}"]
                cmd += ["-i", url]
                if only_part and end > 0:
                    t = max(0.1, end - (start if start > 0 else 0.0))
                    cmd += ["-t", f"{t:.3f}"]
                cmd += ["-c", "copy", "-movflags", "+faststart", str(out)]
                run_ffmpeg(cmd)
                if not out.exists():
                    raise RuntimeError("Direct download failed")
                job["progress"] = 97
                real_dur = float(ffprobe(out)["format"].get("duration") or 0)
                info = {"id": did, "url": url, "title": Path(url.split("?")[0]).name or "video", "duration": real_dur or dur, "file": out.name, "partial": bool(only_part and (start>0 or end>0))}
                _dl_cache[did] = info
                job.update({"status": "done", "progress": 100, "result": info})
                return
            except Exception:
                raise RuntimeError((p.stderr or p.stdout or job.get("lib_error") or "Cannot fetch video info")[-800:])
        import json as _json
        infoj = _json.loads(p.stdout)
        job["progress"] = 5
        job["stage"] = "download"
        job["title"] = infoj.get("title") or "video"
        exe = shutil.which("yt-dlp") or shutil.which("yt-dlp.exe") or "yt-dlp"
        cmd = [exe, "-f", "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/best", "--merge-output-format", "mp4",
               "--newline", "--no-playlist", "--no-warnings", "-o", str(out), url]
        if only_part and (start > 0 or end > 0):
            sec_end = str(end) if end > 0 else "inf"
            cmd = [exe, "-f", "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/best", "--merge-output-format", "mp4",
                   "--newline", "--no-playlist", "--no-warnings", "--download-sections", f"*{start}-{sec_end}", "-o", str(out), url]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        lines = []
        for line in (proc.stdout or []):
            lines.append(line)
            m = re.search(r"(\d+(?:\.\d+)?)%", line)
            if m:
                pct = float(m.group(1))
                job["progress"] = max(5, min(95, round(pct * 0.9 + 5, 1)))
                job["stage"] = "download"
                msize = re.search(r"of\s+~?\s*(\d+(?:\.\d+)?\s*[KMGTP]?i?B)", line, re.I)
                mspeed = re.search(r"at\s+([^\s]+/s)", line, re.I)
                meta = re.search(r"ETA\s+([0-9:]+)", line, re.I)
                mdled = re.search(r"(\d+(?:\.\d+)?\s*[KMGTP]?i?B)\s+/\s+", line, re.I)
                if msize: job["total"] = msize.group(1).strip()
                if mspeed: job["speed"] = mspeed.group(1).strip()
                if meta: job["eta"] = meta.group(1).strip()
                if mdled: job["downloaded"] = mdled.group(1).strip()
        rc = proc.wait(timeout=1200)
        if rc != 0 or not out.exists():
            job["progress"] = 10
            job["stage"] = "download (fallback)"
            cmd2 = [exe, "-f", "best", "--newline", "--no-playlist", "--no-warnings", "-o", str(out), url]
            proc2 = subprocess.Popen(cmd2, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
            for line in (proc2.stdout or []):
                lines.append(line)
                m = re.search(r"(\d+(?:\.\d+)?)%", line)
                if m:
                    pct = float(m.group(1))
                    job["progress"] = max(10, min(95, round(pct * 0.85 + 10, 1)))
                    msize = re.search(r"of\s+~?\s*(\d+(?:\.\d+)?\s*[KMGTP]?i?B)", line, re.I)
                    mspeed = re.search(r"at\s+([^\s]+/s)", line, re.I)
                    meta = re.search(r"ETA\s+([0-9:]+)", line, re.I)
                    if msize: job["total"] = msize.group(1).strip()
                    if mspeed: job["speed"] = mspeed.group(1).strip()
                    if meta: job["eta"] = meta.group(1).strip()
            rc2 = proc2.wait(timeout=1200)
            if rc2 != 0 or not out.exists():
                raise RuntimeError(("".join(lines[-20:]) or "Download failed")[-1200:])
        job["progress"] = 97
        job["stage"] = "probe"
        dur = float(infoj.get("duration") or ffprobe(out)["format"].get("duration") or 0)
        info = {"id": did, "url": url, "title": infoj.get("title") or "video", "duration": dur, "file": out.name, "partial": bool(only_part and (start>0 or end>0)), "req_start": start, "req_end": end}
        _dl_cache[did] = info
        job.update({"status": "done", "progress": 100, "result": info})
    except Exception as e:
        job.update({"status": "error", "error": str(e)[-1200:]})


@app.post("/api/download-info")
def download_info(body: dict[str, Any]):
    url = (body.get("url") or "").strip()
    if not (url.startswith("http://") or url.startswith("https://")):
        raise HTTPException(400, "Invalid URL")
    only_part = bool(body.get("only_part"))
    start = max(0.0, float(body.get("start") or 0.0))
    end = float(body.get("end") or 0.0)
    if only_part and end > 0 and end <= start:
        raise HTTPException(400, "End must be greater than Start")
    if not only_part:
        start, end = 0.0, 0.0
    job_id = new_id()
    DL_JOBS[job_id] = {"id": job_id, "status": "queued", "progress": 0, "stage": "start", "url": url, "only_part": only_part, "req_start": start, "req_end": end}
    threading.Thread(target=_run_download_job, args=(job_id, url, start, end, only_part), daemon=True).start()
    return {"job": job_id}


@app.get("/api/download-jobs/{job_id}")
def download_job(job_id: str):
    job = DL_JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Not found")
    return job


@app.get("/api/download-file/{did}")
def download_file(did: str):
    info = _dl_cache.get(did)
    if not info or not info.get("file"):
        raise HTTPException(404, "Not found")
    p = DL_DIR / info["file"]
    if not p.exists():
        raise HTTPException(404, "Not found")
    return FileResponse(p)


@app.post("/api/projects/{pid}/download-import")
def download_import(pid: str, body: dict[str, Any]):
    did = (body.get("download_id") or "").strip()
    info = _dl_cache.get(did)
    if not info or not info.get("file"):
        raise HTTPException(404, "Download not found")
    src = DL_DIR / info["file"]
    if not src.exists():
        raise HTTPException(404, "Downloaded file missing")
    start = max(0.0, float(body.get("start") or 0.0))
    end = float(body.get("end") or 0.0)
    dur = float(info.get("duration") or ffprobe(src)["format"].get("duration") or 0)
    if end <= 0 or end > dur:
        end = dur
    if end <= start:
        raise HTTPException(400, "Invalid trim range")
    pdir = project_dir(pid)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", (info.get("title") or "video"))[:50].strip("_") or "video"
    out = pdir / "media" / f"{new_id()[:6]}_{safe}.mp4"
    cmd = ["-y"]
    if start > 0:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(src), "-t", f"{max(0.1, end-start):.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-movflags", "+faststart", str(out)]
    run_ffmpeg(cmd)
    entry = analyze_media(pdir, out, out.name)
    project = read_project(pid)
    project["media"][entry["id"]] = entry
    (pdir / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"media": entry}

@app.get("/api/audiolib/file/{item_id}")
def audiolib_file(item_id: str):
    import audiolib as AL
    x = AL.get(item_id)
    if not x or not AL.path_of(x).exists():
        raise HTTPException(404, "not found")
    return FileResponse(AL.path_of(x))


@app.post("/api/audiolib/search")
def audiolib_search(body: dict[str, Any]):
    import audiolib as AL
    q = (body.get("q") or "").strip()
    kind = "sfx" if body.get("kind") == "sfx" else "music"
    if not q:
        raise HTTPException(400, "សូមវាយពាក្យស្វែងរក (ខ្មែរ ឬ English ឧ. ភ្លេងសប្បាយ, ទះដៃ, piano)")
    import khsearch as KS
    tr = KS.to_english(q)  # Khmer words -> English (Commons describes its files in English)
    q_en = " ".join(w for w in tr["en"].split() if w not in ("music", "song", "sound")) or tr["en"]
    try:
        return {"results": AL.search_online(q_en, kind, 30), "query_en": q_en if tr["via"] != "none" else "",
                "unknown": tr["unknown"]}
    except Exception as exc:
        raise HTTPException(502, f"ភ្ជាប់ Wikimedia Commons មិនបាន: {exc}")


# ------------------------------------------------------------------ 🖼 free photo library (Wikimedia Commons)
@app.post("/api/stock/search")
def stock_search(body: dict[str, Any]):
    """Photos for a Khmer or English query (licence-checked, best first)."""
    import khsearch as KS
    import stock as ST
    q = str(body.get("q") or "").strip()
    if not q:
        raise HTTPException(400, "សូមវាយពាក្យស្វែងរក")
    tr = KS.to_english(q)
    results, seen = [], set()
    try:
        for sub in ST.queries(tr["en"]) or [tr["en"]]:
            for x in ST.search(sub, limit=30):
                if x["url"] not in seen:
                    seen.add(x["url"])
                    results.append(x)
            if len(results) >= 24:
                break
    except Exception as exc:
        raise HTTPException(502, f"ភ្ជាប់ Wikimedia Commons មិនបាន: {exc}")
    have = {x.get("page") for x in ST.downloaded()}
    for x in results:
        x["have"] = x["page"] in have
    return {"results": results[:36], "query_en": tr["en"] if tr["via"] != "none" else "", "unknown": tr["unknown"]}


@app.get("/api/stock")
def stock_list():
    import stock as ST
    return {"items": ST.downloaded()}


@app.get("/api/stock/file/{name}")
def stock_file(name: str):
    import stock as ST
    p = ST.DIR / Path(name).name
    if not p.exists():
        raise HTTPException(404, "not found")
    return FileResponse(p)


@app.post("/api/projects/{pid}/stock")
def stock_add(pid: str, body: dict[str, Any]):
    """Download (once) a photo and add it to the project's media, with its licence and credit."""
    import stock as ST
    pdir = project_dir(pid)
    if body.get("file"):
        src = ST.DIR / Path(str(body["file"])).name
        if not src.exists():
            raise HTTPException(404, "រកមិនឃើញរូប")
        x = ST.info(src)
    else:
        item = {k: body.get(k) for k in ("title", "url", "page", "license", "artist", "credit", "width", "height")}
        if not item["url"] or not str(item["url"]).startswith(("https://upload.wikimedia.org/", "https://thumb.wikimedia.org/")):
            raise HTTPException(400, "Bad picture URL")
        try:
            src = ST.download(item)
        except Exception as exc:
            raise HTTPException(502, f"ទាញយករូបមិនបាន: {exc}")
        x = item
    dst = pdir / "media" / f"stock_{src.name}"
    if not dst.exists():
        shutil.copy2(src, dst)
    m = analyze_media(pdir, dst, f"🖼 {x.get('title') or src.stem}"[:60])
    m["stock"] = {k: x.get(k) for k in ("page", "license", "artist")}
    if x.get("credit"):
        m["credit"] = x["credit"]
    return {"media": m}


@app.post("/api/kh2en")
def kh2en(body: dict[str, Any]):
    """Khmer search words -> English (dictionary first; the translator only when mt is true)."""
    import khsearch as KS
    return KS.to_english(str(body.get("q") or ""), bool(body.get("mt", False)))


def run_audiolib_download(job_id: str, items: list[dict[str, Any]], starter: bool) -> None:
    import audiolib as AL
    job = JOBS[job_id]
    added: list[dict[str, Any]] = []
    try:
        if starter:
            res = AL.starter_pack(job, added.append)
        else:
            failed = 0
            job["total"] = len(items)
            for i, it in enumerate(items):
                if job.get("cancel"):
                    break
                job.update(done=i, current=it.get("title", "")[:50], progress=i / max(1, len(items)))
                try:
                    hint = [it["mood"]] if it.get("mood") in AL.MOODS else []
                    added.append(AL.download(it, hint, job))
                except Exception:
                    traceback.print_exc()
                    failed += 1
            res = {"added": len(added), "failed": failed}
        job.update(status="cancelled" if job.get("cancel") else "done", progress=1.0, result=res, items=added)
    except Exception as exc:
        traceback.print_exc()
        job.update(status="error", error=str(exc), items=added)


@app.post("/api/audiolib/download")
def audiolib_download(body: dict[str, Any]):
    starter = bool(body.get("starter"))
    items = [i for i in (body.get("items") or []) if str(i.get("url", "")).startswith("https://upload.wikimedia.org/")]
    if not starter and not items:
        raise HTTPException(400, "គ្មានឯកសារត្រូវទាញយក")
    job_id = new_id()
    JOBS[job_id] = {"id": job_id, "status": "running", "progress": 0.0, "done": 0, "total": len(items)}
    threading.Thread(target=run_audiolib_download, args=(job_id, items, starter), daemon=True).start()
    return {"job": job_id}


@app.post("/api/audiolib/upload")
def audiolib_upload(files: list[UploadFile] = File(...), kind: str = Form("music")):
    import audiolib as AL
    out, errors = [], []
    tmpdir = AL.LIB / "tmp"
    tmpdir.mkdir(parents=True, exist_ok=True)
    for up in files:
        name = Path(up.filename or "audio").name
        tmp = tmpdir / f"up_{new_id()[:8]}{Path(name).suffix}"
        with open(tmp, "wb") as f:
            shutil.copyfileobj(up.file, f)
        try:
            out.append(AL.add_own(tmp, name, "sfx" if kind == "sfx" else "music"))
        except Exception as exc:
            errors.append(f"{name}: {exc}")
        finally:
            tmp.unlink(missing_ok=True)
    return {"items": out, "errors": errors}


@app.patch("/api/audiolib/{item_id}")
def audiolib_update(item_id: str, body: dict[str, Any]):
    import audiolib as AL
    fields = {}
    if isinstance(body.get("moods"), list):
        fields["moods"] = [m for m in body["moods"] if m in AL.MOODS][:5]
    if body.get("sfx") in AL.SFX_KINDS:
        fields["sfx"] = body["sfx"]
    if "fav" in body:
        fields["fav"] = bool(body["fav"])
    if body.get("title"):
        fields["title"] = str(body["title"])[:90]
    x = AL.update(item_id, **fields)
    if not x:
        raise HTTPException(404, "not found")
    return x


@app.delete("/api/audiolib/{item_id}")
def audiolib_delete(item_id: str):
    import audiolib as AL
    if not AL.remove(item_id):
        raise HTTPException(404, "not found")
    return {"ok": True}


def audiolib_to_project(pdir: Path, x: dict[str, Any]) -> dict[str, Any]:
    """Put a library file into the project's media (hard link: no copy) -> media entry."""
    import audiolib as AL
    src = AL.path_of(x)
    dst = pdir / "media" / f"lib_{x['id']}{src.suffix}"
    if not dst.exists():
        try:
            os.link(src, dst)
        except OSError:
            shutil.copy2(src, dst)
    icon = "🎵" if x["kind"] == "music" else "🔊"
    m = analyze_media(pdir, dst, f"{icon} {x['title']}"[:60])
    m["lib"] = {"id": x["id"], "kind": x["kind"], "moods": x.get("moods", []), "sfx": x.get("sfx")}
    if x.get("credit"):
        m["credit"] = x["credit"]
    return m


@app.post("/api/projects/{pid}/audiolib")
def audiolib_add(pid: str, body: dict[str, Any]):
    """Add a library track to the project; or {moods, min_dur} = let the AI choose music for a mood."""
    import audiolib as AL
    pdir = project_dir(pid)
    if body.get("id"):
        x = AL.get(body["id"])
    else:
        moods = list(body.get("moods") or [])
        if body.get("label"):
            moods = AL.LABEL_MOODS.get(str(body["label"]).strip().lower(), []) + moods
        x = AL.pick_music(moods or ["happy"], float(body.get("min_dur") or 0), set(body.get("avoid") or []))
    if not x or not AL.path_of(x).exists():
        raise HTTPException(404, "បណ្ណាល័យភ្លេងនៅទទេ — សូមបើក 🎵 ភ្លេង/SFX ហើយទាញយកកញ្ចប់ចាប់ផ្តើម")
    return {"media": audiolib_to_project(pdir, x), "item": x}


@app.get("/api/projects/{pid}")
def get_project(pid: str):
    return read_project(pid)


@app.put("/api/projects/{pid}")
def save_project(pid: str, body: dict[str, Any]):
    write_project(pid, body)
    return {"ok": True, "saved": time.time()}


@app.delete("/api/projects/{pid}")
def delete_project(pid: str):
    shutil.rmtree(project_dir(pid))
    return {"ok": True}


@app.post("/api/projects/{pid}/media")
def upload_media(pid: str, files: list[UploadFile] = File(...)):
    pdir = project_dir(pid)
    (pdir / "media").mkdir(exist_ok=True)
    added, subtitles, errors = [], [], []
    for up in files:
        orig = up.filename or "file"
        ext = Path(orig).suffix.lower()
        try:
            if ext == ".srt":
                text = up.file.read().decode("utf-8-sig", errors="replace")
                subtitles.extend(parse_srt(text))
                continue
            if ext not in IMAGE_EXTS | VIDEO_EXTS | AUDIO_EXTS:
                raise RuntimeError(f"Unsupported file type {ext}")
            dst = pdir / "media" / f"{new_id()[:6]}_{safe_name(orig)}"
            with dst.open("wb") as fh:
                shutil.copyfileobj(up.file, fh, 1024 * 1024)
            added.append(analyze_media(pdir, dst, orig))
        except Exception as exc:
            traceback.print_exc()
            errors.append(f"{orig}: {exc}")
    return {"media": added, "subtitles": subtitles, "errors": errors}


# ------------------------------------------------------------------ TTS
def get_model(model_id: str, device: str):
    from khmer_tts import load_voxcpm_model
    key = (model_id, device)
    if key not in _model_cache:
        _model_cache.clear()
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass
        _model_cache[key] = load_voxcpm_model(model_id=model_id, device=device, optimize=False)
    return _model_cache[key]


def ref_wav_path(src: Path) -> str:
    """Voice-clone samples may be mp3/m4a/webm (microphone recording): give VoxCPM2 a mono WAV."""
    if src.suffix.lower() == ".wav":
        return str(src)
    dst = src.parent.parent / "cache" / f"ref_{src.stem}.wav"
    if not dst.exists() or dst.stat().st_mtime < src.stat().st_mtime:
        run_ffmpeg(["-i", str(src), "-vn", "-ac", "1", "-ar", "48000", str(dst)])
    return str(dst)


# ------------------------------------------------------------------ voice library (named speakers)
VOICE_LIB = ROOT_DIR / "resources" / "voice_library.json"     # shipped speakers (editable)
VOICE_DIR = ROOT_DIR / "resources" / "voices"                 # user speakers + locked samples
VOICE_USER = VOICE_DIR / "user_voices.json"
GENDERS = {"female", "male"}
AGES = {"child", "young", "adult", "senior"}
LOCK_TEXT = "សួស្ដី ខ្ញុំឈ្មោះ {name}។ ខ្ញុំរីករាយណាស់ ដែលបានអានអត្ថបទជូនលោកអ្នកនៅថ្ងៃនេះ។"
_voice_lock = threading.Lock()


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def voice_sample_path(vid: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_\-]+", vid or ""):
        raise HTTPException(400, "Bad voice id")
    return VOICE_DIR / f"{vid}.wav"


def list_voices() -> list[dict[str, Any]]:
    out = []
    for v in _read_json(VOICE_LIB, []):
        out.append({**v, "builtin": True})
    for v in _read_json(VOICE_USER, []):
        out.append({**v, "builtin": False})
    for v in out:
        p = voice_sample_path(v["id"])
        v["locked"] = p.exists()
        v["sample_v"] = int(p.stat().st_mtime) if p.exists() else 0
    return out


def get_voice(vid: str) -> dict[str, Any]:
    for v in list_voices():
        if v["id"] == vid:
            return v
    raise HTTPException(400, f"រកមិនឃើញអ្នកអាន '{vid}' (voice not found)")


def save_user_voices(voices: list[dict[str, Any]]) -> None:
    VOICE_DIR.mkdir(parents=True, exist_ok=True)
    keep = ("id", "name", "gender", "age", "desc", "note", "cloned", "created", "popular")
    tmp = VOICE_USER.with_suffix(".tmp")
    tmp.write_text(json.dumps([{k: v[k] for k in keep if k in v} for v in voices], ensure_ascii=False, indent=1),
                   encoding="utf-8")
    os.replace(tmp, VOICE_USER)


@app.get("/api/voices")
def voices_get():
    return {"voices": list_voices()}


@app.post("/api/voices")
def voices_save(body: dict[str, Any]):
    """Create or edit one of your own speakers (shipped ones are duplicated, not changed)."""
    name = (body.get("name") or "").strip()[:40]
    if not name:
        raise HTTPException(400, "សូមដាក់ឈ្មោះអ្នកអាន")
    gender = body.get("gender") if body.get("gender") in GENDERS else "female"
    age = body.get("age") if body.get("age") in AGES else "adult"
    desc = re.sub(r"[()]", "", (body.get("desc") or "").strip())[:300]
    with _voice_lock:
        users = _read_json(VOICE_USER, [])
        vid = body.get("id") or ""
        cur = next((v for v in users if v["id"] == vid), None)
        if cur is None:
            cur = {"id": f"u_{new_id()[:8]}", "created": time.time()}
            users.append(cur)
        cur.update(name=name, gender=gender, age=age, desc=desc, note=(body.get("note") or "").strip()[:120])
        save_user_voices(users)
    return get_voice(cur["id"])


@app.delete("/api/voices/{vid}")
def voices_delete(vid: str):
    with _voice_lock:
        users = _read_json(VOICE_USER, [])
        if not any(v["id"] == vid for v in users):
            raise HTTPException(400, "អាចលុបបានតែអ្នកអានដែលអ្នកបង្កើត")
        save_user_voices([v for v in users if v["id"] != vid])
        voice_sample_path(vid).unlink(missing_ok=True)
    return {"ok": True}


@app.get("/api/voices/{vid}/sample")
def voices_sample(vid: str):
    p = voice_sample_path(vid)
    if not p.exists():
        raise HTTPException(404, "No sample")
    return FileResponse(p, media_type="audio/wav", headers={"Cache-Control": "no-store"})


@app.delete("/api/voices/{vid}/sample")
def voices_unlock(vid: str):
    get_voice(vid)
    voice_sample_path(vid).unlink(missing_ok=True)
    return get_voice(vid)


@app.post("/api/voices/{vid}/lock")
def voices_lock(vid: str, body: dict[str, Any] | None = None):
    """Design the voice from its description once and keep that audio as its fixed sample.

    Voice design varies a little on every run; cloning from one kept sample makes the speaker
    sound the same in every sentence, every project. Call again for a different take.
    """
    import soundfile as sf
    from khmer_tts import build_prompt_text, trim_silence
    body = body or {}
    v = get_voice(vid)
    with _tts_lock:
        model = get_model(body.get("model") or "openbmb/VoxCPM2", body.get("device") or "auto")
        sr = getattr(getattr(model, "tts_model", None), "sample_rate", 48000)
        style = ", ".join(x for x in (v.get("desc"), "clear, natural, steady neutral reading") if x)
        wav = model.generate(text=build_prompt_text(LOCK_TEXT.format(name=v["name"]), style), cfg_value=2.0,
                             inference_timesteps=12)
        wav = trim_silence(np.asarray(wav, dtype=np.float32).squeeze(), sr)
    VOICE_DIR.mkdir(parents=True, exist_ok=True)
    sf.write(str(voice_sample_path(vid)), wav, sr)
    return get_voice(vid)


@app.post("/api/voices/{vid}/upload")
def voices_upload(vid: str, file: UploadFile = File(...)):
    """Use a real recording (5–15 s) as this speaker's voice (voice cloning)."""
    get_voice(vid)
    VOICE_DIR.mkdir(parents=True, exist_ok=True)
    ext = Path(file.filename or "x.wav").suffix.lower() or ".wav"
    tmp = VOICE_DIR / f"_up_{new_id()[:6]}{ext}"
    with tmp.open("wb") as fh:
        shutil.copyfileobj(file.file, fh)
    try:
        dur = float(ffprobe(tmp)["format"].get("duration") or 0)
        if dur < 2:
            raise HTTPException(400, "សំណាកខ្លីពេក (ត្រូវការ ៥–១៥ វិនាទី)")
        # mono 48 kHz, at most 20 s (longer samples do not help and slow every sentence down)
        run_ffmpeg(["-i", str(tmp), "-vn", "-ac", "1", "-ar", "48000", "-t", "20", str(voice_sample_path(vid))])
    finally:
        tmp.unlink(missing_ok=True)
    with _voice_lock:
        users = _read_json(VOICE_USER, [])
        for u in users:
            if u["id"] == vid:
                u["cloned"] = True
        save_user_voices(users)
    return get_voice(vid)


@app.post("/api/projects/{pid}/media-to-voices")
def media_to_voices(pid: str, body: dict[str, Any]):
    """Create voice-library speakers from project audio media (clone sample = media file).
    Auto-names from file name; skips names that already exist. Supports optional trim (start/end)."""
    pdir = project_dir(pid)
    project = read_project(pid)
    raw_items = body.get("items") or []
    if not raw_items:
        ids = body.get("media_ids") or []
        if body.get("all_audio"):
            ids = [m["id"] for m in project["media"].values() if m.get("kind") == "audio" or m.get("hasAudio")]
        raw_items = [{"id": x} for x in ids]
    # preserve order, unique
    seen = set()
    items = []
    for it in raw_items:
        mid = (it or {}).get("id")
        key = (mid, it.get("start"), it.get("end"))
        if not mid or key in seen:
            continue
        seen.add(key)
        items.append({"id": mid, "start": it.get("start"), "end": it.get("end"), "name": it.get("name")})
    if not items:
        raise HTTPException(400, "No audio media selected")
    created, skipped = [], []
    with _voice_lock:
        users = _read_json(VOICE_USER, [])
        existing_names = {str(v.get("name", "")).strip().lower() for v in list_voices()}
        existing_ids = {str(v.get("id", "")) for v in list_voices()}
        for it in items:
            mid = it["id"]
            try:
                m = project["media"].get(mid)
                if not m or not (m.get("kind") == "audio" or m.get("hasAudio")):
                    skipped.append({"id": mid, "reason": "not-audio"})
                    continue
                src = pdir / m["file"]
                if not src.exists():
                    skipped.append({"id": mid, "reason": "missing"})
                    continue
                base = Path(it.get("name") or m.get("name") or src.stem).stem
                name = re.sub(r"[_\-]+", " ", base).strip()[:40] or f"Voice {mid[:4]}"
                key = name.lower()
                if key in existing_names:
                    skipped.append({"id": mid, "name": name, "reason": "exists"})
                    continue
                vid = "u_" + re.sub(r"[^a-z0-9]+", "_", key).strip("_")[:24]
                if not vid or vid == "u_":
                    vid = f"u_{new_id()[:8]}"
                base_vid = vid
                n = 2
                while vid in existing_ids or voice_sample_path(vid).exists():
                    vid = f"{base_vid}_{n}"
                    n += 1
                src_dur = float(m.get("duration") or ffprobe(src)["format"].get("duration") or 0)
                start_t = max(0.0, float(it.get("start") or 0.0))
                end_t = float(it.get("end") or 0.0)
                if end_t <= 0 or end_t > src_dur:
                    end_t = src_dur
                if end_t - start_t < 1:
                    start_t, end_t = 0.0, min(src_dur, 20.0)
                if end_t - start_t < 1:
                    skipped.append({"id": mid, "name": name, "reason": "too-short"})
                    continue
                if end_t - start_t > 20:
                    end_t = start_t + 20
                VOICE_DIR.mkdir(parents=True, exist_ok=True)
                trim_dur = max(1.0, end_t - start_t)
                cmd = ["-y"]
                if start_t > 0:
                    cmd += ["-ss", f"{start_t:.3f}"]
                cmd += ["-i", str(src), "-t", f"{trim_dur:.3f}", "-vn", "-ac", "1", "-ar", "48000", str(voice_sample_path(vid))]
                run_ffmpeg(cmd)
                entry = {"id": vid, "name": name, "gender": "male", "age": "adult",
                         "desc": f"Cloned from media: {name}", "note": "Auto-imported from Media", "cloned": True, "created": time.time()}
                users.append(entry)
                existing_names.add(key)
                existing_ids.add(vid)
                created.append({"media_id": mid, "name": name, "id": vid})
            except Exception as e:
                skipped.append({"id": mid, "reason": str(e)})
        save_user_voices(users)
    # return fresh voice objects
    voices_by_id = {v["id"]: v for v in list_voices()}
    for c in created:
        c["voice"] = voices_by_id.get(c["id"])
    return {"created": created, "skipped": skipped}

TTS_KEYS = ("text", "preset", "style", "voice", "model", "device", "cfg", "steps", "pause_ms", "max_chars",
            "ref_media", "ref_text", "speak_numbers", "prosody", "verify", "lang_mode", "lang_split")
SPEAKER_RE = re.compile(r"^\s*([^:៖\n]{1,30}?)\s*[:៖]\s*(.+)$")


def parse_dialogue(text: str) -> list[tuple[str | None, str]]:
    """'Name: words' lines -> [(speaker, text)]; lines without a name continue the previous speaker."""
    out: list[tuple[str | None, str]] = []
    for line in re.sub(r"\r\n?", "\n", text).split("\n"):
        if not line.strip():
            continue
        m = SPEAKER_RE.match(line)
        if m and not re.search(r"https?$|\d$", m.group(1)):
            out.append((m.group(1).strip(), m.group(2).strip()))
        elif out:
            out[-1] = (out[-1][0], f"{out[-1][1]} {line.strip()}")
        else:
            out.append((None, line.strip()))
    return out


def _run_tts_batch(job_id: str, pid: str, pdir: Path, body: dict[str, Any], ref_wav: str | None) -> None:
    import soundfile as sf
    job = JOBS[job_id]
    text = body["text"].strip()
    presets = [p for p in (body.get("presets") or []) if p] or [body.get("preset") or ""]
    voices = [v for v in (body.get("voices") or []) if v] or [None]
    base = {k: v for k, v in body.items() if k not in ("voices", "presets", "cast", "dialogue")}
    short = re.sub(r"\s+", " ", text)
    results = []
    try:
        if body.get("dialogue"):
            # one audio file: every line read by its speaker, in order
            lines = parse_dialogue(text)
            cast = body.get("cast") or {}
            names = {v["name"].strip().lower(): v["id"] for v in list_voices()}
            parts, segs, cursor, sr = [], [], 0.0, 48000
            pause = int(body.get("line_pause_ms", 450))
            job.update(total=len(lines))
            for i, (who, words) in enumerate(lines):
                if job.get("cancel"):
                    break
                vid = cast.get(who or "") or names.get((who or "").lower()) or voices[0]
                # each line gets its share of the bar; synthesize() fills it sentence by sentence
                job.update(stage="tts", done=i, current=f"{who or '—'}: {words[:30]}",
                           span=(i / len(lines), (i + 1) / len(lines)), progress=i / len(lines))
                audio, sr, s = synthesize(words, {**base, "preset": presets[0], "voice": vid, "style": ""},
                                          None if vid else ref_wav, job)
                for x in s:
                    segs.append({"start": round(x["start"] + cursor, 3), "end": round(x["end"] + cursor, 3),
                                 "text": x["text"], "speaker": who})
                parts.append(audio)
                cursor += audio.shape[0] / sr
                if i < len(lines) - 1:
                    parts.append(np.zeros(int(sr * pause / 1000), dtype=np.float32))
                    cursor += pause / 1000
            if parts and not job.get("cancel"):
                dst = pdir / "media" / f"{new_id()[:6]}_dialogue.wav"
                sf.write(str(dst), np.concatenate(parts), sr)
                entry = analyze_media(pdir, dst, f"🎭 {short[:22]}")
                results.append({"media": entry, "segments": segs, "voice": None, "preset": presets[0], "dialogue": True})
        else:
            combos = [(v, p) for v in voices for p in presets][:16]
            job.update(total=len(combos))
            vnames = {v["id"]: v["name"] for v in list_voices()}
            plabels = {}
            try:
                from khmer_tts import load_presets
                plabels = {k: p.get("label", k) for k, p in load_presets().items()}
            except Exception:
                pass
            for i, (vid, pre) in enumerate(combos):
                if job.get("cancel"):
                    break
                label = " · ".join(x for x in (vnames.get(vid or "", ""), plabels.get(pre, pre)) if x)
                job.update(stage="tts", done=i, current=label,  # each voice/style gets its share of the bar
                           span=(i / len(combos), (i + 1) / len(combos)), progress=i / len(combos))
                params = {**base, "preset": pre, "voice": vid}
                if len(presets) > 1 or vid:
                    params["style"] = ""  # use each style's own description
                audio, sr, segs = synthesize(text, params, None if vid else ref_wav, job)
                dst = pdir / "media" / f"{new_id()[:6]}_voice.wav"
                sf.write(str(dst), audio, sr)
                entry = analyze_media(pdir, dst, f"🎙 {label or short[:24]}")
                entry["tts"] = {k: params.get(k) for k in TTS_KEYS if params.get(k) not in (None, "")}
                results.append({"media": entry, "segments": segs, "voice": vid, "preset": pre, "label": label})
        job.update(status="cancelled" if job.get("cancel") else "done", progress=1.0, results=results,
                   done=len(results))
    except Exception as exc:
        traceback.print_exc()
        job.update(status="error", error=str(exc), results=results)


@app.post("/api/projects/{pid}/tts-batch")
def tts_batch(pid: str, body: dict[str, Any]):
    """Several voices and/or styles at once (one file each), or a multi-speaker dialogue (one file)."""
    pdir = project_dir(pid)
    if not (body.get("text") or "").strip():
        raise HTTPException(400, "Empty text")
    for v in body.get("voices") or []:
        if v:
            get_voice(v)
    ref_wav = None
    if body.get("ref_media"):
        m = read_project(pid)["media"].get(body["ref_media"])
        if not m:
            raise HTTPException(400, "រកមិនឃើញសំណាកសំឡេង Clone (Voice sample not found in project)")
        ref_wav = ref_wav_path(pdir / m["file"])
    job_id = new_id()
    JOBS[job_id] = {"id": job_id, "status": "running", "progress": 0.0, "stage": "tts", "done": 0, "total": 1}
    threading.Thread(target=_run_tts_batch, args=(job_id, pid, pdir, body, ref_wav), daemon=True).start()
    return {"job": job_id}


def synthesize(text: str, body: dict[str, Any], ref_wav: str | None = None,
               job: dict[str, Any] | None = None) -> tuple[np.ndarray, int, list[dict[str, Any]]]:
    """Khmer TTS for `text` -> (audio, sample rate, [{start, end, text}] per sentence).

    body: preset, style, cfg, steps, pause_ms, max_chars, model, device, ref_text,
    speak_numbers (write digits as Khmer words for the voice; captions keep the digits),
    prosody (default on: khprosody — whole sentences in one breath, cut only at phrase breaks, pauses by
    punctuation, ៗ / ។ល។ / dates / money read right; max_chars then only sizes the captions),
    gen_chars (longest piece read in one breath, 160), verify (0 = off; 2-3 = takes per piece, Whisper-Khmer
    listens and the clearest one is kept).
    A job dict with "cancel" set stops between sentences.
    """
    from khmer_tts import build_prompt_text, load_presets, split_khmer_sentences, trim_silence

    preset = load_presets().get(body.get("preset") or "", {})
    style = (body.get("style") or preset.get("style") or "").strip() or None
    cfg = float(body.get("cfg") or preset.get("cfg_value", 2.0))
    steps = int(body.get("steps") or preset.get("inference_timesteps", 10))
    pause = int(body.get("pause_ms", preset.get("pause_ms", 250)))
    max_chars = int(body.get("max_chars", 45))
    ref_text = (body.get("ref_text") or "").strip() or None
    # named speaker from the voice library: its locked sample gives the same voice every time;
    # without a sample, its description (gender, age, timbre) is put in front of the style
    voice = get_voice(body.get("voice")) if body.get("voice") else None
    if voice and not ref_wav:
        sample = voice_sample_path(voice["id"])
        if sample.exists():
            ref_wav, ref_text = str(sample), None
        else:
            style = ", ".join(x for x in (voice.get("desc"), style) if x)
    # pronunciation dictionary first (Pali words...), then the language policy, then digits as words;
    # captions keep the written text. lang_mode: "auto" (smart) | "native" | "khmer" — see langmix.py
    import langmix
    import lexicon
    lang_mode = str(body.get("lang_mode") or "auto").strip().lower()
    lex = (lambda s: lexicon.apply(s, lang_mode=lang_mode)) if body.get("lexicon", True) is not False else (lambda s: s)
    # lang_split: a sentence that mixes languages is generated piece by piece (langmix.voice_pieces)
    lang_split = bool(body.get("lang_split"))
    spoken = lex
    if body.get("speak_numbers"):
        spoken = lambda s: langmix.numbers(lex(s), lang_mode)  # noqa: E731

    with _tts_lock:
        if job is not None:
            job["loading"] = True  # first use loads VoxCPM2 onto the GPU (1-3 min)
        try:
            model = get_model(body.get("model") or "openbmb/VoxCPM2", body.get("device") or "auto")
        finally:
            if job is not None:
                job["loading"] = False
        sr = getattr(getattr(model, "tts_model", None), "sample_rate", 48000)
        prosody =body.get("prosody", True) is not False
        verify = max(0, min(4, int(body.get("verify") or 0)))
        if prosody:
            import khprosody as KP
            from docvideo import split_caption_units
            units = KP.plan(text, int(body.get("gen_chars") or 160))
        else:
            units = [{"text": c, "brk": "sentence"} for c in split_khmer_sentences(text, max_chars=max_chars)]
            if units:
                units[-1]["brk"] = "end"
        segs, parts, cursor = [], [], 0.0
        span = job.get("span") if job is not None else None  # this call's slice of the job's overall progress
        for i, u in enumerate(units):
            if job is not None and job.get("cancel"):
                break
            if job is not None:
                job.update(unit=i + 1, units=len(units), unit_text=u["text"][:80])
                if span:
                    job["progress"] = span[0] + (span[1] - span[0]) * i / max(1, len(units))
            say = KP.speakable(u["text"], u["brk"], spoken) if prosody else spoken(u["text"])
            if not say.strip():
                continue
            # VoxCPM2 "controllable cloning": a reference voice still follows the style instruction;
            # only continuation mode (sample + its transcript) cannot take one
            kw: dict[str, Any] = {"text": build_prompt_text(say, None if (ref_wav and ref_text) else style),
                                  "cfg_value": cfg, "inference_timesteps": steps}
            if ref_wav:
                kw["reference_wav_path"] = ref_wav
                if ref_text:
                    kw["prompt_wav_path"] = ref_wav
                    kw["prompt_text"] = ref_text
            pieces = langmix.voice_pieces(say) if lang_split else []
            if len(pieces) > 1:
                # each language read on its own (same voice) so English sounds English, Khmer sounds Khmer;
                # Whisper-Khmer only judges the Khmer pieces
                out_p: list[np.ndarray] = []
                for p in pieces:
                    kw_p = {**kw, "text": build_prompt_text(p["text"], None if (ref_wav and ref_text) else style)}
                    if prosody:
                        w = _best_take(model, kw_p, p["text"], sr, verify if p["lang"] == "km" else 0, job)
                    else:
                        w = trim_silence(np.asarray(model.generate(**kw_p), dtype=np.float32).squeeze(), sr)
                    if out_p:
                        out_p.append(np.zeros(int(sr * 0.06), dtype=np.float32))
                    out_p.append(w)
                wav = np.concatenate(out_p)
            elif prosody:
                wav = _best_take(model, kw, say, sr, verify, job)
            else:
                wav = trim_silence(np.asarray(model.generate(**kw), dtype=np.float32).squeeze(), sr)
            d = wav.shape[0] / sr
            if prosody:
                segs += split_caption_units(u["text"], round(cursor, 3), round(cursor + d, 3), max_chars) or \
                    [{"start": round(cursor, 3), "end": round(cursor + d, 3), "text": u["text"]}]
            else:
                segs.append({"start": round(cursor, 3), "end": round(cursor + d, 3), "text": u["text"]})
            parts.append(wav)
            cursor += d
            if span:
                job["progress"] = span[0] + (span[1] - span[0]) * (i + 1) / max(1, len(units))
            gap = (KP.pause_after(u["brk"], pause) if prosody else (pause if u["brk"] != "end" else 0))
            if gap > 0 and i < len(units) - 1:
                parts.append(np.zeros(int(sr * gap / 1000), dtype=np.float32))
                cursor += gap / 1000
    audio = np.concatenate(parts) if parts else np.zeros(int(sr * 0.2), dtype=np.float32)
    return audio, sr, segs


def _asr_score(wav: np.ndarray, sr: int, said: str) -> float:
    """How well Whisper-Khmer understands a take (0..1, Khmer character similarity to the text read)."""
    import librosa
    from translate import km_similarity
    a16 = librosa.resample(wav.astype(np.float32), orig_sr=sr, target_sr=16000)
    with _asr_lock:
        asr = get_asr(ASR_MODELS[0])
        heard = asr({"raw": a16, "sampling_rate": 16000}).get("text", "")
    clean = lambda t: re.sub(r"[\s\u200b,.?!។៕…]", "", t)  # noqa: E731
    return km_similarity(clean(heard), clean(said))


def _best_take(model, kw: dict[str, Any], said: str, sr: int, verify: int, job: dict[str, Any] | None) -> np.ndarray:
    """Generate one piece; a take that is far too fast/slow or has a long gap is made again (once).
    With verify=N, N takes are made and Whisper-Khmer keeps the clearest (stops early at 0.92)."""
    import khprosody as KP
    from khmer_tts import trim_silence
    best, best_score = None, -9.0
    tries = verify if verify >= 2 else 2
    for k in range(tries):
        if k and job is not None and job.get("cancel"):
            break
        wav = trim_silence(np.asarray(model.generate(**kw), dtype=np.float32).squeeze(), sr)
        chk = KP.check_take(wav, sr, said)
        score = 0.0 if chk["ok"] else -0.5 - abs(chk["rate"] - 4.5) / 10
        if verify >= 2:
            try:
                score += _asr_score(wav, sr, said)
            except Exception:
                traceback.print_exc()
                verify = 0  # no ASR: fall back to the rate check
        if k:
            print(f"[tts] retake {k}: {chk} score {score:.2f} (best {best_score:.2f})")
        if score > best_score:
            best, best_score = wav, score
        if job is not None:
            job["retakes"] = job.get("retakes", 0) + (1 if k else 0)
        if (verify < 2 and chk["ok"]) or (verify >= 2 and best_score >= 0.92):
            break
    if job is not None and verify >= 2:  # how well Whisper-Khmer understood the kept take
        job.setdefault("take_scores", []).append(max(0.0, min(1.0, best_score)))
        job["last_score"] = round(max(0.0, min(1.0, best_score)), 3)
    return best


# ------------------------------------------------------------------ pronunciation dictionary
@app.get("/api/lexicon")
def lexicon_get():
    import lexicon
    return lexicon.load()


@app.put("/api/lexicon")
def lexicon_put(body: dict[str, Any]):
    import lexicon
    try:
        return lexicon.save(body)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/khphon")
def khphon_analyze(body: dict[str, Any]):
    """Dictionary pronunciation (Google Khmer lexicon, CC BY 4.0) of the words of a text, or of one word:
    phonemes + a Khmer respelling with the right consonant series (សំឡេងអ / សំឡេងអូ) per syllable."""
    import khphon
    if body.get("word"):
        return {"word": khphon.lookup(str(body["word"]).strip())}
    return {"words": khphon.analyze(str(body.get("text") or "")[:5000])[:200]}


@app.post("/api/native/prepare")
def native_prepare(body: dict[str, Any]):
    """Grammar + international/loan words only (no user dictionary): what the voice reads natively.

    lang_mode: "auto" (default) | "native" | "khmer" — see scripts/langmix.py.
    """
    import khmer_norm
    return {"spoken": khmer_norm.prepare(str(body.get("text") or ""),
                                          grammar=body.get("grammar", True) is not False,
                                          foreign=body.get("foreign", True) is not False,
                                          lang_mode=str(body.get("lang_mode") or "auto"))}


@app.post("/api/lang-detect")
def lang_detect(body: dict[str, Any]):
    """Language profile of a text + what the voice would read in the requested mode."""
    import langmix
    text = str(body.get("text") or "")
    out: dict[str, Any] = langmix.analyze(text)
    out["modes"] = list(langmix.MODES)
    mode = str(body.get("lang_mode") or "auto").strip().lower()
    if mode in langmix.MODES:
        out["prepared"] = langmix.read_by_lang(text, mode)
    return out


@app.get("/api/topics/ideas")
def topic_ideas():
    """Curated video ideas for Text→វីដេអូ: trending first (sale + funny), then categories."""
    import topics as TI
    return TI.groups()


@app.post("/api/lexicon/preview")
def lexicon_preview(body: dict[str, Any]):
    """What the voice will read for this text (numbers included when asked).

    lang_mode: "auto" (default) | "native" | "khmer" — see scripts/langmix.py.
    """
    import langmix
    import lexicon
    lang_mode = str(body.get("lang_mode") or "auto").strip().lower()
    hits: list[dict[str, str]] = []
    spoken = lexicon.apply(str(body.get("text") or ""), hits, lang_mode=lang_mode)
    if body.get("speak_numbers"):
        spoken = langmix.numbers(spoken, lang_mode)
    out: dict[str, Any] = {"spoken": spoken, "hits": hits}
    if body.get("prosody", True) is not False:
        # what each breath of the voice will be, with the pause after it
        import khprosody as KP
        say = ((lambda t: langmix.numbers(lexicon.apply(t, lang_mode=lang_mode), lang_mode))
               if body.get("speak_numbers") else (lambda t: lexicon.apply(t, lang_mode=lang_mode)))
        pause = int(body.get("pause_ms") or 250)
        out["units"] = [{"text": u["text"], "spoken": KP.speakable(u["text"], u["brk"], say), "brk": u["brk"],
                         "pause_ms": KP.pause_after(u["brk"], pause)} for u in KP.plan(str(body.get("text") or ""), 160)]
    return out


@app.post("/api/lexicon/say")
def lexicon_say(body: dict[str, Any]):
    """Short listening test (max 200 characters) -> WAV, not added to any project."""
    import io

    import soundfile as sf
    text = str(body.get("text") or "").strip()[:200]
    if not text:
        raise HTTPException(400, "Empty text")
    params = {k: v for k, v in body.items() if k not in ("text", "ref_media")}
    params["max_chars"] = 200
    try:
        audio, sr, _ = synthesize(text, params)
    except Exception as exc:
        traceback.print_exc()
        raise HTTPException(500, f"TTS failed: {exc}")
    buf = io.BytesIO()
    sf.write(buf, audio, sr, format="WAV")
    return Response(buf.getvalue(), media_type="audio/wav")


@app.post("/api/projects/{pid}/tts")
def tts(pid: str, body: dict[str, Any]):
    import soundfile as sf

    pdir = project_dir(pid)
    text = (body.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "Empty text")
    if body.get("voice"):
        get_voice(body["voice"])
    ref_wav = None
    if body.get("ref_media"):
        project = read_project(pid)
        m = project["media"].get(body["ref_media"])
        if not m:
            raise HTTPException(400, "រកមិនឃើញសំណាកសំឡេង Clone (Voice sample not found in project)")
        ref_wav = ref_wav_path(pdir / m["file"])
    try:
        audio, sr, segs = synthesize(text, body, ref_wav)
    except Exception as exc:
        traceback.print_exc()
        raise HTTPException(500, f"TTS failed: {exc}")

    label = re.sub(r"\s+", " ", text)[:24]
    dst = pdir / "media" / f"{new_id()[:6]}_voice.wav"
    sf.write(str(dst), audio, sr)
    entry = analyze_media(pdir, dst, f"🎙 {label}")
    # remember how this voice was made, so the editor can change the text and regenerate it
    entry["tts"] = {k: body.get(k) for k in TTS_KEYS if body.get(k) not in (None, "")}
    import langmix
    return {"media": entry, "segments": segs, "langs": langmix.analyze(text)}


# ------------------------------------------------------------------ speech-to-text
# Khmer fine-tuned Whisper models first (OpenAI's own models are weak on Khmer)
ASR_MODELS = ["seanghay/whisper-small-khmer-v2", "seanghay/whisper-medium-khmer",
              "openai/whisper-large-v3-turbo"]
_asr_cache: dict[str, Any] = {}
_asr_lock = threading.Lock()


def get_asr(model_id: str):
    if model_id not in _asr_cache:
        _asr_cache.clear()
        import torch
        from transformers import pipeline

        dev = "cuda:0" if torch.cuda.is_available() else "cpu"
        _asr_cache[model_id] = pipeline(
            "automatic-speech-recognition", model=model_id,
            dtype=torch.float16 if dev != "cpu" else torch.float32, device=dev,
        )
    return _asr_cache[model_id]


def unload(*names: str) -> None:
    """Free GPU memory of helper models a job no longer needs (they load again when used).

    asr = Whisper · mt = NLLB · sep = vocal separation · sv = speaker x-vectors · emo = emotion ·
    det = person/face detection (Reframe) · llm = Qwen (shorter lines, highlights) · tts = VoxCPM.
    Many models on one GPU (and the GPU shared with other apps) overflow VRAM: Windows then spills to
    system memory, everything crawls and CUDA can fail with "illegal memory access".
    """
    import gc
    import sys
    mods = {"mt": ("translate", "_mt"), "sep": ("translate", "_sep"), "sv": ("translate", "_sv"),
            "emo": ("dubfit", "_emo"), "det": ("reframe", "_det")}
    freed = False
    for n in names:
        if n == "asr" and _asr_cache:
            with _asr_lock:
                _asr_cache.clear()
            freed = True
        elif n == "tts" and _model_cache:
            _model_cache.clear()
            freed = True
        elif n == "llm" and "dubfit" in sys.modules:
            d = sys.modules["dubfit"]._llm
            if "m" in d:
                with d["lock"]:
                    for k in ("tok", "m", "dev"):
                        d.pop(k, None)
                freed = True
        elif n in mods and mods[n][0] in sys.modules:
            cache = getattr(sys.modules[mods[n][0]], mods[n][1])
            if cache:
                cache.clear()
                freed = True
    if freed:
        gc.collect()
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass


def split_caption(text: str, start: float, end: float, max_chars: int) -> list[dict[str, Any]]:
    """Split a long recognised segment into subtitle-sized pieces (time by length)."""
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_chars:
        return [{"start": start, "end": end, "text": join_khmer(text)}]
    parts = [p.strip() for p in re.split(r"(?<=[។៕?!,.])\s*|\s+", text) if p and p.strip()]
    pieces, buf = [], ""
    for part in parts:
        cand = f"{buf} {part}".strip() if buf else part
        if len(cand) > max_chars and buf:
            pieces.append(buf)
            buf = part
        else:
            buf = cand
    if buf:
        pieces.append(buf)
    total = sum(len(p) for p in pieces) or 1
    out, t = [], start
    for p in pieces:
        d = (end - start) * len(p) / total
        out.append({"start": round(t, 3), "end": round(t + d, 3), "text": join_khmer(p)})
        t += d
    return out


def join_khmer(text: str) -> str:
    """ASR models put spaces between Khmer words; written Khmer does not."""
    return re.sub(r"(?<=[ក-៿])\s+(?=[ក-៿])", "", text).strip()


def speech_regions(audio: np.ndarray, sr: int = 16000, max_len: float = 9.0) -> list[tuple[float, float]]:
    """Energy-based VAD: speech regions split at pauses (>= 0.25 s), each at most max_len seconds."""
    hop = int(sr * 0.02)
    n = audio.size // hop
    if n == 0:
        return []
    rms = np.sqrt(np.mean(audio[: n * hop].reshape(n, hop) ** 2, axis=1) + 1e-12)
    db = 20 * np.log10(rms)
    thr = max(np.percentile(db, 95) - 35, np.percentile(db, 10) + 6, -55)
    voiced = db > thr
    regions, start, silent = [], None, 0
    min_gap = int(0.25 / 0.02)
    for i, v in enumerate(voiced):
        if v:
            if start is None:
                start = i
            silent = 0
        elif start is not None:
            silent += 1
            if silent >= min_gap:
                regions.append([start, i - silent + 1])
                start, silent = None, 0
    if start is not None:
        regions.append([start, n])
    out: list[tuple[float, float]] = []
    for a, b in regions:
        a_s, b_s = max(0.0, a * 0.02 - 0.1), min(audio.size / sr, b * 0.02 + 0.15)
        if b_s - a_s < 0.25:
            continue
        # merge with the previous region when both stay short
        if out and a_s - out[-1][1] < 0.6 and b_s - out[-1][0] <= max_len * 0.6:
            out[-1] = (out[-1][0], b_s)
            continue
        t = a_s
        while b_s - t > max_len:
            out.append((t, t + max_len))
            t += max_len
        out.append((t, b_s))
    return out


def transcribe_audio(audio: np.ndarray, model_id: str, lang: str, job: dict[str, Any],
                     progress: tuple[float, float] = (0.0, 0.99),
                     regions: list[tuple[float, float]] | None = None) -> tuple[list[tuple[float, float]], list[str]]:
    """16 kHz mono audio -> (speech regions, recognised text per region)."""
    with _asr_lock:
        job["stage"] = "load"
        asr = get_asr(model_id)
        job["stage"] = "transcribe"
        if regions is None:
            regions = speech_regions(audio)
        job["total"] = len(regions)
        # Khmer fine-tunes ship an old generation config: no task/language arguments
        gen: dict[str, Any] = {}
        if model_id.startswith("openai/"):
            gen["task"] = "transcribe"
            if lang and lang != "auto":
                gen["language"] = lang
        texts: list[str] = []
        p0, p1 = progress
        for i in range(0, len(regions), 8):
            if job.get("cancel"):
                break
            batch = [{"raw": audio[int(a * 16000):int(b * 16000)], "sampling_rate": 16000}
                     for a, b in regions[i:i + 8]]
            res = asr(batch, batch_size=8, generate_kwargs=gen)
            texts += [r.get("text", "") for r in res]
            job["progress"] = p0 + (p1 - p0) * min(1.0, (i + 8) / max(1, len(regions)))
    return regions[:len(texts)], texts


def load_audio16k(src: Path, t_in: float = 0.0, t_len: float | None = None) -> np.ndarray:
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{t_in:.3f}"]
    if t_len:
        cmd += ["-t", f"{t_len:.3f}"]
    cmd += ["-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"]
    return np.frombuffer(subprocess.run(cmd, capture_output=True).stdout, dtype=np.float32).copy()


def run_transcribe(job_id: str, src: Path, t_in: float, t_len: float, opts: dict[str, Any]) -> None:
    job = JOBS[job_id]
    try:
        proc = subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", f"{t_in:.3f}", "-t", f"{t_len:.3f}", "-i", str(src),
             "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"], capture_output=True,
        )
        audio = np.frombuffer(proc.stdout, dtype=np.float32).copy()
        if audio.size < 1600:
            raise RuntimeError("No audio found in this clip")
        regions, texts = transcribe_audio(audio, opts.get("model") or ASR_MODELS[0], opts.get("language", "km"), job)
        max_chars = int(opts.get("max_chars", 45))
        segs = []
        for (a, b), text in zip(regions, texts):
            text = re.sub(r"(.)\1{5,}", r"\1", (text or "").strip())  # drop runaway repeats
            if text:
                segs.extend(split_caption(text, a, b, max_chars))
        job.update(status="done", progress=1.0, segments=segs)
    except Exception as exc:
        traceback.print_exc()
        job.update(status="error", error=str(exc))


@app.post("/api/projects/{pid}/transcribe")
def transcribe(pid: str, body: dict[str, Any]):
    pdir = project_dir(pid)
    project = read_project(pid)
    m = project["media"].get(body.get("media") or "")
    if not m or not m.get("hasAudio"):
        raise HTTPException(400, "Clip has no audio")
    t_in = float(body.get("in", 0))
    t_len = float(body.get("dur") or m.get("duration") or 0)
    job_id = new_id()
    JOBS[job_id] = {"id": job_id, "status": "running", "progress": 0.0, "stage": "audio"}
    threading.Thread(target=run_transcribe, args=(job_id, pdir / m["file"], t_in, t_len, body), daemon=True).start()
    return {"job": job_id}


# ------------------------------------------------------------------ video translation
ASR_MULTI = "openai/whisper-large-v3-turbo"


def run_translate_video(job_id: str, src: Path, opts: dict[str, Any]) -> None:
    """Speech -> text (original language) -> sentences -> translation into every target language."""
    import translate as TR
    job = JOBS[job_id]
    try:
        job["stage"] = "audio"
        audio = load_audio16k(src)
        if audio.size < 16000:
            raise RuntimeError("វីដេអូនេះគ្មានសំឡេងនិយាយ (No audio found)")
        lang = opts.get("source") or "auto"
        detected = None
        if lang == "auto":
            job["stage"] = "detect"
            with _asr_lock:
                asr = get_asr(ASR_MULTI)
                regs = speech_regions(audio)
                # detect on speech only: leading music/silence confuses the detector
                speech = np.concatenate([audio[int(a * 16000):int(b * 16000)] for a, b in regs[:12]]) if regs else audio
                detected = TR.detect_language(asr, speech)
            lang = detected if detected in TR.LANGS else (detected or "en")
            job["detected"] = lang
        # who speaks when: cut the speech at every change of voice before recognising it
        turns, speakers = None, []
        spk_opt = str(opts.get("speakers") or "auto")
        if spk_opt != "off":
            job["stage"] = "speakers"
            regs = speech_regions(audio)
            n = int(spk_opt) if spk_opt.isdigit() and int(spk_opt) > 0 else None
            with _asr_lock:  # one GPU model at a time
                turns = TR.diarize(audio, regs, n)
                f0 = TR.speaker_pitch(audio, turns) if turns else {}
            for k in sorted({t[2] for t in turns}):
                dur = sum(t[1] - t[0] for t in turns if t[2] == k)
                speakers.append({"id": k, "name": f"អ្នកនិយាយ {k + 1}", "dur": round(dur, 1),
                                 "f0": round(f0.get(k, 0.0)), "gender": TR.guess_gender(f0.get(k, 0.0))})
            job["speakers"] = speakers
        # Khmer speech: the Khmer fine-tuned Whisper is far better than the multilingual one
        model_id = opts.get("asr_model") or (ASR_MODELS[0] if lang == "km" else ASR_MULTI)
        regions, texts = transcribe_audio(audio, model_id, lang, job, (0.05, 0.6),
                                          [(t[0], t[1]) for t in turns] if turns else None)
        if job.get("cancel"):
            raise RuntimeError("cancelled")
        if lang == "km":
            texts = [join_khmer(t) for t in texts]
        rows = TR.group_sentences(regions, texts, speakers=[t[2] for t in turns][:len(regions)] if turns else None)
        if rows and opts.get("emotion", True) and not job.get("cancel"):
            job["stage"] = "emotion"
            try:
                import dubfit as DF
                with _asr_lock:
                    for r, e in zip(rows, DF.emotions(audio, [(r["start"], r["end"]) for r in rows])):
                        r["emotion"] = e["emotion"]
            except Exception:  # feelings are a bonus: never fail the translation for them
                traceback.print_exc()
        if turns and opts.get("media") and not job.get("cancel"):
            job["stage"] = "voices"
            try:
                with _asr_lock:
                    speaker_refs(src, opts["media"], turns, speakers, job)
            except Exception:  # an original-voice sample is a bonus: never fail the translation for it
                traceback.print_exc()
        targets = [t for t in (opts.get("targets") or ["km"]) if t in TR.LANGS and t != lang]
        job.update(stage="translate", mt_done=0, mt_total=len(rows) * len(targets))
        for i, r in enumerate(rows):
            r["id"] = i
            r["tr"] = {}
        if lang not in TR.LANGS and targets:
            raise RuntimeError(f"ភាសា '{lang}' មិនទាន់គាំទ្រសម្រាប់បកប្រែ — សូមជ្រើសភាសាដើមដោយដៃ")
        for k, tgt in enumerate(targets):
            job["current"] = tgt
            out = TR.translate([r["text"] for r in rows], lang, tgt, opts.get("mt_model") or "1.3B", job)
            for r, t in zip(rows, out):
                r["tr"][tgt] = t
            job["progress"] = 0.6 + 0.39 * (k + 1) / len(targets)
        job.update(status="cancelled" if job.get("cancel") else "done", progress=1.0, rows=rows, source=lang,
                   targets=targets, asr_model=model_id, speakers=speakers)
    except Exception as exc:
        traceback.print_exc()
        job.update(status="cancelled" if job.get("cancel") else "error", error=str(exc))
    finally:
        unload("sep", "sv", "emo")  # the next step (AI voices) needs the room


def speaker_refs(src: Path, mid: str, turns: list[tuple[float, float, int]], speakers: list[dict[str, Any]],
                 job: dict[str, Any]) -> None:
    """Save ~10 s of each speaker's own voice (music removed) so dubbing can keep their voice in another language."""
    import translate as TR
    import soundfile as sf
    cache = src.parent.parent / "cache"
    cache.mkdir(exist_ok=True)
    for sp in speakers:
        mine = sorted((t for t in turns if t[2] == sp["id"]), key=lambda t: t[0] - t[1])  # longest first
        picked, total = [], 0.0
        for a, b, _ in mine:
            if total >= 10:
                break
            picked.append((a, min(b, a + 12 - total)))
            total += picked[-1][1] - a
        if total < 2.0:  # too little speech for a usable voice sample
            continue
        tmp = cache / f"spk_{mid}_{sp['id']}_mix.wav"
        filt = "+".join(f"between(t,{a:.2f},{b:.2f})" for a, b in picked)
        run_ffmpeg(["-i", str(src), "-vn", "-af", f"aselect='{filt}',asetpts=N/SR/TB", "-ac", "2", "-ar", "44100", str(tmp)])
        voc, bg = cache / f"spk_{mid}_{sp['id']}_v.wav", cache / f"spk_{mid}_{sp['id']}_bg.wav"
        TR.separate(tmp, voc, bg)
        x, sr = sf.read(str(voc))
        x = x.mean(1) if x.ndim > 1 else x
        x = x / (np.abs(x).max() + 1e-9) * 0.9
        ref = f"spk_{mid}_{sp['id']}.wav"
        sf.write(str(cache / ref), x.astype(np.float32), sr)
        for f in (tmp, voc, bg):
            f.unlink(missing_ok=True)
        sp["ref"] = ref
        sp["ref_dur"] = round(total, 1)


@app.post("/api/projects/{pid}/translate-video")
def translate_video(pid: str, body: dict[str, Any]):
    pdir = project_dir(pid)
    m = read_project(pid)["media"].get(body.get("media") or "")
    if not m or not (m.get("hasAudio") or m.get("kind") == "audio"):
        raise HTTPException(400, "សូមជ្រើសវីដេអូ ឬសំឡេងដែលមានសំឡេងនិយាយ")
    job_id = new_id()
    JOBS[job_id] = {"id": job_id, "status": "running", "progress": 0.0, "stage": "audio"}
    threading.Thread(target=run_translate_video, args=(job_id, pdir / m["file"], body), daemon=True).start()
    return {"job": job_id}


@app.post("/api/translate")
def translate_texts(body: dict[str, Any]):
    """Translate lines of text (re-translate one row, or a whole subtitle track)."""
    import translate as TR
    texts = [str(t or "") for t in (body.get("texts") or [])][:2000]
    src = body.get("source") or "auto"
    if src == "auto":
        src = TR.guess_language(texts)
    tgt = body.get("target") or "km"
    try:
        out = TR.translate(texts, src, tgt, body.get("mt_model") or "1.3B")
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {"texts": out, "source": src}


def caption_pieces(text: str, start: float, end: float, max_chars: int, lang: str) -> list[dict[str, Any]]:
    """One translated sentence -> on-screen captions (Khmer-aware; CJK cut between characters)."""
    from docvideo import split_caption_units
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text:
        return []
    if lang in ("zh", "ja") and len(text) > max_chars:
        # pack whole clauses (kept with their punctuation); cut inside a clause only when it is too long
        clauses = [c for c in re.findall(r"[^。！？，、；]*[。！？，、；]?", text) if c]
        parts: list[str] = []
        for c in clauses:
            while len(c) > max_chars:
                parts.append(c[:max_chars])
                c = c[max_chars:]
            if parts and len(parts[-1]) + len(c) <= max_chars:
                parts[-1] += c
            elif c:
                parts.append(c)
        dur = (end - start) / len(text)
        out, t = [], start
        for p in parts:
            out.append({"start": round(t, 3), "end": round(t + dur * len(p), 3), "text": p})
            t += dur * len(p)
        return out
    return split_caption_units(text, start, end, max_chars)


def run_publish_info(job_id: str, pid: str, project: dict[str, Any], opts: dict[str, Any]) -> None:
    import publish as PB
    job = JOBS[job_id]
    try:
        r = PB.make(project, opts.get("lang") or None, opts.get("mt_model") or "1.3B", job)
        name = project.get("name") or pid
        exports = PROJECTS_DIR / pid / "exports"
        exports.mkdir(exist_ok=True)
        dst = exports / f"publish_{safe_name(name).replace(' ', '_')}.txt"
        dst.write_text(PB.as_text(name, r), encoding="utf-8")
        job.update(status="done", progress=1.0, result=r, file=str(dst))
    except Exception as exc:
        traceback.print_exc()
        job.update(status="error", error=str(exc))
    finally:
        if opts.get("unload", True):
            unload("llm")


@app.post("/api/projects/{pid}/publish-info")
def publish_info(pid: str, body: dict[str, Any]):
    """AI title, description and hashtags for TikTok / YouTube / Facebook (saved to exports/publish_*.txt)."""
    project = body.get("project") or read_project(pid)
    job_id = new_id()
    JOBS[job_id] = {"id": job_id, "status": "running", "progress": 0.0, "stage": "load"}
    threading.Thread(target=run_publish_info, args=(job_id, pid, project, body), daemon=True).start()
    return {"job": job_id}


def run_thumb_candidates(job_id: str, pdir: Path, sources: list[dict[str, Any]], keep: int) -> None:
    import thumbs as TH
    job = JOBS[job_id]
    try:
        with _asr_lock:  # one GPU job at a time
            cands = TH.candidates(sources, keep=keep, job=job)
        by_id = {s["media"]: s for s in sources}
        for n, c in enumerate(cands):
            job.update(stage="save", progress=0.9 + 0.1 * n / max(1, len(cands)))
            rel = f"cache/thumb_{c['media']}_{c['t']:.2f}.jpg"
            if not (pdir / rel).exists():
                TH.save_frame(by_id[c["media"]]["src"], c["t"], pdir / rel)
            c["file"] = rel
        job.update(status="done", progress=1.0, candidates=cands)
    except Exception as exc:
        traceback.print_exc()
        job.update(status="cancelled" if job.get("cancel") else "error", error=str(exc))
    finally:
        unload("det")


@app.post("/api/projects/{pid}/thumb-candidates")
def thumb_candidates(pid: str, body: dict[str, Any]):
    """The best frames of the timeline's videos for a thumbnail: sharp, colourful, a clear face."""
    pdir = project_dir(pid)
    project = body.get("project") or read_project(pid)
    media = project.get("media") or {}
    sources: dict[str, dict[str, Any]] = {}
    for c in project.get("clips", []):  # what is on the timeline (its used part), else every video
        m = media.get(c.get("media") or "")
        if c.get("type") == "video" and c.get("enabled", True) and m and (pdir / m["file"]).exists():
            t0 = float(c.get("in") or 0)
            t1 = t0 + float(c["dur"]) * float(c.get("speed") or 1)
            s = sources.setdefault(m["id"], {"src": pdir / m["file"], "media": m["id"], "t0": t0, "t1": t1,
                                             "width": m.get("width") or 1920, "height": m.get("height") or 1080})
            s["t0"], s["t1"] = min(s["t0"], t0), max(s["t1"], t1)
    if not sources:
        for m in media.values():
            if m.get("kind") == "video" and not m.get("gen") and (pdir / m["file"]).exists():
                sources[m["id"]] = {"src": pdir / m["file"], "media": m["id"], "t0": 0.0, "t1": float(m.get("duration") or 1),
                                    "width": m.get("width") or 1920, "height": m.get("height") or 1080}
    if not sources:
        raise HTTPException(400, "គ្មានវីដេអូ — សូមដាក់វីដេអូលើ Timeline ឬ Upload រូបភាពផ្ទាល់ខ្លួន")
    job_id = new_id()
    JOBS[job_id] = {"id": job_id, "status": "running", "progress": 0.0, "stage": "frames"}
    threading.Thread(target=run_thumb_candidates, args=(job_id, pdir, list(sources.values()), int(body.get("keep") or 8)),
                     daemon=True).start()
    return {"job": job_id}


@app.post("/api/projects/{pid}/thumbnail")
def save_thumbnail(pid: str, file: UploadFile = File(...), name: str = Form("thumbnail")):
    """The finished thumbnail (JPEG/PNG drawn in the browser) -> exports/."""
    pdir = project_dir(pid)
    data = file.file.read()
    if len(data) > 20 * 1024 * 1024:
        raise HTTPException(400, "រូបភាពធំពេក")
    ext = ".png" if data[:4] == b"\x89PNG" else ".jpg"
    exports = pdir / "exports"
    exports.mkdir(exist_ok=True)
    dst = exports / f"{safe_name(name).replace(' ', '_')}_{time.strftime('%Y%m%d_%H%M%S')}{ext}"
    dst.write_bytes(data)
    return {"path": str(dst), "url": f"/files/{pid}/exports/{dst.name}", "bytes": len(data)}


@app.post("/api/word-ends")
def word_ends(body: dict[str, Any]):
    """Character offsets where each word ends, per text (Khmer is written without spaces).

    Uses khmer-nltk (`pip install khmer-nltk`, CRF word segmenter) when installed; otherwise
    {"ends": null} and the browser falls back to its own (smaller) Khmer dictionary.
    """
    try:
        from khmernltk import word_tokenize
    except Exception:
        try:
            import khdict
            return {"ends": [khdict.word_ends(str(t or "")) for t in (body.get("texts") or [])[:2000]], "engine": "khdict"}
        except Exception:
            return {"ends": None, "engine": None}
    out = []
    for text in (body.get("texts") or [])[:2000]:
        text = str(text or "")
        ends, pos = [], 0
        for w in word_tokenize(text):
            k = text.find(w, pos)
            if k < 0:
                continue
            pos = k + len(w)
            ends.append(pos)
        out.append(ends)
    return {"ends": out, "engine": "khmer-nltk"}


@app.get("/api/khdict")
def khdict_stats():
    import khdict
    return khdict.stats()


@app.post("/api/khdict/check")
def khdict_check(body: dict[str, Any]):
    """Khmer words of a text: which ones the dictionary knows, and suggestions for the others."""
    import khdict
    return khdict.check(str(body.get("text") or "")[:20000])


@app.post("/api/khcheck")
def khmer_check(body: dict[str, Any]):
    """Khmer pre-check of narration, scene by scene: typing-order fixes, unknown words with suggestions,
    and what the voice will really read (grammar fixes, your dictionary, foreign words, numbers)."""
    import khdict
    import khunicode
    import langmix
    import lexicon
    lang_mode = str(body.get("lang_mode") or "auto").strip().lower()
    out, totals = [], {"unicode": 0, "issues": 0, "changes": 0}
    for raw in [str(x or "") for x in (body.get("scenes") or [])][:200]:
        fixed = khunicode.normalize(raw)
        hits: list[dict[str, str]] = []
        spoken = lexicon.apply(fixed, hits, lang_mode=lang_mode)
        if body.get("speak_numbers", True):
            spoken = langmix.numbers(spoken, lang_mode)
        seen, changes = set(), []
        for h in hits:
            key = (h.get("written") or h.get("rule") or "", h.get("spoken", ""))
            if key not in seen and key[0]:
                seen.add(key)
                changes.append({"from": key[0], "to": key[1], "kind": h.get("note") or "lexicon"})
        chk = khdict.check(fixed, 30)
        khdict.words()  # (re)loads the lists
        user = set(khdict._state.get("user") or ())  # words you marked correct are never flagged
        issues = [i for i in chk["issues"] if i["word"] not in user]
        n_uni = khunicode.changes(raw)
        totals["unicode"] += n_uni
        totals["issues"] += len(issues)
        totals["changes"] += len(changes)
        out.append({"fixed": fixed if fixed != raw else None, "unicode": n_uni, "issues": issues,
                    "changes": changes[:40], "spoken": spoken, "words": chk["words"], "known": chk["known"]})
    return {"scenes": out, **totals}


@app.post("/api/docvideo/scan")
def docvideo_scan(file: UploadFile = File(...), options: str = Form("{}")):
    """The narration a document would give, scene by scene (no slides rendered), for the Khmer pre-check."""
    import tempfile

    import docvideo
    ext = Path(file.filename or "x").suffix.lower()
    if ext not in docvideo.DOC_EXTS:
        raise HTTPException(400, "សូមជ្រើសឯកសារ .pptx, .docx ឬ .txt")
    try:
        opts = json.loads(options or "{}")
    except json.JSONDecodeError:
        opts = {}
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / f"source{ext}"
        with src.open("wb") as fh:
            shutil.copyfileobj(file.file, fh, 1024 * 1024)
        titles = bool(opts.get("read_titles", True))
        if ext == ".pptx":
            scenes = []
            for s in docvideo.extract_pptx(src)["slides"]:
                if s["hidden"]:
                    continue
                slide_text = docvideo.clean_text("\n".join(x for x in (s["title"], s["body"]) if x))
                src_mode = opts.get("source", "auto")
                text = s["notes"] if src_mode == "notes" else slide_text if src_mode == "slide" else (s["notes"] or slide_text)
                scenes.append({"label": f"Slide {s['index']}", "title": s["title"], "text": docvideo.clean_text(text)})
        elif ext == ".docx":
            scenes = [{"label": x["label"], "title": x["title"], "text": x["text"]}
                      for x in docvideo.docx_scenes(src, Path(tmp), read_titles=titles)]
        else:
            scenes = [{"label": x["label"], "title": x["title"], "text": x["text"]} for x in docvideo.txt_scenes(src, titles)]
    return {"scenes": scenes}


@app.post("/api/khdict/words")
def khdict_add(body: dict[str, Any]):
    """Remember correct words (names, brands, new words) so they are no longer flagged."""
    import khdict
    n = khdict.add_user_words([str(w) for w in (body.get("words") or [])][:500])
    return {"added": n, **khdict.stats()}


@app.post("/api/caption-split")
def caption_split(body: dict[str, Any]):
    """Rows [{start, end, text}] -> caption segments of at most max_chars each."""
    max_chars = int(body.get("max_chars") or 42)
    lang = body.get("lang") or ""
    segs = []
    for i, r in enumerate(body.get("rows") or []):
        for s in caption_pieces(r.get("text", ""), float(r["start"]), float(r["end"]), max_chars, lang):
            segs.append({**s, "row": i})  # which sentence it came from (speaker colours, names)
    return {"segments": segs}


def run_separate(job_id: str, pdir: Path, m: dict[str, Any]) -> None:
    import translate as TR
    job = JOBS[job_id]
    try:
        voc = pdir / "media" / f"{m['id']}_vocals.wav"
        bg = pdir / "media" / f"{m['id']}_background.wav"
        if not (voc.exists() and bg.exists()):
            job["stage"] = "separate"
            TR.separate(pdir / m["file"], voc, bg, job)
        base = Path(m.get("name") or "audio").stem
        vm = analyze_media(pdir, voc, f"🗣 {base} (សំឡេងនិយាយ)")
        bm = analyze_media(pdir, bg, f"🎵 {base} (ផ្ទៃក្រោយ គ្មានសំឡេងនិយាយ)")
        for e in (vm, bm):
            e["gen"] = {"sep": m["id"]}
        job.update(status="done", progress=1.0, vocals=vm, background=bm)
    except Exception as exc:
        traceback.print_exc()
        job.update(status="cancelled" if job.get("cancel") else "error", error=str(exc))


@app.post("/api/projects/{pid}/separate")
def separate_voice(pid: str, body: dict[str, Any]):
    """Voice / background split of a clip's soundtrack (for dubbing: keep music & effects, drop the voice)."""
    pdir = project_dir(pid)
    m = read_project(pid)["media"].get(body.get("media") or "")
    if not m or not (m.get("hasAudio") or m.get("kind") == "audio"):
        raise HTTPException(400, "Clip has no audio")
    job_id = new_id()
    JOBS[job_id] = {"id": job_id, "status": "running", "progress": 0.0, "stage": "separate"}
    threading.Thread(target=run_separate, args=(job_id, pdir, m), daemon=True).start()
    return {"job": job_id}


def load_presets_cached() -> dict[str, Any]:
    from khmer_tts import load_presets
    return load_presets()


def run_dub(job_id: str, pdir: Path, rows: list[dict[str, Any]], params: dict[str, Any],
            ref_wav: str | None = None) -> None:
    """AI voice for every translated sentence (one audio file per sentence, placed at its start time).

    Each line keeps the feeling of the original (row "emotion"), and a line that would not fit its time
    ("room" = seconds until the next line) is said shorter (params fit_text) instead of being sped up a lot.
    """
    import soundfile as sf
    import dubfit as DF
    job = JOBS[job_id]
    out = []
    try:
        unload("asr", "sep", "sv", "emo", "det")  # leave the GPU to VoxCPM (+ NLLB/Qwen for shorter lines)
        job["total"] = len(rows)
        for i, r in enumerate(rows):
            if job.get("cancel"):
                break
            text = (r.get("text") or "").strip()
            job.update(done=i, current=text[:40], progress=i / max(1, len(rows)))
            if not text:
                continue
            p, rw = params, ref_wav
            v = str(r.get("voice") or "")
            if v.startswith("spk:"):  # the speaker's own (original) voice, sample saved by speaker_refs
                p, rw = {k: x for k, x in params.items() if k != "voice"}, str(pdir / "cache" / v[4:])
            elif v:
                p, rw = {**params, "voice": v}, None
            # the feeling of the original line (happy / angry / calm ...) goes into the voice instruction
            emo = r.get("emotion") if params.get("keep_emotion", True) else None
            base_style = (params.get("style") or load_presets_cached().get(params.get("preset") or "", {}).get("style") or "")
            p = {**p, "style": DF.style_for(base_style, emo)}
            audio, sr, _ = synthesize(text, p, rw, job)
            # too long for its place: say it shorter (rewrite the original line, translate again), then faster
            room = float(r.get("room") or 0) or max(0.5, float(r["end"]) - float(r["start"]))
            dur, how = audio.shape[0] / sr, ""
            if params.get("fit_text", True) and dur > room * 1.12:
                src_txt, src_lang, tgt = (r.get("src") or "").strip(), params.get("source"), params.get("target")
                # a little too long: only speak a bit faster (all the meaning stays); clearly too long: shorter line
                if src_txt and src_lang and tgt and dur > room * 1.25 and not job.get("cancel"):
                    job["current"] = f"✂ {text[:36]}"
                    short_src = DF.condense(src_txt, room / dur * 0.95, src_lang)
                    if short_src:
                        import translate as TR
                        short = TR.translate([short_src], src_lang, tgt, params.get("mt_model") or "1.3B")[0].strip()
                        if short and len(short) < len(text) * 0.95:
                            a2, sr2, _ = synthesize(short, p, rw, job)
                            if a2.shape[0] / sr2 < dur * 0.97:
                                audio, sr, text, dur, how = a2, sr2, short, a2.shape[0] / sr2, "shorter"
                if dur > room * 1.12 and not job.get("cancel"):
                    a3, sr3, _ = synthesize(text, {**p, "style": DF.style_for(base_style, emo, fast=True)}, rw, job)
                    if a3.shape[0] / sr3 < dur * 0.97:
                        audio, sr, dur, how = a3, sr3, a3.shape[0] / sr3, (how + "+faster").strip("+")
            dst = pdir / "media" / f"{new_id()[:6]}_dub.wav"
            sf.write(str(dst), audio, sr)
            entry = analyze_media(pdir, dst, f"🌐 {re.sub(chr(10), ' ', text)[:24]}")
            entry["tts"] = {k: x for k, x in {**p, "text": text}.items() if k in TTS_KEYS and x not in (None, "")}
            out.append({"row": r.get("id", i), "start": r["start"], "end": r["end"], "media": entry, "text": text,
                        "fit": how, "need": round(dur / room, 2), "emotion": emo})
        job.update(status="cancelled" if job.get("cancel") else "done", progress=1.0, results=out, done=len(out))
    except Exception as exc:
        traceback.print_exc()
        msg = str(exc)
        if "CUDA" in msg or "out of memory" in msg:
            msg = ("GPU អស់អង្គចងចាំ ឬមានបញ្ហា — សូមបិទកម្មវិធីផ្សេងដែលប្រើ GPU ហើយបិទ/បើក Studio ឡើងវិញ "
                   f"(សំឡេងដែលបានធ្វើរួច {len(out)} ប្រយោគ) · {msg.splitlines()[0][:120]}")
        job.update(status="error", error=msg, results=out)
    finally:
        unload("llm")  # Qwen is only needed while lines are being shortened


@app.post("/api/projects/{pid}/dub")
def dub(pid: str, body: dict[str, Any]):
    pdir = project_dir(pid)
    rows = [r for r in (body.get("rows") or []) if (r.get("text") or "").strip()]
    if not rows:
        raise HTTPException(400, "គ្មានអត្ថបទសម្រាប់បញ្ចូលសំឡេង")
    for r in rows:  # per-speaker voices: a library voice, or "spk:<file>" = that speaker's original voice
        v = str(r.get("voice") or "")
        if v.startswith("spk:"):
            if not re.fullmatch(r"spk_[\w-]+_\d+\.wav", v[4:]) or not (pdir / "cache" / v[4:]).exists():
                raise HTTPException(400, "រកមិនឃើញសំណាកសំឡេងដើមរបស់អ្នកនិយាយ — សូមបកប្រែម្តងទៀត")
        elif v:
            get_voice(v)
    params = {k: v for k, v in (body.get("params") or {}).items() if k != "text"}
    ref_wav = None
    if params.get("voice"):
        get_voice(params["voice"])
        params.pop("ref_media", None)
    elif params.get("ref_media"):
        m = read_project(pid)["media"].get(params["ref_media"])
        if not m:
            raise HTTPException(400, "រកមិនឃើញសំណាកសំឡេង Clone")
        ref_wav = ref_wav_path(pdir / m["file"])
    job_id = new_id()
    JOBS[job_id] = {"id": job_id, "status": "running", "progress": 0.0, "stage": "tts", "done": 0}
    threading.Thread(target=run_dub, args=(job_id, pdir, rows, params, ref_wav), daemon=True).start()
    return {"job": job_id}


# ------------------------------------------------------------------ export
def run_export(job_id: str, pid: str, project: dict[str, Any], opts: dict[str, Any]) -> None:
    job = JOBS[job_id]
    pdir = PROJECTS_DIR / pid
    exports = pdir / "exports"
    exports.mkdir(exist_ok=True)
    work = pdir / "cache" / f"job_{job_id}"
    work.mkdir(parents=True, exist_ok=True)
    fmt = opts.get("format", "mp4")
    base = safe_name(opts.get("filename") or project.get("name") or "video").replace(" ", "_")
    out = exports / f"{base}_{time.strftime('%Y%m%d_%H%M%S')}.{fmt}"
    try:
        rng = opts.get("range")
        if isinstance(rng, (list, tuple)) and len(rng) == 2:
            try:
                a, b = float(rng[0]), float(rng[1])
            except (TypeError, ValueError):
                a, b = 0.0, 0.0
            if b > a:
                project = render.slice_project(project, a, b)
        if fmt == "srt":
            out.write_text(render.build_srt(project), encoding="utf-8")
            job.update(status="done", progress=1.0, output=str(out), url=f"/files/{pid}/exports/{out.name}")
            return
        enc = opts.get("encoder", "auto")
        if enc == "auto":
            enc = "h264_nvenc" if NVENC else "libx264"
        job.update(stage="prepare", progress=0.01, encoder=enc if fmt == "mp4" else fmt.upper())
        ratios = {k: v["ratio"] for k, v in FONT_INFO.items()}
        cmd, total = render.build_command(
            project, pdir, out, work, kind="video" if fmt == "mp4" else "audio",
            encoder=enc, quality=opts.get("quality", "high"), font_ratio=ratios,
        )
        (work / "command.txt").write_text(subprocess.list2cmdline(cmd), encoding="utf-8")
        job["total"] = total
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                encoding="utf-8", errors="replace", cwd=str(work))
        job["proc"] = proc
        err_tail: list[str] = []

        def read_err():
            for line in proc.stderr:
                err_tail.append(line)
                del err_tail[:-40]

        t = threading.Thread(target=read_err, daemon=True)
        t.start()
        started = time.time()
        # overall progress: preparing 0-3 %, encoding 3-99 %, finishing the file the rest
        job.update(stage="encode", progress=0.03, done_s=0.0)
        for line in proc.stdout:
            key, _, val = line.strip().partition("=")
            try:
                if key in ("out_time_us", "out_time_ms"):
                    done = max(0.0, int(val) / 1e6)
                    frac = max(0.0, min(1.0, done / total)) if total else 0.0
                    job["done_s"] = round(min(done, total or done), 2)
                    job["progress"] = max(job["progress"], 0.03 + 0.96 * frac)
                    el = time.time() - started
                    job["eta"] = el / frac - el if frac > 0.01 else None
                elif key == "fps":
                    job["fps"] = float(val)
                elif key == "speed" and val.endswith("x"):
                    job["speed"] = float(val[:-1])
                elif key == "total_size":
                    job["size"] = int(val)
                elif key == "progress" and val == "end":
                    job.update(stage="finish", progress=0.99, eta=0)
            except ValueError:
                pass
        proc.wait()
        t.join(timeout=2)
        if out.exists():
            job["size"] = out.stat().st_size
        if job.get("cancel"):
            job.update(status="cancelled")
            out.unlink(missing_ok=True)
        elif proc.returncode != 0:
            job.update(status="error", error="".join(err_tail)[-1500:])
        else:
            job.update(status="done", progress=1.0, output=str(out),
                       url=f"/files/{pid}/exports/{out.name}", elapsed=time.time() - started)
    except Exception as exc:
        traceback.print_exc()
        job.update(status="error", error=str(exc))
    finally:
        job.pop("proc", None)


@app.post("/api/projects/{pid}/export")
def start_export(pid: str, body: dict[str, Any]):
    project_dir(pid)
    project = body.get("project") or read_project(pid)
    if not any(c.get("enabled", True) for c in project.get("clips", [])):
        raise HTTPException(400, "Timeline is empty")
    job_id = new_id()
    JOBS[job_id] = {"id": job_id, "status": "running", "progress": 0.0}
    threading.Thread(target=run_export, args=(job_id, pid, project, body.get("options") or {}), daemon=True).start()
    return {"job": job_id}


# ------------------------------------------------------------------ document -> video
def _voice_style(x: dict[str, Any]) -> dict[str, Any]:
    """The way one character speaks (only what was set): style preset, own style text, CFG, steps, pause."""
    out: dict[str, Any] = {}
    if x.get("preset") is not None:
        out["preset"] = str(x["preset"])
    if str(x.get("style") or "").strip():
        out["style"] = re.sub(r"[()]", "", str(x["style"]).strip())[:400]
    for k, lo, hi, kind in (("cfg", 1, 4, float), ("steps", 4, 30, int), ("pause_ms", 0, 1000, int)):
        if x.get(k) not in (None, ""):
            try:
                out[k] = kind(min(hi, max(lo, float(x[k]))))
            except (TypeError, ValueError):
                pass
    return out


def run_docvideo(job_id: str, pid: str, doc: Path, opts: dict[str, Any], ref: Path | None, bgm: Path | None) -> None:
    import soundfile as sf

    import docvideo

    job = JOBS[job_id]
    pdir = PROJECTS_DIR / pid
    try:
        project = read_project(pid)
        tts_body = {k: opts.get(k) for k in ("preset", "style", "voice", "model", "device", "cfg", "steps", "pause_ms", "ref_text",
                                             "verify", "prosody", "lang_mode", "lang_split")
                    if opts.get(k) not in (None, "")}
        tts_body["speak_numbers"] = bool(opts.get("speak_numbers", True))
        tts_meta = dict(tts_body)
        if ref:
            ref_m = analyze_media(pdir, ref, "🎤 Voice sample")
            project["media"][ref_m["id"]] = ref_m
            tts_meta["ref_media"] = ref_m["id"]

        base_meta = dict(tts_meta)

        def scene_lines() -> list[dict[str, Any]]:
            """AI Studio: who says what in this scene: [{text, voice, preset, style, cfg, steps, pause_ms}].
            Neighbours read in the same way are joined."""
            rows = opts.get("scene_lines") or []
            n = int(job.get("scene") or 0) - 1
            out: list[dict[str, Any]] = []
            for x in (rows[n] if 0 <= n < len(rows) else None) or []:
                words = str(x.get("text") or "").strip()
                if not words:
                    continue
                how = {"voice": str(x.get("voice") or opts.get("voice") or ""), **_voice_style(x)}
                if out and {k: v for k, v in out[-1].items() if k != "text"} == how:
                    out[-1]["text"] += " " + words
                else:
                    out.append({**how, "text": words})
            return out

        def synth_lines(lines: list[dict[str, Any]], max_chars: int) -> tuple[np.ndarray, int, list[dict[str, Any]]]:
            parts, segs, cursor, sr = [], [], 0.0, 48000
            pause = int(opts.get("line_pause_ms", 450))
            span = job.get("span")  # the scene's slice of the bar, shared out between its lines
            for i, ln in enumerate(lines):
                if job.get("cancel"):
                    raise docvideo.Cancelled()
                if span:
                    job["span"] = [span[0] + (span[1] - span[0]) * k / len(lines) for k in (i, i + 1)]
                audio, sr, got = synthesize(ln["text"], {**tts_body, **ln, "max_chars": max_chars}, None, job)
                segs += [{**x, "start": round(x["start"] + cursor, 3), "end": round(x["end"] + cursor, 3)} for x in got]
                parts.append(audio)
                cursor += audio.shape[0] / sr
                if i < len(lines) - 1:
                    gap = np.zeros(int(sr * pause / 1000), dtype=np.float32)
                    parts.append(gap)
                    cursor += gap.shape[0] / sr
            return np.concatenate(parts), sr, segs

        def synth(text: str, max_chars: int) -> tuple[Path, list[dict[str, Any]]]:
            job["take_scores"] = []
            lines = scene_lines()
            if lines:
                # "regenerate" in the editor reads a one-voice scene in the same voice again
                tts_meta.clear()
                tts_meta.update(base_meta)
                if len(lines) == 1:
                    tts_meta.update({k: v for k, v in lines[0].items() if k != "text"})
                audio, sr, segs = synth_lines(lines, max_chars)
            else:
                audio, sr, segs = synthesize(text, {**tts_body, "max_chars": max_chars},
                                             ref_wav_path(ref) if ref else None, job)
            if job.get("cancel"):
                raise docvideo.Cancelled()
            if job["take_scores"]:  # a scene is as clear as its least clear sentence
                job.setdefault("scene_scores", {})[str(job.get("scene", 0))] = round(min(job["take_scores"]), 3)
            dst = pdir / "media" / f"{new_id()[:6]}_voice.wav"
            sf.write(str(dst), audio, sr)
            return dst, segs

        lib = None
        if bgm is None and opts.get("music") == "@auto":  # 🎵 library music for the script's mood
            import audiolib as AL
            lib = AL.pick_music(list(opts.get("moods") or []) or ["corporate", "calm"])
            if lib and AL.path_of(lib).exists():
                bgm = pdir / "media" / f"lib_{lib['id']}{AL.path_of(lib).suffix}"
                try:
                    os.link(AL.path_of(lib), bgm)
                except OSError:
                    shutil.copy2(AL.path_of(lib), bgm)
            else:
                lib = None
        scene_images = None
        approved = opts.get("storyboard_images") or {}
        if approved:  # AI Studio: use the storyboard images the user approved, scene by scene
            story = {int(k): Path(v) for k, v in approved.items() if Path(v).exists()}

            def scene_images(i: int, sc: dict[str, Any]) -> list[tuple[Path, dict[str, Any]]]:
                if job.get("cancel"):
                    raise docvideo.Cancelled()
                p = story.get(i)
                if not p:
                    return []
                return [(p, {"title": p.stem, "license": "storyboard", "credit": "",
                             "page": "", "artist": ""})]
        elif opts.get("stock"):  # Text -> video: a free photo per scene from Wikimedia Commons
            import stock as ST
            visuals, used = list(opts.get("visuals") or []), set()
            topic = str(opts.get("stock_topic") or "")

            def scene_images(i: int, sc: dict[str, Any]) -> list[tuple[Path, dict[str, Any]]]:
                if job.get("cancel"):
                    raise docvideo.Cancelled()
                vis = visuals[i] if i < len(visuals) else ""
                n = 2 if len(sc.get("text", "")) > 160 else 1  # long scenes get two pictures
                return ST.pick(vis or topic, topic, used, n, job)
        docvideo.build_project(
            doc_path=doc, pdir=pdir, project=project, opts=opts, synth=synth,
            analyze=lambda p, name: analyze_media(pdir, p, name), fonts=FONT_INFO, job=job, bgm_path=bgm, tts_meta=tts_meta,
            scene_images=scene_images,
        )
        if lib:  # name, mood tags and CC BY credit like a track added from the library
            for m in project["media"].values():
                if m.get("file") == f"media/{bgm.name}":
                    m["name"] = f"🎵 {lib['title']}"[:60]
                    m["lib"] = {"id": lib["id"], "kind": "music", "moods": lib.get("moods", []), "sfx": None}
                    if lib.get("credit"):
                        m["credit"] = lib["credit"]
            job["music"] = {"title": lib["title"], "credit": lib.get("credit", "")}
        job.update(stage="save", progress=0.99)
        write_project(pid, project)
        job.update(status="done", progress=1.0, project=pid)
    except docvideo.Cancelled:
        shutil.rmtree(pdir, ignore_errors=True)
        job.update(status="cancelled")
    except Exception as exc:
        traceback.print_exc()
        shutil.rmtree(pdir, ignore_errors=True)
        job.update(status="error", error=str(exc))


@app.post("/api/docvideo")
def start_docvideo(
    file: UploadFile = File(...),
    options: str = Form("{}"),
    ref: UploadFile | None = File(None),
    bgm: UploadFile | None = File(None),
):
    """Upload a .pptx/.docx (+ optional voice sample and music) -> background job that builds a new project."""
    import docvideo

    orig = file.filename or "document"
    ext = Path(orig).suffix.lower()
    if ext not in docvideo.DOC_EXTS:
        raise HTTPException(400, "សូមជ្រើសឯកសារ .pptx, .docx ឬ .txt (Old .ppt/.doc: Save As .pptx/.docx first)")
    try:
        opts = json.loads(options or "{}")
    except json.JSONDecodeError:
        raise HTTPException(400, "Bad options")
    w, h = int(opts.get("width", 1920)), int(opts.get("height", 1080))
    pid, d, _ = new_project(opts.get("name") or Path(orig).stem, w, h, int(opts.get("fps", 30)))
    src = d / "cache" / f"source{ext}"  # ASCII path for PowerPoint automation
    with src.open("wb") as fh:
        shutil.copyfileobj(file.file, fh, 1024 * 1024)

    def save(up: UploadFile | None, stem: str) -> Path | None:
        if up is None or not up.filename:
            return None
        e = Path(up.filename).suffix.lower()
        if e not in AUDIO_EXTS | VIDEO_EXTS:
            raise HTTPException(400, f"Unsupported audio file {up.filename}")
        dst = d / "media" / f"{new_id()[:6]}_{stem}{e}"
        with dst.open("wb") as fh:
            shutil.copyfileobj(up.file, fh, 1024 * 1024)
        return dst

    try:
        ref_p, bgm_p = save(ref, "voice_ref"), save(bgm, "music")
    except HTTPException:
        shutil.rmtree(d, ignore_errors=True)
        raise
    job_id = new_id()
    JOBS[job_id] = {"id": job_id, "status": "running", "progress": 0.0, "stage": "read", "project": pid}
    threading.Thread(target=run_docvideo, args=(job_id, pid, src, opts, ref_p, bgm_p), daemon=True).start()
    return {"job": job_id, "project": pid}


# ------------------------------------------------------------------ 🪄 Create Full Project (wizard)
def run_fullproject(job_id: str, pid: str, spec: dict[str, Any]) -> None:
    """Wizard build: scenes + per-character voices -> one complete editable timeline project."""
    import soundfile as sf

    import fullproject
    job = JOBS[job_id]
    try:
        pdir = project_dir(pid)
        project = read_project(pid)
        tts_body = {k: spec.get(k) for k in ("preset", "style", "voice", "model", "device", "cfg", "steps",
                                             "pause_ms", "max_chars", "ref_text", "verify", "prosody",
                                             "lang_mode", "speak_numbers", "gen_chars")
                    if spec.get(k) not in (None, "")}
        ref_wav = None
        if spec.get("ref_media"):
            m = read_project(pid)["media"].get(spec["ref_media"])
            if m:
                ref_wav = ref_wav_path(pdir / m["file"])

        def synth(text: str, max_chars: int, voice: str | None = None) -> tuple[Path, list[dict[str, Any]]]:
            b = dict(tts_body)
            if voice:
                b["voice"] = voice  # per-scene voice: each character reads with its own voice
            audio, sr, segs = synthesize(text, b, ref_wav, job)
            if job.get("cancel"):
                raise fullproject.Cancelled()
            dst = pdir / "media" / f"{new_id()[:6]}_voice.wav"
            sf.write(str(dst), audio, sr)
            return dst, segs

        bgm = None
        if spec.get("music") == "@auto":  # 🎵 library music for the script's mood
            import audiolib as AL
            lib = AL.pick_music(list(spec.get("moods") or []) or ["corporate", "calm"])
            if lib and AL.path_of(lib).exists():
                bgm = pdir / "media" / f"lib_{lib['id']}{AL.path_of(lib).suffix}"
                try:
                    os.link(AL.path_of(lib), bgm)
                except OSError:
                    shutil.copy2(AL.path_of(lib), bgm)
        fullproject.build(pdir=pdir, project=project, spec=spec, synth=synth,
                          analyze=lambda p, name: analyze_media(pdir, p, name), fonts=FONT_INFO, job=job,
                          bgm_path=bgm)
        write_project(pid, project)
        job.update(status="done", progress=1.0, project=pid)
    except fullproject.Cancelled:
        shutil.rmtree(pdir, ignore_errors=True)
        job.update(status="cancelled")
    except Exception as exc:
        traceback.print_exc()
        shutil.rmtree(pdir, ignore_errors=True)
        job.update(status="error", error=str(exc))
    finally:
        unload("llm", "mt")


@app.post("/api/fullproject/build")
def fullproject_build(body: dict[str, Any]):
    """🪄 Create Full Project: the wizard sends its final spec -> a complete editable project.

    body: {name, width, height, fps, scenes: [{title, text, voice?, visual?}],
           stock?, stock_topic?, music?: "@auto", moods?, theme?, cap_anim?, cap_style?,
           transition?, ken_burns?, gap?, captions?, + TTS keys (preset, voice, lang_mode, ...)}
    Returns {job, project} — poll /api/jobs/{job}, then open the project in the editor.
    """
    import fullproject
    spec = body if isinstance(body, dict) else {}
    if not fullproject.normalize_scenes(spec.get("scenes") if spec.get("scenes") is not None else spec.get("text")):
        raise HTTPException(400, "គ្មាន Scene — add a script first (paste, AI generate, or upload)")
    pid, _, _ = new_project(str(spec.get("name") or "Full Project"), int(spec.get("width") or 1920),
                            int(spec.get("height") or 1080), int(spec.get("fps") or 30))
    job_id = new_id()
    JOBS[job_id] = {"id": job_id, "status": "running", "progress": 0.0, "stage": "start", "project": pid}
    threading.Thread(target=run_fullproject, args=(job_id, pid, spec), daemon=True).start()
    return {"job": job_id, "project": pid}


@app.post("/api/characters/detect")
def characters_detect(body: dict[str, Any]):
    """Wizard step 3: find speaking characters ("Name: dialogue" lines) in the script."""
    from aistudio import content as AC
    raw = body.get("scenes")
    if not raw:
        text = str(body.get("text") or "")
        raw = [{"title": "", "text": text}] if text.strip() else []
    scenes = [{"num": i, "title": str(s.get("title") or ""), "text": str(s.get("text") or "")}
              for i, s in enumerate(raw or [])]
    return {"characters": AC.detect_characters(scenes, body.get("known"))}


# ------------------------------------------------------------------ text -> video (AI script)
def run_ai_script(job_id: str, body: dict[str, Any]) -> None:
    import scriptgen as SG
    job = JOBS[job_id]
    try:
        r = SG.write(str(body.get("topic") or ""), body.get("lang") or "km", float(body.get("seconds") or 60),
                     body.get("tone") or "educational", body.get("mt_model") or "1.3B",
                     float(body.get("variety") or 0), str(body.get("topic_en") or ""), job)
        job.update(status="done", progress=1.0, result=r)
    except Exception as exc:
        traceback.print_exc()
        job.update(status="cancelled" if job.get("cancel") else "error", error=str(exc))
    finally:
        unload("llm")


@app.post("/api/ai-script")
def ai_script(body: dict[str, Any]):
    """Topic -> narrated scene script (the AI writes; Khmer through NLLB) -> job result {title, scenes, text, moods}."""
    if not str(body.get("topic") or "").strip():
        raise HTTPException(400, "សូមវាយប្រធានបទ")
    job_id = new_id()
    JOBS[job_id] = {"id": job_id, "status": "running", "progress": 0.0, "stage": "load"}
    threading.Thread(target=run_ai_script, args=(job_id, body), daemon=True).start()
    return {"job": job_id}


# ------------------------------------------------------------------ ✨ AI Effect (agent D): look/overlay/motion/transition/title per scene
def run_aifx_plan(job_id: str, body: dict[str, Any]) -> None:
    import aifx
    job = JOBS[job_id]
    try:
        project = read_project(str(body["pid"])) if body.get("pid") else None
        items = body.get("items")
        if not isinstance(items, list):
            items = aifx.items_from_packs(ROOT_DIR / "resources" / "packs")
        r = aifx.plan_project(project, body.get("scenes") if isinstance(body.get("scenes"), list) else None, items,
                              str(body.get("style") or "auto"), job, use_model=body.get("model", True) is not False)
        if job.get("llm_error"):
            r["llm_error"] = job["llm_error"]
        job.update(status="cancelled" if job.get("cancel") else "done", progress=1.0, stage="done", result=r)
    except Exception as exc:
        traceback.print_exc()
        job.update(status="error", error=str(exc))
    finally:
        unload("llm")


@app.post("/api/aifx/plan")
def aifx_plan(body: dict[str, Any]):
    """{pid} or {scenes}, optional {style, items} -> job; result {scenes: [{start, end, clips, text, look, overlay,
    motion, transition, title, reason}]}."""
    if body.get("pid"):
        if not (project_dir(str(body["pid"])) / "project.json").exists():
            raise HTTPException(404, "រកមិនឃើញគម្រោង")
    elif not isinstance(body.get("scenes"), list):
        raise HTTPException(400, "pid or scenes required")
    job_id = new_id()
    JOBS[job_id] = {"id": job_id, "status": "running", "progress": 0.0, "stage": "load"}
    threading.Thread(target=run_aifx_plan, args=(job_id, body), daemon=True).start()
    return {"job": job_id}


# ------------------------------------------------------------------ video templates
TPL_DIR = ROOT_DIR / "resources" / "templates"
USER_TPL_DIR = TPL_DIR / "user"
TPL_STATE = TPL_DIR / "state.json"
_tpl_lock = threading.Lock()


def tpl_state() -> dict[str, Any]:
    try:
        s = json.loads(TPL_STATE.read_text(encoding="utf-8"))
    except Exception:
        s = {}
    s.setdefault("favorites", [])
    s.setdefault("recent", [])
    s.setdefault("uses", {})
    return s


def save_tpl_state(s: dict[str, Any]) -> None:
    TPL_DIR.mkdir(parents=True, exist_ok=True)
    tmp = TPL_STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, TPL_STATE)


def user_templates() -> list[dict[str, Any]]:
    import templates as T
    out = []
    USER_TPL_DIR.mkdir(parents=True, exist_ok=True)
    for f in sorted(USER_TPL_DIR.glob("*.json")):
        try:
            t = json.loads(f.read_text(encoding="utf-8"))
            if not T.validate_template(t):
                out.append(t)
            else:
                print(f"[templates] skipped invalid {f.name}: {T.validate_template(t)}")
        except Exception as exc:
            print(f"[templates] cannot read {f.name}: {exc}")
    return out


def get_template(tid: str) -> dict[str, Any]:
    import templates as T
    for t in T.builtin_templates() + user_templates():
        if t["id"] == tid:
            return t
    raise HTTPException(404, "Template not found")


def user_tpl_path(tid: str) -> Path:
    if not re.fullmatch(r"user\.[A-Za-z0-9_\-]+", tid or ""):
        raise HTTPException(400, "Only your own templates can be changed")
    return USER_TPL_DIR / f"{tid[5:]}.json"


def save_user_template(t: dict[str, Any]) -> dict[str, Any]:
    import templates as T
    errs = T.validate_template(t)
    if errs:
        raise HTTPException(400, "Template មិនត្រឹមត្រូវ: " + "; ".join(errs[:5]))
    USER_TPL_DIR.mkdir(parents=True, exist_ok=True)
    user_tpl_path(t["id"]).write_text(json.dumps(t, ensure_ascii=False, indent=1), encoding="utf-8")
    return t


def load_analyses(pdir: Path, media: dict[str, Any], job: dict[str, Any] | None = None) -> dict[str, Any]:
    """Cached per media file: cache/<id>_tpl.json (video/image analysis, beats for music)."""
    import templates as T
    out: dict[str, Any] = {}
    items = [m for m in media.values() if not m.get("gen") and m.get("kind") in ("video", "image", "audio")
             and (pdir / m.get("file", "")).exists()]
    for n, m in enumerate(items):
        cache = pdir / "cache" / f"{m['id']}_tpl.json"
        an = None
        if cache.exists():
            try:
                an = json.loads(cache.read_text(encoding="utf-8"))
            except Exception:
                an = None
        if an is None:
            if job is not None:
                job.update(stage="analyze", progress=n / max(1, len(items)), current=m.get("name", ""))
            src = pdir / m["file"]
            if m["kind"] == "audio":
                an = {"kind": "audio", "duration": m.get("duration", 0)}
                if not m.get("tts") and float(m.get("duration") or 0) >= 8:  # music, not voice-over / SFX
                    try:
                        an["beats"] = T.beats(src)
                    except Exception as exc:
                        an["beats_error"] = str(exc)
            else:
                an = T.analyze_file(src, m["kind"], float(m.get("duration") or 0))
            cache.write_text(json.dumps(an), encoding="utf-8")
        out[m["id"]] = an
    return out


@app.get("/api/templates")
def list_templates():
    import templates as T
    lib = T.builtin_templates() + user_templates()
    state = tpl_state()
    over = T._trend_overrides(TPL_DIR / "trends.json")  # optional newer trend weights / festival dates
    return {
        "trending": T.trending(lib, state, None, over), "events": T.upcoming_events(None, over),
        "trend_updated": over.get("updated") or T.TREND_UPDATED,
        "categories": {k: {"label": v["label"], "icon": v["icon"], "color": v["color"]} for k, v in T.CATEGORIES.items()},
        "templates": [{**t, "summary": T.summary(t)} for t in lib],
        "state": state, "placeholders": T.PLACEHOLDERS, "looks": list(T.LOOKS),
        "text_styles": list(T.TEXT_STYLES), "aspects": list(T.ASPECTS), "transitions": list(T.TRANSITIONS),
    }


@app.post("/api/templates/{tid}/favorite")
def tpl_favorite(tid: str):
    with _tpl_lock:
        s = tpl_state()
        if tid in s["favorites"]:
            s["favorites"].remove(tid)
        else:
            s["favorites"].insert(0, tid)
        save_tpl_state(s)
    return {"favorites": s["favorites"]}


@app.patch("/api/templates/{tid}")
def tpl_update(tid: str, body: dict[str, Any]):
    path = user_tpl_path(tid)
    t = json.loads(path.read_text(encoding="utf-8"))
    for k in ("name", "description", "collection", "category"):
        if k in body and isinstance(body[k], str):
            t[k] = body[k].strip()[:200]
    return save_user_template(t)


@app.post("/api/templates/{tid}/duplicate")
def tpl_duplicate(tid: str):
    t = copy.deepcopy(get_template(tid))
    t.update(id=f"user.{new_id()[:8]}", builtin=False, featured=False, name=f"{t['name']} (ចម្លង)", created=time.time())
    return save_user_template(t)


@app.delete("/api/templates/{tid}")
def tpl_delete(tid: str):
    user_tpl_path(tid).unlink(missing_ok=True)
    with _tpl_lock:
        s = tpl_state()
        s["favorites"] = [x for x in s["favorites"] if x != tid]
        s["recent"] = [x for x in s["recent"] if x != tid]
        save_tpl_state(s)
    return {"ok": True}


@app.get("/api/templates/{tid}/export")
def tpl_export(tid: str):
    t = get_template(tid)
    from urllib.parse import quote
    fname = quote(f"{safe_name(t['name'])}.kvs-template.json")
    return JSONResponse(t, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{fname}"})


@app.post("/api/templates/import")
def tpl_import(file: UploadFile = File(...)):
    try:
        t = json.loads(file.file.read().decode("utf-8-sig"))
    except Exception:
        raise HTTPException(400, "ឯកសារ JSON មិនត្រឹមត្រូវ")
    if not isinstance(t, dict):
        raise HTTPException(400, "ឯកសារ JSON មិនត្រឹមត្រូវ")
    t.update(id=f"user.{new_id()[:8]}", builtin=False, featured=False, created=time.time())
    return save_user_template(t)


@app.post("/api/projects/{pid}/template-save")
def tpl_from_timeline(pid: str, body: dict[str, Any]):
    import templates as T
    project_dir(pid)
    try:
        t = T.timeline_to_template(body.get("project") or read_project(pid), body.get("name") or "",
                                   body.get("category") or "fun", body.get("description") or "")
    except RuntimeError as exc:
        raise HTTPException(400, str(exc))
    t["collection"] = (body.get("collection") or "").strip()[:60]
    return save_user_template(t)


def _run_tpl_analyze(job_id: str, pdir: Path, media: dict[str, Any]) -> None:
    import templates as T
    job = JOBS[job_id]
    try:
        an = load_analyses(pdir, media, job)
        prof = T.media_profile(media, an)
        lib = T.builtin_templates() + user_templates()
        rec = T.recommend(lib, prof, tpl_state().get("uses"))
        brief = {mid: {"motion": round(min(1.0, float(np.mean(a["motion"])) / 0.06), 2) if a.get("motion") else None,
                       "loud": max(a["audio"]) if a.get("audio") else None, "cuts": len(a.get("cuts") or []),
                       "tempo": (a.get("beats") or {}).get("tempo"), "beats": len((a.get("beats") or {}).get("beats") or []),
                       "alpha": a.get("alpha")} for mid, a in an.items()}
        job.update(status="done", progress=1.0, profile=prof, recommendations=rec, analysis=brief)
    except Exception as exc:
        traceback.print_exc()
        job.update(status="error", error=str(exc))


@app.post("/api/projects/{pid}/template-analyze")
def tpl_analyze(pid: str, body: dict[str, Any]):
    pdir = project_dir(pid)
    media = body.get("media") or read_project(pid).get("media", {})
    job_id = new_id()
    JOBS[job_id] = {"id": job_id, "status": "running", "progress": 0.0, "stage": "analyze"}
    threading.Thread(target=_run_tpl_analyze, args=(job_id, pdir, media), daemon=True).start()
    return {"job": job_id}


@app.post("/api/projects/{pid}/template-plan")
def tpl_plan(pid: str, body: dict[str, Any]):
    """Match footage to the template's scenes and run the quality checks (nothing is applied)."""
    import templates as T
    pdir = project_dir(pid)
    t = get_template(body.get("template") or "")
    media = body.get("media") or read_project(pid).get("media", {})
    opts = body.get("opts") or {}
    an = load_analyses(pdir, media)
    st = T.resolve_style(t, body.get("variation"), opts)
    shots = T.plan_shots(t, st, opts)
    fixed = {int(k): v for k, v in (body.get("fixed") or {}).items()}
    asg = T.match(shots, media, an, st, fixed)
    qc = T.quality_check(t, st, shots, asg, media, opts, FONT_INFO)
    return {
        "style": st, "assignments": asg, "qc": qc,
        "shots": [{"scene": s["scene"], "purpose": s.get("purpose", ""), "placeholder": s.get("placeholder"),
                   "special": s.get("special"), "prefer": s.get("prefer"), "dur": round(s["dur"], 2),
                   "speed": s.get("speed", 1)} for s in shots],
    }


@app.post("/api/projects/{pid}/template-generate")
def tpl_generate(pid: str, body: dict[str, Any]):
    import templates as T
    pdir = project_dir(pid)
    t = get_template(body.get("template") or "")
    media = body.get("media") or read_project(pid).get("media", {})
    an = load_analyses(pdir, media)
    try:
        res = T.generate(t=t, variation=body.get("variation"), opts=body.get("opts") or {}, media=media, analyses=an,
                         assignments=body.get("assignments"), pdir=pdir,
                         analyze=lambda p, name: analyze_media(pdir, p, name), fonts=FONT_INFO,
                         fps=float(body.get("fps") or 30))
    except RuntimeError as exc:
        raise HTTPException(400, str(exc))
    with _tpl_lock:
        s = tpl_state()
        s["recent"] = [t["id"]] + [x for x in s["recent"] if x != t["id"]][:11]
        s["uses"][t["id"]] = int(s["uses"].get(t["id"], 0)) + 1
        save_tpl_state(s)
    res.pop("style", None)
    return res


@app.post("/api/templates/{tid}/sample-preview")
def tpl_sample_preview(tid: str, body: dict[str, Any]):
    """Preview a template with clearly-labelled sample cards (no user footage needed) in a preview project."""
    import templates as T
    t = get_template(tid)
    opts = body.get("opts") or {}
    aspect = opts.get("aspect") or t["settings"]["aspect"]
    W, H = T.ASPECTS.get(aspect, (1920, 1080))
    with _tpl_lock:
        s = tpl_state()
        pid = s.get("preview_pid")
        if pid and (PROJECTS_DIR / pid / "project.json").exists():
            shutil.rmtree(PROJECTS_DIR / pid / "media", ignore_errors=True)
            shutil.rmtree(PROJECTS_DIR / pid / "cache", ignore_errors=True)
            (PROJECTS_DIR / pid / "media").mkdir()
            (PROJECTS_DIR / pid / "cache").mkdir()
        else:
            pid, _, _ = new_project("🎞 Template Preview", W, H, 30)
            s["preview_pid"] = pid
            save_tpl_state(s)
    pdir = PROJECTS_DIR / pid
    project = default_project("🎞 Template Preview", W, H, 30)
    colors = [(231, 76, 60), (52, 152, 219), (46, 204, 113), (155, 89, 182), (241, 196, 15), (230, 126, 34),
              (26, 188, 156), (236, 64, 122), (96, 125, 139)]
    st = T.resolve_style(t, body.get("variation"), opts)
    shots = T.plan_shots(t, st, opts)
    cards: dict[str, dict[str, Any]] = {}
    for sh in shots:
        ph = sh.get("placeholder")
        if ph and ph not in cards:
            dst = pdir / "media" / f"sample_{ph.lower()}.png"
            T.make_sample_card(dst, ph, f"Scene {sh['scene'] + 1} · {sh.get('purpose', '')}"
                               .encode("ascii", "ignore").decode() or ph, colors[len(cards) % len(colors)], W, H)
            m = analyze_media(pdir, dst, f"SAMPLE {ph}")
            cards[ph] = m
            project["media"][m["id"]] = m
    asg = [({"media": cards[sh["placeholder"]]["id"], "in": 0, "score": 1, "reason": "sample"} if sh.get("placeholder") else None)
           for sh in shots]
    res = T.generate(t=t, variation=body.get("variation"), opts=opts, media=project["media"], analyses={},
                     assignments=asg, pdir=pdir, analyze=lambda p, name: analyze_media(pdir, p, name), fonts=FONT_INFO)
    project["media"].update(res["media"])
    project["clips"] = res["clips"]
    project["width"], project["height"] = res["width"], res["height"]
    project["name"] = f"🎞 Preview: {t['name']}"
    write_project(pid, project)
    return {"project": pid, "notes": res["notes"]}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "No such job")
    return {k: v for k, v in job.items() if k != "proc"}


@app.post("/api/jobs/{job_id}/cancel")
def job_cancel(job_id: str):
    job = JOBS.get(job_id)
    if job:
        job["cancel"] = True
        if job.get("proc"):
            job["proc"].kill()
    return {"ok": True}


@app.post("/api/projects/{pid}/open-folder")
def open_folder(pid: str, body: dict[str, Any] | None = None):
    d = project_dir(pid) / ((body or {}).get("sub") or "exports")
    d.mkdir(exist_ok=True)
    if hasattr(os, "startfile"):
        os.startfile(str(d))  # type: ignore[attr-defined]
    return {"ok": True, "path": str(d)}


# ------------------------------------------------------------------ plugin packs (packs.py)
def _packs_call(fn, *a):
    import packs as PK
    try:
        return fn(*a)
    except PK.PackError as exc:
        raise HTTPException(400, str(exc))
    except FileNotFoundError:
        raise HTTPException(404, "រកមិនឃើញ pack")


@app.get("/api/packs")
def packs_list():
    import packs as PK
    return {"packs": _packs_call(PK.list_packs)}


@app.get("/api/packs/catalog")
def packs_catalog():
    import packs as PK
    return {"catalog": PK.catalog_list()}


def _run_pack_install(job_id: str, cid: str) -> None:
    import packs as PK
    job = JOBS[job_id]
    try:
        res = PK.install_catalog(cid, job)
        job.update(status="done", progress=1.0, stage="done", **res)
    except Exception as exc:
        traceback.print_exc()
        job.update(status="cancelled" if str(exc) == "cancelled" else "error", error=str(exc))


@app.post("/api/packs/install")
def packs_install(body: dict[str, Any]):
    import packs as PK
    cid = str(body.get("id") or "")
    if not any(c["id"] == cid for c in PK.CATALOG):
        raise HTTPException(404, "Unknown catalog pack")
    job_id = new_id()
    JOBS[job_id] = {"id": job_id, "status": "running", "progress": 0.0, "stage": "start", "pack": cid}
    threading.Thread(target=_run_pack_install, args=(job_id, cid), daemon=True).start()
    return {"job": job_id}


@app.post("/api/packs/import")
def packs_import(file: UploadFile = File(...)):
    import packs as PK
    PK.PACKS_DIR.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(suffix=".zip", dir=str(PK.PACKS_DIR))
    try:
        size = 0
        with os.fdopen(fd, "wb") as fh:
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > PK.MAX_ZIP:
                    raise HTTPException(413, "ឯកសារធំពេក (> 500 MB)")
                fh.write(chunk)
        pack, warn = _packs_call(PK.import_zip, Path(tmp))
        return {"pack": pack, "warnings": warn}
    finally:
        Path(tmp).unlink(missing_ok=True)


@app.post("/api/packs/export")
def packs_export(body: dict[str, Any]):
    import packs as PK
    pdir = project_dir(str(body["pid"])) if body.get("pid") else None
    out, warn = _packs_call(PK.export_pack, body, pdir)
    return {"url": f"/api/packs/exports/{out.name}", "warnings": warn}


@app.get("/api/packs/exports/{name}")
def packs_export_file(name: str):
    import packs as PK
    p = _packs_call(PK.export_file, name)
    return FileResponse(p, media_type="application/zip", filename=name)


@app.get("/api/packs/{pack_id}/zip")
def packs_zip(pack_id: str):
    import packs as PK
    p = _packs_call(PK.zip_installed, pack_id)
    return FileResponse(p, media_type="application/zip", filename=f"{pack_id}.zip")


@app.delete("/api/packs/{pack_id}")
def packs_delete(pack_id: str):
    import packs as PK
    _packs_call(PK.delete_pack, pack_id)
    return {"ok": True}


@app.get("/packs/{pack_id}/{path:path}")
def packs_static(pack_id: str, path: str):
    import packs as PK
    try:
        p = PK.pack_file(pack_id, path)
    except Exception:
        raise HTTPException(404, "not found")
    return FileResponse(p, headers={"Cache-Control": "max-age=3600"})


@app.post("/api/projects/{pid}/pack-media")
def pack_media(pid: str, body: dict[str, Any]):
    """Copy a pack item's file into the project: overlay -> analysed media, LUT -> media/luts/."""
    import packs as PK
    pdir = project_dir(pid)
    pack, item = _packs_call(PK.find_item, str(body.get("ref") or ""))
    if item.get("kind") not in ("overlay", "lut") or not item.get("file"):
        raise HTTPException(400, "item នេះគ្មានឯកសារ (only overlay / lut)")
    src = _packs_call(PK.pack_file, pack["id"], item["file"])
    if item["kind"] == "lut":
        (pdir / "media" / "luts").mkdir(parents=True, exist_ok=True)
        dst = pdir / "media" / "luts" / f"{pack['id']}_{src.name}"
        if not dst.exists():
            shutil.copy2(src, dst)
        return {"lut": f"media/luts/{dst.name}"}
    (pdir / "media").mkdir(exist_ok=True)
    dst = pdir / "media" / f"pack_{pack['id']}_{src.name}"
    if not dst.exists():
        shutil.copy2(src, dst)
    m = analyze_media(pdir, dst, f"🧩 {item.get('name') or item['id']}"[:60])
    for k in ("credit", "license"):
        v = item.get(k) or (pack.get(k) if k == "license" else "")
        if v:
            m[k] = v
    if item.get("alpha"):
        m["alpha"] = True
    if item.get("blend") == "screen":
        m["blend"] = "screen"
    m["pack"] = f"{pack['id']}/{item['id']}"
    return {"media": m}


# ================================================================ AI STUDIO (P0, additive)

def _voice_library() -> list[dict[str, Any]]:
    p = ROOT_DIR / "resources" / "voice_library.json"
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


@app.get("/api/studio/providers")
def studio_providers():
    import providers
    return {"providers": providers.get_providers()}


@app.get("/api/studio/projects")
def studio_projects():
    import studio_store as SS
    return {"projects": SS.list_projects(PROJECTS_DIR)}


@app.post("/api/studio/projects")
def studio_project_create(body: dict[str, Any]):
    import studio_store as SS
    name = str(body.get("name") or "Untitled AI Studio Project").strip()
    ptype = str(body.get("project_type") or "story_to_video").strip() or "story_to_video"
    project = SS.default_project(name=name, project_type=ptype)
    cfg = project.get("config") or {}
    for k in ("language", "target_audience", "category", "tone", "style", "aspect"):
        if body.get(k):
            cfg[k] = body[k]
    if body.get("duration_sec"):
        try:
            cfg["duration_sec"] = max(15, min(600, int(body["duration_sec"])))
        except Exception:
            pass
    project["config"] = cfg
    # the first save of a project already holds its work: keep it (same fields a later save may change)
    _studio_apply_fields(project, body)
    try:
        SS.save(PROJECTS_DIR, project)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return project


_STUDIO_FIELDS = ("name", "project_type", "status", "config", "script", "scenes", "characters",
                  "voice_assignments", "storyboard", "media", "render_jobs")


def _studio_apply_fields(project: dict[str, Any], body: dict[str, Any]) -> None:
    for k in _STUDIO_FIELDS:
        if k in body and body[k] is not None:
            if k == "config" and isinstance(body[k], dict):
                project[k] = {**(project.get(k) or {}), **body[k]}
            else:
                project[k] = body[k]


@app.get("/api/studio/projects/{pid}")
def studio_project_get(pid: str):
    import studio_store as SS
    try:
        return SS.load(PROJECTS_DIR, pid)
    except FileNotFoundError:
        raise HTTPException(404, "AI Studio project not found")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.put("/api/studio/projects/{pid}")
def studio_project_put(pid: str, body: dict[str, Any]):
    import studio_store as SS
    try:
        project = SS.load(PROJECTS_DIR, pid)
    except FileNotFoundError:
        raise HTTPException(404, "AI Studio project not found")
    except ValueError as e:
        raise HTTPException(400, str(e))
    _studio_apply_fields(project, body)  # whitelist of top-level fields
    try:
        SS.save(PROJECTS_DIR, project)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return project


@app.delete("/api/studio/projects/{pid}")
def studio_project_delete(pid: str):
    import studio_store as SS
    if not SS.delete_project(PROJECTS_DIR, pid):
        raise HTTPException(404, "AI Studio project not found")
    return {"ok": True}


_SCRIPT_JOBS: dict[str, dict[str, Any]] = {}


def _studio_script_run(body: dict[str, Any], job: dict[str, Any] | None = None) -> dict[str, Any]:
    import scriptwriter as SW
    topic = str(body.get("topic") or body.get("title") or "").strip()
    source_text = str(body.get("source_text") or "")
    title = str(body.get("title") or "").strip()
    lang = str(body.get("language") or body.get("lang") or "auto")
    tone = str(body.get("tone") or "educational")
    try:
        duration_sec = float(body.get("duration_sec") or body.get("seconds") or 60)
    except Exception:
        duration_sec = 60
    use_ai = bool(body.get("use_ai", True))
    if not topic and not source_text.strip():
        raise HTTPException(400, "topic or source_text is required")
    if use_ai and not any(j.get("status") == "running" for j in list(JOBS.values())):
        unload("tts", "asr")  # voices left on the GPU by the last video make the writing AI crawl
    lang = SW.resolve_language(lang, source_text, topic, title)
    result = SW.generate_script(topic or title or source_text[:60], lang=lang, duration_sec=duration_sec,
                                tone=tone, source_text=source_text, title=title, use_ai=use_ai, job=job)
    if job is not None:
        if job.get("cancel"):
            raise RuntimeError("cancelled")
        job.update(stage="characters", progress=max(0.92, float(job.get("progress") or 0)))
    scenes = result.get("scenes") or []
    characters = SW.merge_characters(SW.detect_characters(scenes, result), result.pop("ai_characters", None))
    assignments = SW.auto_assign_voices(characters, _voice_library(), language=lang)
    return {"script": result, "scenes": scenes, "characters": characters, "voice_assignments": assignments,
            "provider": (result.get("meta") or {}).get("provider", "deterministic")}


@app.post("/api/studio/generate-script")
def studio_generate_script(body: dict[str, Any]):
    """background=true -> {job_id}; poll GET /api/studio/script-jobs/{id} (stage, progress, result)."""
    if not body.get("background"):
        return _studio_script_run(body)
    if not str(body.get("topic") or body.get("title") or "").strip() and not str(body.get("source_text") or "").strip():
        raise HTTPException(400, "topic or source_text is required")
    mode = "source" if str(body.get("source_text") or "").strip() else "topic"
    jid = _start_studio_job(lambda job: _studio_script_run(body, job), mode)
    return {"job_id": jid, "mode": mode}


def _start_studio_job(work: Callable[[dict[str, Any]], Any], mode: str = "") -> str:
    """Run work(job) in a thread; the page polls GET /api/studio/script-jobs/{id} for progress and the result."""
    for old in [k for k, j in _SCRIPT_JOBS.items() if time.time() - j["started"] > 3600]:
        _SCRIPT_JOBS.pop(old, None)
    jid = uuid.uuid4().hex[:10]
    # every key exists from the start: the worker only changes values, so a poll copying the dict at the
    # same moment never sees it change size
    job: dict[str, Any] = {"id": jid, "status": "running", "stage": "start", "progress": 0.02, "mode": mode,
                           "detail": "", "started": time.time(), "cancel": False, "result": None, "error": "",
                           "mt_done": 0, "loading": False, "unit": 0, "units": 0, "unit_text": "", "span": None,
                           "take_scores": [], "last_score": None, "retakes": 0, "done": 0, "total": 0}
    _SCRIPT_JOBS[jid] = job

    def run() -> None:
        try:
            res = work(job)
            if job.get("cancel"):
                job.update(status="cancelled")
            else:
                job.update(status="done", progress=1.0, stage="done", result=res)
        except Exception as e:  # noqa: BLE001 - reported to the page
            msg = getattr(e, "detail", None) or str(e) or e.__class__.__name__
            job.update(status="cancelled" if job.get("cancel") or msg == "cancelled" else "error", error=str(msg))

    threading.Thread(target=run, daemon=True).start()
    return jid


@app.get("/api/studio/script-jobs/{jid}")
def studio_script_job(jid: str):
    job = _SCRIPT_JOBS.get(jid)
    if not job:
        raise HTTPException(404, "job not found")
    return {k: v for k, v in job.items() if k != "cancel"} | {"elapsed": round(time.time() - job["started"], 1)}


@app.post("/api/studio/script-jobs/{jid}/cancel")
def studio_script_job_cancel(jid: str):
    job = _SCRIPT_JOBS.get(jid)
    if job and job["status"] == "running":
        job["cancel"] = True
        job["stage"] = "cancelling"
    return {"ok": True}


@app.post("/api/studio/suggest-setup")
def studio_suggest_setup(body: dict[str, Any]):
    """Suggest project name / type / title / topic / language from the source text (ai=true asks the AI)."""
    import scriptwriter as SW
    text = str(body.get("source_text") or "")
    if not text.strip():
        raise HTTPException(400, "source_text is required")
    if not body.get("ai"):
        return SW.suggest_setup(text)
    if body.get("background"):  # the page shows real progress while the AI reads
        return {"job_id": _start_studio_job(lambda job: SW.suggest_setup_ai(text, job), "suggest")}
    return SW.suggest_setup_ai(text)


@app.post("/api/studio/detect-characters")
def studio_detect_characters(body: dict[str, Any]):
    import scriptwriter as SW
    scenes = body.get("scenes") or []
    script = body.get("script") or {}
    characters = SW.detect_characters(scenes, script)
    return {"characters": characters}


@app.post("/api/studio/assign-voices")
def studio_assign_voices(body: dict[str, Any]):
    import scriptwriter as SW
    characters = body.get("characters") or []
    lang = str(body.get("language") or "km")
    manual = body.get("manual") or {}
    if not isinstance(manual, dict):
        manual = {}
    auto = SW.auto_assign_voices(characters, _voice_library(), language=lang)
    merged = SW.apply_manual_assignments(auto, {str(k): str(v) for k, v in manual.items()})
    return {"voice_assignments": merged, "mode": "auto+manual" if manual else "auto"}


@app.get("/api/studio/voices")
def studio_voices():
    # the shipped speakers and your own (added, cloned); only safe metadata
    keys = ("id", "name", "gender", "age", "note", "popular", "locked", "cloned", "sample_v", "builtin")
    return {"voices": [{k: v[k] for k in keys if k in v} for v in list_voices()]}


PREVIEW_DIR = Path(tempfile.gettempdir()) / "kvs_voice_previews"


@app.post("/api/studio/voice-preview")
def studio_voice_preview(body: dict[str, Any]):
    """Listen before building: the same words read in one or several ways (voice x style) -> background job.

    {text, takes: [{voice, preset, style, cfg, steps, pause_ms, label}], settings: {model, device, lang_mode, ...}}
    Poll /api/studio/script-jobs/{job_id}; result.takes = [{i, label, url, duration}].
    """
    text = str(body.get("text") or "").strip()[:600]
    takes = [t for t in (body.get("takes") or []) if isinstance(t, dict)][:8]
    if not text:
        raise HTTPException(400, "សូមវាយអត្ថបទជាមុនសិន")
    if not takes:
        raise HTTPException(400, "សូមជ្រើសសំឡេងជាមុនសិន")
    for t in takes:
        if t.get("voice"):
            get_voice(str(t["voice"]))
    st = body.get("settings") if isinstance(body.get("settings"), dict) else {}
    base = {k: st[k] for k in ("model", "device", "lang_mode", "lang_split", "speak_numbers", "prosody", "verify")
            if st.get(k) not in (None, "")}

    def work(job: dict[str, Any]) -> dict[str, Any]:
        import soundfile as sf
        PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
        for old in PREVIEW_DIR.glob("*.wav"):
            if time.time() - old.stat().st_mtime > 86400:
                old.unlink(missing_ok=True)
        out = []
        job.update(stage="tts", total=len(takes))
        for i, t in enumerate(takes):
            job.update(done=i, detail=str(t.get("label") or "")[:80], take_scores=[],
                       span=[0.03 + 0.96 * k / len(takes) for k in (i, i + 1)])
            audio, sr, _ = synthesize(text, {**base, "voice": str(t.get("voice") or ""), **_voice_style(t)}, None, job)
            if job.get("cancel"):
                break
            name = f"{job['id']}_{i}.wav"
            sf.write(str(PREVIEW_DIR / name), audio, sr)
            out.append({"i": i, "label": str(t.get("label") or ""), "url": f"/api/studio/voice-preview/{name}",
                        "duration": round(audio.shape[0] / sr, 2)})
        return {"takes": out}

    return {"job_id": _start_studio_job(work, "voice")}


@app.get("/api/studio/voice-preview/{name}")
def studio_voice_preview_file(name: str):
    p = PREVIEW_DIR / name
    if not re.fullmatch(r"[0-9a-f]+_\d+\.wav", name) or not p.exists():
        raise HTTPException(404, "No preview")
    return FileResponse(p, media_type="audio/wav")


# ------------------------------------------------------------------ AI Video Studio
def _aistudio_asr_default(lang: str) -> str:
    return ASR_MODELS[0] if str(lang or "").startswith("km") else ASR_MULTI


def _aistudio_fonts() -> dict[str, dict[str, Any]]:
    return FONT_INFO


try:
    from aistudio import init_context as _aistudio_init, router as _aistudio_router

    _aistudio_init({
        "root": ROOT_DIR,
        "projects_dir": PROJECTS_DIR,
        "jobs": JOBS,
        "new_id": new_id,
        "new_project": new_project,
        "project_dir": project_dir,
        "read_project": read_project,
        "write_project": write_project,
        "analyze_media": analyze_media,
        "ffprobe": ffprobe,
        "run_docvideo": run_docvideo,
        "run_translate_video": run_translate_video,
        "run_dub": run_dub,
        "run_separate": run_separate,
        "run_transcribe": run_transcribe,
        "run_export": run_export,
        "unload": unload,
        "list_voices": list_voices,
        "get_voice": get_voice,
        "load_presets": load_presets_cached,
        "font_info": _aistudio_fonts,
        "asr_default": _aistudio_asr_default,
    })
    app.include_router(_aistudio_router)
except Exception:
    traceback.print_exc()


@app.get("/ai-studio")
def ai_studio_home():
    return FileResponse(STATIC_DIR / "aistudio" / "index.html", headers={"Cache-Control": "no-store"})


# ------------------------------------------------------------------ static
@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-store"})


PROJECTS_DIR.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.mount("/files", StaticFiles(directory=str(PROJECTS_DIR)), name="files")


@app.exception_handler(Exception)
async def all_errors(_, exc: Exception):
    traceback.print_exc()
    return JSONResponse({"detail": str(exc)}, status_code=500)


@app.on_event("startup")
async def _suppress_connection_reset():
    """Silence harmless WinError 10054 when a browser/client drops a connection mid-response."""
    loop = asyncio.get_running_loop()
    default = loop.default_exception_handler

    def handler(loop, context):
        exc = context.get("exception")
        if isinstance(exc, ConnectionResetError):
            return
        if isinstance(exc, OSError) and getattr(exc, "winerror", None) == 10054:
            return
        default(context)

    loop.set_exception_handler(handler)


# ------------------------------------------------------------------ 📊 Project / URL -> Word, PPT & Video
from types import SimpleNamespace  # noqa: E402

import docgen_api  # noqa: E402

app.include_router(docgen_api.make_router(SimpleNamespace(
    synthesize=synthesize, list_voices=list_voices, unload=unload, project_dir=project_dir, analyze_media=analyze_media)))


def main() -> None:
    global NVENC, FONT_INFO
    ap = argparse.ArgumentParser(description="Khmer Video Studio")
    ap.add_argument("--port", type=int, default=7870)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    for binary in ("ffmpeg", "ffprobe"):
        if not shutil.which(binary):
            print(f"[!] '{binary}' not found. Install with: winget install Gyan.FFmpeg")
            sys.exit(1)
    NVENC = render.has_encoder("h264_nvenc")
    FONT_INFO = load_fonts()
    print(f"NVENC GPU encoder: {'yes' if NVENC else 'no'} | fonts: {len(FONT_INFO)} "
          f"({sum(1 for v in FONT_INFO.values() if v.get('khmer'))} Khmer)")
    url = f"http://127.0.0.1:{a.port}"
    if not a.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    print(f"Khmer Video Studio running at {url}")
    uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
