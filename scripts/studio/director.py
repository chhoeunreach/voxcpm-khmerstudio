#!/usr/bin/env python3
"""
director.py — Director control bridge for Khmer Video Studio.

Command the Studio's real timeline editor from a terminal (or from Bionic chat):
create projects, import media, generate Khmer TTS, place / trim / move / split
clips, add titles & subtitles, render MP4. Everything goes through the Studio's
own REST API (http://127.0.0.1:7870), so every edit is a real editor project
you can open, keep refining in the UI, and export.

Stdlib only — runs on any Python 3.10+.

Quick start:
    python scripts/studio/director.py status
    python scripts/studio/director.py up
    python scripts/studio/director.py new "រឿងរបស់ខ្ញុំ"
    python scripts/studio/director.py add latest video.mp4 --track V1
    python scripts/studio/director.py tts latest --text "សួស្តីលោកគ្រូ" --subs
    python scripts/studio/director.py export latest --wait

Note: if a project is open in the browser editor, refresh the tab after
director edits (the UI does not hot-reload external changes).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path
from urllib import error as urlerror
from urllib import request as urlrequest

STUDIO_DIR = Path(__file__).resolve().parent
ROOT_DIR = STUDIO_DIR.parent.parent
STATE_DIR = ROOT_DIR / "studio_data"
PID_FILE = STATE_DIR / "director_server.pid"
LOG_FILE = STATE_DIR / "director_server.log"
JOBS_FILE = STATE_DIR / "director_jobs.json"

DEFAULT_PORT = int(os.environ.get("KHMER_STUDIO_PORT", "7870"))
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".wmv", ".flv", ".mts", ".ts"}
AUDIO_EXTS = {".wav", ".mp3", ".m4a", ".aac", ".ogg", ".flac", ".opus", ".wma"}

try:  # Khmer text on any Windows console
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def fail(msg: str) -> None:
    sys.exit(f"[x] {msg}")


def ok(msg: str) -> None:
    print(f"[ok] {msg}")


# ------------------------------------------------------------------ API client
class Studio:
    def __init__(self, port: int):
        self.base = f"http://127.0.0.1:{port}"

    def call(self, method: str, path: str, body=None, timeout: int = 900):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        req = urlrequest.Request(self.base + path, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json; charset=utf-8")
        try:
            with urlrequest.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urlerror.HTTPError as e:
            fail(f"HTTP {e.code} · {method} {path} · {e.read().decode('utf-8', 'replace')[:400]}")
        except urlerror.URLError:
            fail(f"Studio server is not running on port {self.base.rsplit(':', 1)[1]} — "
                 f"start it with:  python scripts\\studio\\director.py up")

    def upload(self, pid: str, paths: list[Path]) -> dict:
        """Multipart upload to POST /api/projects/{pid}/media (field name: files)."""
        boundary = uuid.uuid4().hex
        body = bytearray()
        for p in paths:
            if not p.exists():
                fail(f"File not found: {p}")
            raw = p.read_bytes()
            body += (f"--{boundary}\r\n"
                     f'Content-Disposition: form-data; name="files"; filename="{p.name}"\r\n'
                     f"Content-Type: application/octet-stream\r\n\r\n").encode("utf-8")
            body += raw + b"\r\n"
        body += f"--{boundary}--\r\n".encode("utf-8")
        req = urlrequest.Request(f"{self.base}/api/projects/{pid}/media",
                                 data=bytes(body), method="POST")
        req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
        try:
            with urlrequest.urlopen(req, timeout=3600) as r:
                return json.loads(r.read().decode("utf-8"))
        except urlerror.HTTPError as e:
            fail(f"Upload failed · HTTP {e.code} · {e.read().decode('utf-8', 'replace')[:400]}")
        except urlerror.URLError:
            fail("Studio server is not running — start it:  python scripts\\studio\\director.py up")


def resolve_pid(studio: Studio, arg: str | None) -> str:
    """Accept an exact id, a unique prefix, or 'latest' (default)."""
    items = studio.call("GET", "/api/projects")
    if not items:
        fail('No projects yet — create one:  director new "Name"')
    if not arg or arg == "latest":
        return items[0]["id"]
    exact = [i["id"] for i in items if i["id"] == arg]
    if len(exact) == 1:
        return exact[0]
    pre = [i["id"] for i in items if i["id"].startswith(arg)]
    if len(pre) == 1:
        return pre[0]
    if len(pre) > 1:
        fail(f"Ambiguous project id '{arg}': {', '.join(pre[:8])}")
    fail(f"Project not found: {arg}")


# ------------------------------------------------------------------ clip factories (mirror static/core.js)
FX_DEFAULT = {"brightness": 1, "contrast": 1, "saturate": 1, "grayscale": 0,
              "sepia": 0, "hue": 0, "blur": 0, "vignette": 0}


def uid() -> str:
    return uuid.uuid4().hex[:8]


def visual_props(w: int, h: int) -> dict:
    return {"x": w / 2, "y": h / 2, "scale": 1, "rot": 0, "opacity": 1, "fit": "fit",
            "flipH": False, "flipV": False, "crop": {"l": 0, "r": 0, "t": 0, "b": 0},
            "kf": {}, "fx": dict(FX_DEFAULT),
            "key": {"on": False, "color": "#00ff00", "similarity": 0.3, "blend": 0.1, "spill": True}}


def media_clip(m: dict, track: str, start: float, w: int, h: int, fps: int) -> dict:
    kind = m.get("kind") or "image"
    dur = 5.0 if kind == "image" else max(1.0 / fps, float(m.get("duration") or 5))
    c = {"id": uid(), "track": track, "type": kind, "media": m["id"],
         "start": round(float(start), 4), "in": 0, "dur": round(dur, 4),
         "speed": 1, "enabled": True, "volume": 1, "mute": False,
         "fadeIn": 0, "fadeOut": 0, "trans": {"type": "none", "dur": 0.5}}
    if kind != "audio":
        c.update(visual_props(w, h))
    return c


def text_clip(track: str, start: float, w: int, h: int, **over) -> dict:
    c = {"id": uid(), "track": track, "type": "text", "start": round(float(start), 4),
         "dur": 4, "enabled": True, "x": w / 2, "y": h / 2,
         "text": "អត្ថបទ", "font": "Kantumruy Pro", "size": 72, "color": "#ffffff",
         "bold": True, "outline": 0, "outlineColor": "#000000", "box": False,
         "boxColor": "#000000", "boxOpacity": 0.6, "boxPad": 16, "shadow": False,
         "scale": 1, "rot": 0, "opacity": 1, "kf": {}, "fadeIn": 0, "fadeOut": 0,
         "trans": {"type": "none", "dur": 0.5}}
    c.update({k: v for k, v in over.items() if v is not None})
    return c


def track_end(project: dict, track: str) -> float:
    ends = [c["start"] + c.get("dur", 0) for c in project.get("clips", [])
            if c.get("track") == track and c.get("enabled", True)]
    return max(ends) if ends else 0.0


def save_project(studio: Studio, pid: str, project: dict) -> None:
    studio.call("PUT", f"/api/projects/{pid}", project)


def clip_label(c: dict, project: dict) -> str:
    if c.get("type") == "text":
        t = (c.get("text") or "").replace("\n", " ")
        return f"text: {t[:40]}"
    m = (project.get("media") or {}).get(c.get("media")) or {}
    return m.get("name") or c.get("media") or "?"


def fmt_t(sec: float) -> str:
    sec = max(0.0, float(sec))
    return f"{int(sec // 60)}:{sec % 60:06.3f}"


# ------------------------------------------------------------------ server lifecycle
def venv_python() -> Path:
    home = Path(os.environ.get("USERPROFILE", str(Path.home())))
    p = home / "voxcpm2-khmer" / ".venv" / "Scripts" / "python.exe"
    return p if p.exists() else Path(sys.executable)


def server_alive(port: int) -> bool:
    try:
        with urlrequest.urlopen(f"http://127.0.0.1:{port}/api/info", timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def cmd_up(a) -> None:
    if server_alive(a.port):
        ok(f"Studio is already running at http://127.0.0.1:{a.port}")
        return
    py = venv_python()
    if py.name.lower().startswith("python") and py == Path(sys.executable):
        print("[!] Using current interpreter — make sure fastapi/uvicorn are installed here.")
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    log = open(LOG_FILE, "ab")
    flags = 0x00000208 if os.name == "nt" else 0  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    proc = subprocess.Popen(
        [str(py), str(STUDIO_DIR / "server.py"), "--port", str(a.port), "--no-browser"],
        cwd=str(ROOT_DIR), stdout=log, stderr=log, stdin=subprocess.DEVNULL,
        creationflags=flags if os.name == "nt" else 0,
    )
    PID_FILE.write_text(str(proc.pid), encoding="utf-8")
    print(f"[*] Starting Khmer Video Studio (pid {proc.pid}, log: {LOG_FILE.name}) ...")
    for _ in range(120):
        time.sleep(1)
        if server_alive(a.port):
            ok(f"Studio is up: http://127.0.0.1:{a.port}")
            return
        if proc.poll() is not None:
            tail = LOG_FILE.read_bytes()[-2000:].decode("utf-8", "replace") if LOG_FILE.exists() else ""
            fail(f"Server exited (code {proc.returncode}). Log tail:\n{tail}")
    fail("Server did not respond within 120s — check log: " + str(LOG_FILE))


def cmd_down(a) -> None:
    pid = None
    if PID_FILE.exists():
        try:
            pid = int(PID_FILE.read_text().strip())
        except ValueError:
            pid = None
    if pid:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                           capture_output=True)
        else:
            try:
                os.kill(pid, 15)
            except ProcessLookupError:
                pass
        PID_FILE.unlink(missing_ok=True)
        ok(f"Studio server stopped (pid {pid}).")
        return
    if server_alive(a.port):
        fail(f"A Studio server is running on port {a.port} but it was not started by director "
             f"(no {PID_FILE.name}). Close it from its window, or use Task Manager.")
    ok("No director-managed server running.")


def cmd_status(a) -> None:
    studio = Studio(a.port)
    if not server_alive(a.port):
        print("[ ] Studio server: NOT RUNNING  →  start with:  director up")
        return
    try:
        info = studio.call("GET", "/api/info", timeout=10)
        projects = studio.call("GET", "/api/projects", timeout=10)
    except SystemExit:
        print("[ ] Studio server: not responding")
        return
    pid_file = PID_FILE.exists()
    print(f"[✓] Studio server: RUNNING at http://127.0.0.1:{a.port}"
          f"{' (director-managed)' if pid_file else ' (started externally)'}")
    print(f"    NVENC GPU encoder: {'yes' if info.get('nvenc') else 'no'} · "
          f"fonts: {len(info.get('fonts') or {})} · TTS presets: {len(info.get('presets') or {})}")
    print(f"    Models: {', '.join(info.get('models') or [])}")
    print(f"    Projects: {len(projects)}")
    for p in projects[:5]:
        age = time.strftime("%Y-%m-%d %H:%M", time.localtime(p.get("mtime", 0)))
        print(f"      · {p['id']}  {p.get('name')}  ({p.get('width')}x{p.get('height')}, {age})")


# ------------------------------------------------------------------ project commands
def cmd_projects(a) -> None:
    studio = Studio(a.port)
    items = studio.call("GET", "/api/projects")
    if not items:
        print("[ ] No projects yet — create one:  director new \"Name\"")
        return
    for p in items:
        age = time.strftime("%Y-%m-%d %H:%M", time.localtime(p.get("mtime", 0)))
        print(f"  {p['id']:<28} {p.get('width')}x{p.get('height')}  {age}  {p.get('name')}")


def cmd_show(a) -> None:
    studio = Studio(a.port)
    pid = resolve_pid(studio, a.pid)
    p = studio.call("GET", f"/api/projects/{pid}")
    clips = p.get("clips", [])
    print(f"Project: {p.get('name')}  [{pid}]")
    print(f"  {p.get('width')}x{p.get('height')} @ {p.get('fps')}fps · "
          f"{len(clips)} clips · {len(p.get('media') or {})} media")
    tracks = {t["id"]: t for t in p.get("tracks", [])}
    by_track: dict[str, list] = {}
    for c in clips:
        by_track.setdefault(c.get("track", "?"), []).append(c)
    order = [t["id"] for t in p.get("tracks", [])]
    for tid in order + [t for t in sorted(by_track) if t not in tracks]:
        cs = sorted(by_track.get(tid, []), key=lambda c: c.get("start", 0))
        t = tracks.get(tid, {})
        print(f"  Track {tid} ({t.get('kind', '?')}{', subtitles' if t.get('subtitle') else ''}): {len(cs)} clips")
        for c in cs:
            s, d = c.get("start", 0), c.get("dur", 0)
            print(f"      {c.get('id')}  {fmt_t(s)} → {fmt_t(s + d)}  ({d:.2f}s)  "
                  f"{c.get('type'):<5}  {clip_label(c, p)}")


def cmd_new(a) -> None:
    studio = Studio(a.port)
    res = studio.call("POST", "/api/projects",
                      {"name": a.name, "width": a.w, "height": a.h, "fps": a.fps})
    ok(f"Created project {res['id']}  ({a.w}x{a.h} @ {a.fps}fps)")


# ------------------------------------------------------------------ edit commands
def cmd_add(a) -> None:
    studio = Studio(a.port)
    pid = resolve_pid(studio, a.pid)
    files = [Path(f) for f in a.files]
    res = studio.upload(pid, files)
    media = res.get("media") or []
    subtitles = res.get("subtitles") or []
    errors = res.get("errors") or []
    for e in errors:
        print(f"[!] {e}")
    if not media and not subtitles:
        fail("Nothing uploaded")
    if media:
        p = studio.call("GET", f"/api/projects/{pid}")
        w, h, fps = p.get("width", 1920), p.get("height", 1080), p.get("fps", 30)
        p.setdefault("media", {})
        start = a.start if a.start is not None else track_end(p, a.track)
        added = []
        for m in media:
            p["media"][m["id"]] = m  # register the uploaded file in the project document
            c = media_clip(m, a.track, start, w, h, fps)
            p["clips"].append(c)
            added.append((c["id"], m.get("name"), c["start"], c["dur"]))
            start += c["dur"]  # ripple: stack after each other
        save_project(studio, pid, p)
        for cid, name, s, d in added:
            ok(f"Clip {cid} · {name} · track {a.track} · {fmt_t(s)} → {fmt_t(s + d)}")
    if subtitles:
        print(f"[i] {len(subtitles)} subtitle cues parsed from .srt (open the project in the "
              f"editor UI to place them on a track, or use: director add latest x.srt)")


def cmd_text(a) -> None:
    studio = Studio(a.port)
    pid = resolve_pid(studio, a.pid)
    p = studio.call("GET", f"/api/projects/{pid}")
    start = a.start if a.start is not None else track_end(p, a.track)
    c = text_clip(a.track, start, p.get("width", 1920), p.get("height", 1080),
                  text=a.text, size=a.size, color=a.color, font=a.font,
                  bold=a.bold, y=a.y, dur=a.dur, outline=a.outline)
    p["clips"].append(c)
    save_project(studio, pid, p)
    ok(f"Text clip {c['id']} on {a.track} · {fmt_t(c['start'])} → {fmt_t(c['start'] + c['dur'])} · \"{a.text[:40]}\"")


def cmd_detect(a) -> None:
    """Offline language analysis — no server needed."""
    text = a.text or ""
    if a.file:
        text = Path(a.file).read_text(encoding="utf-8")
    if not text.strip():
        fail("Empty text — use --text or --file")
    sys.path.insert(0, str(STUDIO_DIR.parent))
    import langmix
    info = langmix.analyze(text)
    chars, pct = info["chars"], info["percent"]
    if chars:
        parts = [f"{k} {v} ({pct[k]}%)" for k, v in sorted(chars.items(), key=lambda kv: -kv[1])]
        print(f"  languages: {', '.join(parts)}")
        print(f"  dominant: {info['dominant'] or '?'} · mixed: {info['mixed']}")
    else:
        print("  (no letters detected)")
    import lexicon
    for mode in langmix.MODES:
        try:
            spoken = lexicon.apply(text, lang_mode=mode)
        except Exception as exc:  # dictionary problems should not hide the analysis
            spoken = f"(error: {exc})"
        mark = "  ← selected" if mode == (a.lang_mode or "auto") else ""
        one = re.sub(r"\s+", " ", spoken)
        print(f"  [{mode:6}] {one[:110]}{mark}")


def cmd_tts(a) -> None:
    studio = Studio(a.port)
    pid = resolve_pid(studio, a.pid)
    body: dict = {"text": a.text}
    if a.lang_mode:
        body["lang_mode"] = a.lang_mode
    for k in ("voice", "preset", "style", "model", "device", "ref_text"):
        v = getattr(a, k, None)
        if v:
            body[k] = v
    if a.pause_ms is not None:
        body["pause_ms"] = a.pause_ms
    if a.max_chars is not None:
        body["max_chars"] = a.max_chars
    if a.verify:
        body["verify"] = True
    for kv in a.set or []:
        if "=" in kv:
            k, v = kv.split("=", 1)
            body[k.strip()] = v.strip()
    t0 = time.time()
    res = studio.call("POST", f"/api/projects/{pid}/tts", body, timeout=7200)
    m = res.get("media") or {}
    segs = res.get("segments") or []
    print(f"[*] TTS done in {time.time() - t0:.1f}s · media {m.get('id')} · {len(segs)} segments")
    p = studio.call("GET", f"/api/projects/{pid}")
    start = a.start if a.start is not None else track_end(p, a.track)
    p.setdefault("media", {})
    if m.get("id"):
        p["media"][m["id"]] = m  # register the generated voice in the project document
    c = media_clip(m, a.track, start, p.get("width", 1920), p.get("height", 1080), p.get("fps", 30))
    p["clips"].append(c)
    placed = 0
    if a.subs and segs:
        for s in segs:
            try:
                ss, se, txt = float(s.get("start", 0)), float(s.get("end", 0)), s.get("text", "")
            except (TypeError, ValueError, AttributeError):
                continue
            if not txt or se <= ss:
                continue
            sc = text_clip("T1", start + ss, p.get("width", 1920), p.get("height", 1080),
                           text=txt, dur=se - ss, size=a.sub_size,
                           y=p.get("height", 1080) * 0.87)
            p["clips"].append(sc)
            placed += 1
    save_project(studio, pid, p)
    ok(f"Voice clip {c['id']} on {a.track} · {fmt_t(c['start'])} → {fmt_t(c['start'] + c['dur'])}")
    if placed:
        ok(f"{placed} subtitle clips added on T1")


def cmd_clip(a) -> None:
    studio = Studio(a.port)
    pid = resolve_pid(studio, a.pid)
    p = studio.call("GET", f"/api/projects/{pid}")
    clips = p.get("clips", [])

    def find(cid: str) -> dict:
        for c in clips:
            if c.get("id", "").startswith(cid):
                return c
        fail(f"Clip not found: {cid}")

    op = a.op
    if op == "list":
        for c in sorted(clips, key=lambda c: c.get("start", 0)):
            s, d = c.get("start", 0), c.get("dur", 0)
            en = "" if c.get("enabled", True) else " [disabled]"
            print(f"  {c.get('id')}  {c.get('track'):<3} {c.get('type'):<5} "
                  f"{fmt_t(s)} → {fmt_t(s + d)} ({d:.2f}s){en}  {clip_label(c, p)}")
        return
    if op == "del":
        c = find(a.cid)
        clips.remove(c)
        if a.ripple:  # pull later clips on the same track back by the removed duration
            shift = c.get("dur", 0)
            for o in clips:
                if o.get("track") == c.get("track") and o.get("start", 0) >= c["start"] + shift - 1e-4:
                    o["start"] = round(o["start"] - shift, 4)
        save_project(studio, pid, p)
        ok(f"Deleted clip {a.cid}" + (" (ripple)" if a.ripple else ""))
        return
    c = find(a.cid)
    if op == "move":
        if a.start is not None:
            c["start"] = round(float(a.start), 4)
        elif a.by is not None:
            c["start"] = round(max(0.0, c.get("start", 0) + float(a.by)), 4)
        else:
            fail("move needs --start SEC or --by SEC")
        save_project(studio, pid, p)
        ok(f"Clip {a.cid} → start {fmt_t(c['start'])}")
        return
    if op == "trim":
        s = float(a.start) if a.start is not None else c.get("start", 0)
        e = float(a.end) if a.end is not None else c.get("start", 0) + c.get("dur", 0)
        if e <= s:
            fail("trim: end must be after start")
        if a.inp is not None:
            c["in"] = float(a.inp)
        c["start"] = round(s, 4)
        c["dur"] = round(e - s, 4)
        save_project(studio, pid, p)
        ok(f"Clip {a.cid} trimmed → {fmt_t(s)} → {fmt_t(e)}")
        return
    if op == "split":
        at = float(a.at)
        fps = p.get("fps", 30)
        if at <= c.get("start", 0) + 1 / fps / 2 or at >= c.get("start", 0) + c.get("dur", 0) - 1 / fps / 2:
            fail("split: --at must be strictly inside the clip")
        c2 = json.loads(json.dumps(c))
        c2["id"] = uid()
        local = at - c["start"]
        c2["start"] = round(at, 4)
        c2["dur"] = round(c["start"] + c["dur"] - at, 4)
        if "in" in c2:
            c2["in"] = (c2.get("in") or 0) + local * (c2.get("speed") or 1)
        c2["trans"] = {"type": "none", "dur": c.get("trans", {}).get("dur", 0.5)}
        c["dur"] = round(at - c["start"], 4)
        clips.append(c2)
        save_project(studio, pid, p)
        ok(f"Split clip {a.cid} at {fmt_t(at)} → new clip {c2['id']}")
        return
    fail(f"Unknown clip op: {op} (list|del|move|trim|split)")


# ------------------------------------------------------------------ jobs / export
def remember_job(job_id: str, pid: str) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        items = json.loads(JOBS_FILE.read_text(encoding="utf-8")) if JOBS_FILE.exists() else []
    except Exception:
        items = []
    items.insert(0, {"job": job_id, "project": pid, "at": time.time()})
    JOBS_FILE.write_text(json.dumps(items[:100], ensure_ascii=False, indent=1), encoding="utf-8")


def poll_job(studio: Studio, job_id: str, timeout: int) -> dict:
    t0 = time.time()
    last = ""
    while time.time() - t0 < timeout:
        j = studio.call("GET", f"/api/jobs/{job_id}", timeout=30)
        status = j.get("status")
        line = f"  [{status}] {j.get('stage') or ''} {int((j.get('progress') or 0) * 100)}%"
        if j.get("error"):
            line += f" · error: {j['error']}"
        if line != last:
            print(line)
            last = line
        if status in ("done", "error", "cancelled"):
            return j
        time.sleep(2)
    fail(f"Job {job_id} still running after {timeout}s")


def cmd_export(a) -> None:
    studio = Studio(a.port)
    pid = resolve_pid(studio, a.pid)
    options: dict = {}
    if a.filename:
        options["filename"] = a.filename
    if a.format:
        options["format"] = a.format
    if a.opts:
        options.update(json.loads(a.opts))
    res = studio.call("POST", f"/api/projects/{pid}/export", {"options": options})
    job_id = res["job"]
    remember_job(job_id, pid)
    ok(f"Export job {job_id} started")
    if a.wait:
        j = poll_job(studio, job_id, a.timeout)
        if j.get("status") == "done":
            outp = j.get("output") or j.get("file") or j.get("result") or ""
            ok(f"Export done: {outp or '(see project exports/ folder)'}")
        else:
            fail(f"Export {j.get('status')}: {j.get('error', '')}")
    else:
        print(f"    poll with:  director job {job_id} --wait")


def cmd_job(a) -> None:
    studio = Studio(a.port)
    j = studio.call("GET", f"/api/jobs/{a.job_id}", timeout=30)
    if a.wait:
        j = poll_job(studio, a.job_id, a.timeout)
    print(json.dumps(j, ensure_ascii=False, indent=1)[:2000])


def cmd_jobs(a) -> None:
    studio = Studio(a.port)
    if not JOBS_FILE.exists():
        print("[ ] No director jobs recorded yet")
        return
    items = json.loads(JOBS_FILE.read_text(encoding="utf-8"))
    for it in items[:20]:
        try:
            j = studio.call("GET", f"/api/jobs/{it['job']}", timeout=10)
            status = j.get("status", "?")
        except SystemExit:
            status = "(server restarted — job gone)"
        age = time.strftime("%m-%d %H:%M", time.localtime(it["at"]))
        print(f"  {it['job']}  project={it['project']}  {age}  {status}")


# ------------------------------------------------------------------ CLI
def main() -> None:
    ap = argparse.ArgumentParser(prog="director.py", description="Director control for Khmer Video Studio")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help="studio port (default 7870)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="is the studio running?").set_defaults(fn=cmd_status)
    sub.add_parser("up", help="start the studio server in the background").set_defaults(fn=cmd_up)
    sub.add_parser("down", help="stop the director-managed server").set_defaults(fn=cmd_down)
    sub.add_parser("projects", help="list editor projects").set_defaults(fn=cmd_projects)

    p = sub.add_parser("new", help="create a new project")
    p.add_argument("name")
    p.add_argument("--w", type=int, default=1920)
    p.add_argument("--h", type=int, default=1080)
    p.add_argument("--fps", type=int, default=30)
    p.set_defaults(fn=cmd_new)

    p = sub.add_parser("show", help="timeline overview of a project")
    p.add_argument("pid", nargs="?", default="latest")
    p.set_defaults(fn=cmd_show)

    p = sub.add_parser("add", help="upload media files and place them on a track")
    p.add_argument("pid", nargs="?", default="latest")
    p.add_argument("files", nargs="+")
    p.add_argument("--track", default="V1")
    p.add_argument("--start", type=float, default=None, help="timeline start in seconds (default: end of track)")
    p.set_defaults(fn=cmd_add)

    p = sub.add_parser("tts", help="generate Khmer TTS and place it on the timeline")
    p.add_argument("pid", nargs="?", default="latest")
    p.add_argument("--text", required=True)
    p.add_argument("--track", default="A1")
    p.add_argument("--voice", help="voice library id (director voices)")
    p.add_argument("--preset", help="voice preset name (voice_presets.json)")
    p.add_argument("--style", help="free-text voice style")
    p.add_argument("--model", help="VoxCPM model id")
    p.add_argument("--device", help="cpu / cuda")
    p.add_argument("--ref-text", dest="ref_text")
    p.add_argument("--pause-ms", dest="pause_ms", type=float)
    p.add_argument("--max-chars", dest="max_chars", type=int)
    p.add_argument("--verify", action="store_true", help="AI listens and retakes unclear lines")
    p.add_argument("--start", type=float, default=None)
    p.add_argument("--subs", action="store_true", help="also add T1 subtitle clips from segments")
    p.add_argument("--sub-size", dest="sub_size", type=int, default=60)
    p.add_argument("--lang-mode", dest="lang_mode", default=None, choices=["auto", "native", "khmer"],
                   help="language reading: auto (default, smart) · native (every language as written) · khmer (all Latin -> Khmer sounds)")
    p.add_argument("--set", action="append", help="extra TTS key=value (repeatable)")
    p.set_defaults(fn=cmd_tts)

    p = sub.add_parser("detect", help="analyze languages in a text (offline, no server needed)")
    p.add_argument("--text", help="text to analyze")
    p.add_argument("--file", help="read text from a file (.txt/.md/...)")
    p.add_argument("--lang-mode", dest="lang_mode", default="auto", choices=["auto", "native", "khmer"])
    p.set_defaults(fn=cmd_detect)

    p = sub.add_parser("text", help="add a text/title clip")
    p.add_argument("pid", nargs="?", default="latest")
    p.add_argument("--text", required=True)
    p.add_argument("--track", default="T2")
    p.add_argument("--start", type=float)
    p.add_argument("--dur", type=float)
    p.add_argument("--size", type=int)
    p.add_argument("--color")
    p.add_argument("--font")
    p.add_argument("--bold", action="store_true", default=None)
    p.add_argument("--outline", type=int)
    p.add_argument("--y", type=float, help="vertical center (default: middle)")
    p.set_defaults(fn=cmd_text)

    p = sub.add_parser("clip", help="timeline clip operations")
    p.add_argument("pid", nargs="?", default="latest")
    p.add_argument("op", choices=["list", "del", "move", "trim", "split"])
    p.add_argument("cid", nargs="?", help="clip id (prefix ok)")
    p.add_argument("--start", type=float)
    p.add_argument("--end", type=float)
    p.add_argument("--by", type=float, help="relative shift seconds (move)")
    p.add_argument("--at", type=float, help="split point seconds")
    p.add_argument("--inp", type=float, help="new source 'in' point (trim)")
    p.add_argument("--ripple", action="store_true", help="pull later clips back (del)")
    p.set_defaults(fn=cmd_clip)

    p = sub.add_parser("export", help="render the timeline (background job)")
    p.add_argument("pid", nargs="?", default="latest")
    p.add_argument("--filename")
    p.add_argument("--format", default=None, help="mp4 / mp3 / wav / srt ...")
    p.add_argument("--opts", help="raw JSON of extra export options")
    p.add_argument("--wait", action="store_true")
    p.add_argument("--timeout", type=int, default=7200)
    p.set_defaults(fn=cmd_export)

    p = sub.add_parser("job", help="inspect one job")
    p.add_argument("job_id")
    p.add_argument("--wait", action="store_true")
    p.add_argument("--timeout", type=int, default=7200)
    p.set_defaults(fn=cmd_job)

    sub.add_parser("jobs", help="list director-recorded jobs").set_defaults(fn=cmd_jobs)

    a = ap.parse_args()
    if a.cmd in ("up", "down"):
        a.fn(a)
        return
    if a.cmd == "status":
        a.fn(a)
        return
    a.fn(a)


if __name__ == "__main__":
    main()