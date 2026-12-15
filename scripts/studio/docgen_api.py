"""Project / URL -> Word, PPT & Video workspace: the HTTP API over doc_video_generator/.

analyze (read the source) -> plan (editable text) -> generate (files). Jobs run in threads and are polled.
server.py passes in what it shares (voices, speech, projects), see make_router.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import uuid
from dataclasses import asdict, fields
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

GEN_DIR = Path(__file__).resolve().parents[2] / "doc_video_generator"
OUT = GEN_DIR / "generated_outputs"
if str(GEN_DIR) not in sys.path:
    sys.path.insert(0, str(GEN_DIR))

PREFIX = "/api/auto-doc-ppt-video"
EDGE = [("km-KH-SreymomNeural", "ស្រីមុំ (ស្រី)", "km"), ("km-KH-PisethNeural", "ពិសិដ្ឋ (ប្រុស)", "km"),
        ("en-US-AriaNeural", "Aria (Female)", "en"), ("en-US-GuyNeural", "Guy (Male)", "en")]
STYLES = {"tutorial", "presentation", "report", "entertainment", "comedy"}
FILES = {"word": "document.docx", "ppt": "presentation.pptx", "video": "tutorial.mp4"}


class Cancelled(Exception):
    pass


def _hex(value: Any, what: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{10}", str(value or "")):
        raise HTTPException(400, f"Bad {what}")
    return str(value)


def _text(value: Any, limit: int) -> str:
    return str(value if value is not None else "").strip()[:limit]


def _texts(value: Any, count: int, limit: int) -> list[str]:
    return [t for t in (_text(v, limit) for v in (value if isinstance(value, list) else [])[:count]) if t]


def _is_url(source: str) -> bool:
    return source.lower().startswith(("http://", "https://"))


def _host(source: str) -> str | None:
    try:
        return urlsplit(source).hostname
    except ValueError:
        return None


def _auth_file(source: str) -> Path:
    """Saved logins are kept per site, so one site's login never replaces another's."""
    u = urlsplit(source)
    origin = f"{u.scheme.lower()}://{u.netloc.lower()}"
    return OUT / "_auth" / f"{hashlib.sha1(origin.encode()).hexdigest()[:20]}.json"


def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(path: Path, data: Any) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def make_router(ctx: SimpleNamespace) -> APIRouter:
    """ctx: synthesize, list_voices, unload, project_dir, analyze_media (all from server.py)."""
    r = APIRouter(prefix=PREFIX)
    jobs: dict[str, dict[str, Any]] = {}
    jobs_lock = threading.Lock()
    heavy = threading.Lock()  # AI writing and speech share one GPU: one at a time

    # -------------------------------------------------------------- jobs
    def start(kind: str, work, busy: bool = False) -> dict[str, str]:
        job_id = uuid.uuid4().hex[:10]
        job = {"kind": kind, "status": "កំពុងចាប់ផ្តើម...", "progress": 0, "waiting_login": False, "done": False,
                              "cancelled": False, "cancel": False, "error": None, "login": threading.Event(), "created": time.time()}
        with jobs_lock:
            for old in [k for k, j in jobs.items() if j["done"] and time.time() - j["created"] > 6 * 3600]:
                del jobs[old]
            jobs[job_id] = job

        def run() -> None:
            locked = False
            try:
                while busy and not locked:
                    locked = heavy.acquire(timeout=0.5)
                    if not locked:
                        job["status"] = "កំពុងរង់ចាំការងារមុន..."
                        check(job)
                work(job_id, job)
                check(job)
                job.update(progress=100, status="✅ រួចរាល់")
            except Exception as exc:
                if job["cancel"]:
                    job.update(cancelled=True, status="បានបោះបង់")
                else:
                    traceback.print_exc()
                    job.update(error=str(exc) or type(exc).__name__, status="❌ មានបញ្ហា")
            finally:
                if locked:
                    heavy.release()
                job.update(waiting_login=False, done=True)

        threading.Thread(target=run, daemon=True).start()
        return {"job_id": job_id}

    def check(job: dict[str, Any]) -> None:
        if job["cancel"]:
            raise Cancelled()

    def get_job(job_id: str) -> dict[str, Any]:
        job = jobs.get(job_id)
        if not job:
            raise HTTPException(404, "រកមិនឃើញការងារនេះ (Job not found)")
        return job

    @r.get("/status/{job_id}")
    def status(job_id: str):
        j = get_job(job_id)
        return {"job_id": job_id, **{k: j.get(k) for k in ("kind", "status", "progress", "waiting_login", "done", "cancelled",
                                                         "error", "analysis", "plan", "result")}}

    @r.post("/cancel/{job_id}")
    def cancel(job_id: str):
        j = get_job(job_id)
        j["cancel"] = True
        j["login"].set()
        return {"ok": True}

    @r.post("/confirm-login/{job_id}")
    def confirm_login(job_id: str):
        get_job(job_id)["login"].set()
        return {"ok": True}

    # -------------------------------------------------------------- source
    @r.get("/voices")
    def voices():
        groups = [{"label": f"🌐 Online · Microsoft Edge ({'ខ្មែរ' if lang == 'km' else 'English'})", "lang": lang,
                   "voices": [{"id": f"edge:{v}", "name": n} for v, n, x in EDGE if x == lang]} for lang in ("km", "en")]
        local = [{"id": f"lib:{v['id']}", "name": v["name"]} for v in ctx.list_voices()]
        if local:
            groups.append({"label": "🖥 ក្នុងម៉ាស៊ីន · VoxCPM2 (GPU)", "lang": "any", "voices": local})
        return {"groups": groups}

    @r.get("/browse-dir")
    def browse_dir():
        # its own process: Tk crashes when its windows are made from changing server threads
        code = ("import sys,tkinter as tk;from tkinter import filedialog;r=tk.Tk();r.withdraw();r.attributes('-topmost',True);"
                "sys.stdout.buffer.write((filedialog.askdirectory(title='Select Project Directory') or '').encode('utf-8'))")
        try:
            out = subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=600)
        except subprocess.TimeoutExpired:
            return {"path": ""}
        if out.returncode:
            raise HTTPException(500, "មិនអាចបើកផ្ទាំងជ្រើសរើស Folder — សូមវាយទីតាំងដោយផ្ទាល់")
        return {"path": out.stdout.decode("utf-8")}

    @r.get("/login")
    def login_state(source: str):
        return {"saved": _is_url(source) and bool(_host(source)) and _auth_file(source).exists()}

    @r.post("/forget-login")
    def forget_login(body: dict[str, Any]):
        source = _text(body.get("source"), 2000)
        if _is_url(source) and _host(source):
            _auth_file(source).unlink(missing_ok=True)
        return {"ok": True}

    def analysis_dir(aid: Any) -> Path:
        d = OUT / "_analysis" / _hex(aid, "analysis id")
        if not (d / "data.json").exists():
            raise HTTPException(404, "ការវិភាគនេះផុតកំណត់ហើយ សូមវិភាគម្តងទៀត")
        return d

    def load_data(aid: Any):
        from extractors import ExtractedProjectData, ExtractedSection
        raw = _read(analysis_dir(aid) / "data.json")
        if not raw:
            raise HTTPException(404, "ការវិភាគនេះអានមិនបាន សូមវិភាគម្តងទៀត")
        raw["sections"] = [ExtractedSection(**s) for s in raw["sections"]]
        return ExtractedProjectData(**raw)

    def shot_url(aid: str, path: str | None) -> str | None:
        return f"{PREFIX}/shot/{aid}/{Path(path).name}" if path else None

    @r.get("/shot/{aid}/{name}")
    def shot(aid: str, name: str):
        if not re.fullmatch(r"[\w\-]+\.png", name):
            raise HTTPException(400, "Bad file name")
        f = analysis_dir(aid) / "shots" / name
        if not f.exists():
            raise HTTPException(404, "File not found")
        return FileResponse(f)

    @r.post("/analyze")
    def analyze(body: dict[str, Any]):
        source = _text(body.get("source"), 2000).strip('"')
        kind = body.get("source_type") or "auto"
        if not source:
            raise HTTPException(400, "សូមបញ្ចូលទីតាំង Directory ឬ URL")
        if kind == "auto":
            kind = "url" if _is_url(source) else "directory"
        if kind == "url":
            if "://" not in source:
                source = ("http://" if re.match(r"(localhost|127\.|192\.168\.|10\.)", source) else "https://") + source
            if not _is_url(source) or not _host(source):
                raise HTTPException(400, "URL មិនត្រឹមត្រូវ (ត្រូវចាប់ផ្តើមដោយ http:// ឬ https://)")
        elif kind != "directory":
            raise HTTPException(400, "Bad source_type")
        elif not Path(source).is_dir():
            raise HTTPException(400, f"រកមិនឃើញ Directory៖ {source}")
        try:
            pages = max(1, min(40, int(body.get("max_pages") or 15)))
        except (TypeError, ValueError):
            raise HTTPException(400, "Bad max_pages")
        interactive = bool(body.get("interactive_login"))

        def work(job_id: str, job: dict[str, Any]) -> None:
            from extractors import extract_from_directory, extract_from_url
            base = OUT / "_analysis"
            base.mkdir(parents=True, exist_ok=True)
            for old in base.iterdir():  # screenshots may show private data: keep them a week only
                if re.fullmatch(r"[0-9a-f]{10}", old.name) and time.time() - old.stat().st_mtime > 7 * 86400:
                    shutil.rmtree(old, ignore_errors=True)
            d = base / job_id

            def progress(pct: float, msg: str) -> None:
                job.update(progress=int(min(99, pct)), status=msg)

            def wait_login() -> None:
                job.update(waiting_login=True, status="🔐 សូម Login ក្នុងផ្ទាំង Browser ដែលបានបើក រួចចុច «បន្ត»")
                ok = job["login"].wait(timeout=600)
                job["waiting_login"] = False
                check(job)
                if not ok:
                    raise RuntimeError("ហួសពេលរង់ចាំ Login (10 នាទី)")

            hooks = {"progress_cb": progress, "cancel_cb": lambda: job["cancel"]}
            try:
                if kind == "url":
                    data = extract_from_url(source, output_dir=str(d / "shots"), max_pages=pages, interactive_login=interactive,
                                            wait_for_login_fn=wait_login if interactive else None,
                                            auth_state_path=str(_auth_file(source)), **hooks)
                else:
                    data = extract_from_directory(source, **hooks)
                check(job)
            except BaseException:
                shutil.rmtree(d, ignore_errors=True)
                raise
            d.mkdir(parents=True, exist_ok=True)
            _write(d / "data.json", asdict(data))
            job["analysis"] = {
                "analysis_id": job_id, "title": data.title, "source": data.source_value, "source_type": data.source_type,
                "summary": data.summary[:600], "tech_stack": data.tech_stack, "features": data.features,
                "warnings": data.warnings, "stats": data.raw_stats,
                "sections": [{"index": i, "title": s.title, "kind": s.kind, "preview": s.content[:220], "source": s.source,
                              "shot": shot_url(job_id, s.screenshot_path)} for i, s in enumerate(data.sections)]}

        return start("analyze", work)

    # -------------------------------------------------------------- plan
    def plan_json(aid: str, plan: Any) -> dict[str, Any]:
        d = asdict(plan)
        for s in d["slides"]:
            p = s.pop("screenshot_path")
            s.update(shot=shot_url(aid, p), shot_id=Path(p).name if p else None)
        return d

    @r.post("/plan")
    def make_plan(body: dict[str, Any]):
        aid = _hex(body.get("analysis_id"), "analysis id")
        data = load_data(aid)
        want = [i for i in (body.get("sections") or []) if isinstance(i, int) and 0 <= i < len(data.sections)]
        if not want:
            raise HTTPException(400, "សូមជ្រើសរើសយ៉ាងហោចណាស់មួយផ្នែក")
        data.sections = [data.sections[i] for i in sorted(set(want))]
        language = "en" if body.get("language") == "en" else "km"
        style = body.get("template_style") if body.get("template_style") in STYLES else "tutorial"
        company, role = _text(body.get("company_name"), 80), _text(body.get("role_name"), 60)

        def work(job_id: str, job: dict[str, Any]) -> None:
            from structurer import build_presentation_plan
            plan = build_presentation_plan(data, language=language, company_name=company, role_name=role, template_style=style)
            if body.get("use_ai", True):
                job.update(status="🤖 កំពុងបើក AI ក្នុងម៉ាស៊ីន... (លើកដំបូងអាចយូរ)", progress=2)
                try:
                    import dubfit
                    import translate
                    import writer
                    writer.enrich(plan, data.sections, dubfit.chat, translate,
                                  lambda p, m: job.update(progress=int(3 + 95 * p), status=m), lambda: job["cancel"], job)
                except Exception as exc:
                    check(job)
                    traceback.print_exc()  # the rule-based text is still a usable draft
                    plan.warnings.append(f"AI មិនដំណើរការ ({shorten_error(exc)}) — បានប្រើអត្ថបទដើមពីប្រភព។")
                finally:
                    ctx.unload("llm", "mt")
            check(job)
            job["plan"] = plan_json(aid, plan)

        return start("plan", work, busy=bool(body.get("use_ai", True)))

    def shorten_error(exc: Exception) -> str:
        return re.sub(r"\s+", " ", str(exc) or type(exc).__name__)[:160]

    def read_plan(aid: str, raw: Any):
        """The plan as edited in the browser. Screenshots are only accepted by name, from this analysis."""
        from structurer import PresentationPlan, SlideItem
        if not isinstance(raw, dict):
            raise HTTPException(400, "Bad plan")
        shots = analysis_dir(aid) / "shots"
        slides = []
        for s in (raw.get("slides") if isinstance(raw.get("slides"), list) else [])[:120]:
            if not isinstance(s, dict):
                continue
            name = str(s.get("shot_id") or "")
            pic = shots / name if re.fullmatch(r"[\w\-]+\.png", name) and (shots / name).exists() else None
            kind = s.get("kind") if s.get("kind") in ("overview", "features", "summary") else "section"
            item = SlideItem(title=_text(s.get("title"), 200), bullets=_texts(s.get("bullets"), 30, 1000),
                             narration=_text(s.get("narration"), 5000), screenshot_path=str(pic) if pic else None, kind=kind,
                             source=_text(s.get("source"), 500))
            if item.title or item.bullets or item.narration:
                slides.append(item)
        if not slides:
            raise HTTPException(400, "ត្រូវមានយ៉ាងហោចណាស់មួយស្លាយ")
        d = {f.name: _text(raw.get(f.name), 4000) for f in fields(PresentationPlan)
             if f.name not in ("tech_stack", "features", "key_files", "slides", "warnings")}
        d["language"] = "en" if d["language"] == "en" else "km"
        d["template_style"] = d["template_style"] if d["template_style"] in STYLES else "tutorial"
        d["title"] = d["title"][:200] or "Untitled"
        return PresentationPlan(**d, slides=slides, warnings=[], **{k: _texts(raw.get(k), 60, 300)
                                                                    for k in ("tech_stack", "features", "key_files")})

    # -------------------------------------------------------------- generate
    def pick_voices(voice: str, multi: bool) -> list[str]:
        edge = {v: lang for v, _, lang in EDGE}
        lib = {v["id"]: v for v in ctx.list_voices()}
        kind, _, vid = voice.partition(":")
        if kind == "edge" and vid in edge:
            other = [v for v, lang in edge.items() if lang == edge[vid] and v != vid]
        elif kind == "lib" and vid in lib:
            me = lib[vid].get("gender")  # the second speaker should be easy to tell apart
            other = sorted((v for v in lib if v != vid), key=lambda v: (lib[v].get("gender") == me, not lib[v].get("locked")))
        else:
            raise HTTPException(400, "រកមិនឃើញសំឡេងនេះ")
        return [voice] + ([f"{kind}:{other[0]}"] if multi and other else [])

    def local_voices(online: list[str]) -> list[str]:
        """Local speakers of the same gender, one voice for the whole video. Only fixed (locked) voices: others change."""
        lib = [v for v in ctx.list_voices() if v.get("locked") and v.get("builtin")]
        out = []
        for v in online:
            want = "male" if "Piseth" in v else "female"
            out += [f"lib:{x['id']}" for x in lib if x.get("gender") == want and x.get("age") in ("young", "adult")][:1]
        return out

    @r.post("/generate")
    def generate(body: dict[str, Any]):
        aid = _hex(body.get("analysis_id"), "analysis id")
        plan = read_plan(aid, body.get("plan"))
        want = [f for f in FILES if f in (body.get("formats") or [])]
        if not want:
            raise HTTPException(400, "សូមជ្រើសរើសប្រភេទឯកសារយ៉ាងហោចណាស់មួយ")
        multi = body.get("voice_mode") == "multi"
        voices = []
        if "video" in want:
            default = "edge:km-KH-SreymomNeural" if plan.language == "km" else "edge:en-US-AriaNeural"
            voices = pick_voices(_text(body.get("voice"), 100) or default, multi)
        captions = body.get("captions", True) is not False

        def work(job_id: str, job: dict[str, Any]) -> None:
            from generators import generate_powerpoint, generate_word
            d = OUT / job_id
            d.mkdir(parents=True, exist_ok=True)
            made: list[tuple[str, Path]] = []
            warnings: list[str] = []
            errors: list[str] = []
            base = 20 if "video" in want else 90  # Word and PowerPoint take seconds, the video takes minutes

            def speak(text: str, voice: str):
                kind, _, vid = voice.partition(":")
                if kind == "edge":
                    from video_generator import edge_speaker
                    return edge_speaker(d / "work", lambda: job["cancel"])(text, vid)
                km = plan.language == "km"
                return ctx.synthesize(text, {"voice": vid, "speak_numbers": km, "lexicon": km, "prosody": km, "max_chars": 90}, None, job_box)

            job_box = _CancelView(job)
            try:
                for n, fmt in enumerate(want):
                    check(job)
                    dst = d / FILES[fmt]
                    try:
                        if fmt == "video":
                            from video_generator import SpeechError, generate_video

                            def video(use: list[str]) -> None:
                                generate_video(plan, str(dst), str(d / "work"), voice=use, speak=speak, captions=captions,
                                               voice_mode="multi" if len(use) > 1 else "single", cancelled=lambda: job["cancel"],
                                               progress=lambda p, m: job.update(progress=int(base + (99 - base) * p), status=m))
                            try:
                                video(voices)
                            except SpeechError:
                                local = local_voices(voices) if plan.language == "km" else []
                                if not local:
                                    raise
                                warnings.append("⚠ សេវាសំឡេង Online មិនឆ្លើយតប — វីដេអូនេះប្រើសំឡេងក្នុងម៉ាស៊ីន (VoxCPM2) ជំនួស។")
                                voices[:] = local
                                video(voices)
                            made += [("video", dst), ("srt", dst.with_suffix(".srt"))]
                        else:
                            job.update(progress=5 + base * n // 2, status=f"📄 កំពុងបង្កើត {'Word' if fmt == 'word' else 'PowerPoint'}...")
                            (generate_word if fmt == "word" else generate_powerpoint)(plan, str(dst))
                            made.append((fmt, dst))
                    except Exception as exc:
                        check(job)
                        traceback.print_exc()
                        errors.append(f"{fmt}: {shorten_error(exc)}")
                check(job)
                if not made:
                    raise RuntimeError("; ".join(errors))
                warnings += [f"⚠ បង្កើតមិនបាន — {e}" for e in errors]
                files = [{"kind": k, "name": f.name, "size": f.stat().st_size, "url": f"{PREFIX}/download/{job_id}/{f.name}"}
                         for k, f in made if f.exists()]
                _write(d / "job.json", {"job_id": job_id, "title": plan.title, "created": time.time(), "source": plan.source,
                                        "language": plan.language, "files": files})
                job["result"] = {"title": plan.title, "files": files, "warnings": warnings}
            finally:
                shutil.rmtree(d / "work", ignore_errors=True)
                if not (d / "job.json").exists():
                    shutil.rmtree(d, ignore_errors=True)
                if any(v.startswith("lib:") for v in voices):
                    ctx.unload("tts")

        return start("generate", work, busy="video" in want)

    # -------------------------------------------------------------- results
    def record(job_id: str) -> tuple[Path, dict[str, Any]]:
        d = OUT / _hex(job_id, "job id")
        rec = _read(d / "job.json")
        if not rec:
            raise HTTPException(404, "រកមិនឃើញឯកសារ (File not found)")
        return d, rec

    @r.get("/download/{job_id}/{filename}")
    def download(job_id: str, filename: str, dl: int = 0):
        d, rec = record(job_id)
        if filename not in [f["name"] for f in rec["files"]] or not (d / filename).exists():
            raise HTTPException(404, "File not found")
        nice = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", rec["title"]).strip()[:80] or "document"
        return FileResponse(d / filename, filename=nice + Path(filename).suffix,
                            content_disposition_type="inline" if filename.endswith(".mp4") and not dl else "attachment")

    @r.get("/history")
    def history():
        items = [x for x in (_read(f) for f in OUT.glob("*/job.json")) if x] if OUT.exists() else []
        return {"items": sorted(items, key=lambda x: -x["created"])}

    @r.delete("/history/{job_id}")
    def history_delete(job_id: str):
        d, _ = record(job_id)
        try:  # job.json last: a video still open in a player keeps its entry, so it can be deleted later
            for f in sorted(d.iterdir(), key=lambda f: f.name == "job.json"):
                shutil.rmtree(f) if f.is_dir() else f.unlink()
            d.rmdir()
        except PermissionError:
            raise HTTPException(409, "ឯកសារកំពុងបើកប្រើ — សូមបិទវីដេអូ ឬឯកសារនោះ រួចលុបម្តងទៀត")
        return {"ok": True}

    @r.post("/import")
    def import_video(body: dict[str, Any]):
        d, rec = record(str(body.get("job_id") or ""))
        src = d / FILES["video"]
        if not src.exists():
            raise HTTPException(404, "មិនមានវីដេអូ")
        pdir = ctx.project_dir(str(body.get("project_id") or ""))
        (pdir / "media").mkdir(exist_ok=True)
        dst = pdir / "media" / f"{uuid.uuid4().hex[:6]}_tutorial.mp4"
        shutil.copyfile(src, dst)
        return {"media": ctx.analyze_media(pdir, dst, f"{rec['title'][:60]}.mp4")}

    return r


class _CancelView(dict):
    """What synthesize() gets as its job: it can see Cancel, but cannot overwrite our progress."""

    def __init__(self, job: dict[str, Any]):
        super().__init__()
        self._job = job

    def get(self, key: Any, default: Any = None) -> Any:
        return self._job["cancel"] if key == "cancel" else super().get(key, default)
