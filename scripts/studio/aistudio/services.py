"""Orchestration services for the AI Video Studio.

Everything that is expensive (LLM, translation, ASR, TTS, separation, render) is
delegated to the existing background-job functions supplied by ``server.py``.
This module never renders inside a request and never invents a result when a
provider is unavailable.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import traceback
import uuid
import zipfile
from pathlib import Path
from typing import Any, Callable

from . import content
from .providers import ProviderRegistry
from .store import StudioStore, now, _atomic_json

STAGES: dict[str, list[tuple[str, str]]] = {
    "story": [
        ("script", "Script"), ("scenes", "Scenes"), ("characters", "Characters"),
        ("voices", "Voices"), ("storyboard", "Storyboard"), ("build", "Narration & Timeline"),
        ("render", "Render"),
    ],
    "website": [
        ("capture", "Read website"), ("script", "Script"), ("scenes", "Scenes"), ("storyboard", "Screenshots"),
        ("build", "Narration & Timeline"), ("render", "Render"),
    ],
    "autoedit": [
        ("upload", "Upload"), ("transcribe", "Speech analysis"), ("captions", "Captions"),
        ("assemble", "Timeline"), ("render", "Render"),
    ],
    "dubbing": [
        ("upload", "Upload"), ("translate", "Transcribe & translate"), ("review", "Review translation"),
        ("voices", "Voice assignment"), ("dub", "Khmer voices"), ("separate", "Stem separation"),
        ("assemble", "Mix & timeline"), ("render", "Render"),
    ],
}

ASPECTS = {
    "16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080), "4:5": (1080, 1350),
}
STATUS_TERMINAL = {"done", "error", "cancelled"}


def _safe(name: str, fallback: str = "file") -> str:
    name = re.sub(r"[^\w.\-\u1780-\u17FF ]+", "_", name or "").strip()
    return (name or fallback)[:100]


def _json_load(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _rect(raw: Any) -> list[float] | None:
    """[x, y, w, h] as fractions of the picture, cut to the picture; None when it is not one."""
    try:
        x, y, w, h = (float(v) for v in raw)
        x1, y1 = min(1.0, x + w), min(1.0, y + h)
        x, y = max(0.0, x), max(0.0, y)
    except (TypeError, ValueError):
        return None
    return [round(v, 4) for v in (x, y, x1 - x, y1 - y)] if x1 - x > 0.001 and y1 - y > 0.001 else None


class StudioService:
    def __init__(self, ctx: dict[str, Any], store: StudioStore, providers: ProviderRegistry):
        self.ctx = ctx
        self.store = store
        self.providers = providers
        self.jobs: dict[str, dict[str, Any]] = ctx["jobs"]
        self._queue: list[dict[str, Any]] | None = None
        self._queue_lock = threading.RLock()
        self._queue_worker: threading.Thread | None = None

    # ------------------------------------------------------------- helpers
    def project(self, sid: str) -> dict[str, Any]:
        data = self.store.get_project(sid)
        self._init_stages(data)
        return data

    def _init_stages(self, data: dict[str, Any]) -> None:
        stages = STAGES.get(str(data.get("type")), [])
        have = {s.get("id") for s in data.get("stages", [])}
        if not data.get("stages"):
            data["stages"] = [{"id": sid, "label": label, "status": "pending"} for sid, label in stages]
        else:
            for sid, label in stages:
                if sid not in have:
                    data["stages"].append({"id": sid, "label": label, "status": "pending"})

    def set_stage(self, sid: str, stage: str, status: str, note: str = "") -> dict[str, Any]:
        data = self.project(sid)
        self._init_stages(data)
        for row in data["stages"]:
            if row["id"] == stage:
                row["status"] = status
                row["note"] = note
                row["at"] = now()
        return self.store.save_project(data)

    def set_status(self, sid: str, status: str) -> None:
        data = self.store.get_project_optional(sid)
        if data:
            data["status"] = status
            self.store.save_project(data)

    def _editor_dir(self, data: dict[str, Any]) -> Path:
        pid = data.get("editor_pid")
        if not pid:
            raise ValueError("This project has no linked editor project yet")
        return self.ctx["project_dir"](str(pid))

    def snapshot(self, data: dict[str, Any], label: str) -> str | None:
        """Copy the editor project JSON before mutating it (simple version history)."""
        pid = data.get("editor_pid")
        if not pid:
            return None
        try:
            src = self.ctx["project_dir"](str(pid)) / "project.json"
            if not src.exists():
                return None
            vdir = self.store.project_dir(str(data["id"])) / "versions"
            vdir.mkdir(parents=True, exist_ok=True)
            name = f"{time.strftime('%Y%m%d_%H%M%S')}_{_safe(label, 'v')[:28]}.json"
            shutil.copy2(src, vdir / name)
            versions = sorted(vdir.glob("*.json"))
            for old in versions[:-20]:
                old.unlink(missing_ok=True)
            return name
        except Exception:
            traceback.print_exc()
            return None

    def checkpoint(self, sid: str, label: str) -> None:
        """Create an autosave restore point of the studio project before a mutation."""
        try:
            self.store.snapshot_project(sid, label)
        except Exception:
            traceback.print_exc()

    def _spawn(self, kind: str, sid: str, target: Callable[[str], None], *,
               after: Callable[[str, dict[str, Any]], None] | None = None,
               stage: str | None = None) -> str:
        jid = self.ctx["new_id"]()
        self.jobs[jid] = {"id": jid, "status": "running", "progress": 0.0, "stage": kind, "project": sid}
        self.store.record_job(jid, sid, kind)
        if stage:
            self.set_stage(sid, stage, "running")
        self.set_status(sid, "processing" if kind not in ("render",) else "rendering")

        def run() -> None:
            try:
                target(jid)
                st = self.jobs.get(jid, {})
                # A target that returns without raising succeeded.  The registry entry starts as
                # "running", so passing that through would leave completed jobs looking active and
                # make the `after` callback below treat real results as failures.
                if st.get("status") not in ("error", "cancelled"):
                    st["status"] = "done"
                    st["progress"] = 1.0
                if after:
                    after(jid, st)
                self.store.update_job(jid, status=st.get("status", "done"), progress=st.get("progress", 1.0),
                                      error=st.get("error", ""))
            except Exception as exc:
                traceback.print_exc()
                self.jobs.setdefault(jid, {})["status"] = "error"
                self.jobs[jid]["error"] = str(exc)
                self.store.update_job(jid, status="error", error=str(exc))
                if stage:
                    self.set_stage(sid, stage, "error", str(exc))
                self.set_status(sid, "failed")
            finally:
                self.store.add_usage(jobs=1, **{f"jobs_{kind}": 1})

        threading.Thread(target=run, daemon=True, name=f"aistudio-{kind}").start()
        return jid

    def _job_state(self, jid: str) -> dict[str, Any]:
        job = self.jobs.get(jid, {})
        return {k: v for k, v in job.items() if k not in ("proc", "rows", "results", "segments")}

    def _finish_stage(self, kind: str, sid: str, job: dict[str, Any], stage: str | None = None) -> None:
        ok = job.get("status") == "done"
        if stage:
            self.set_stage(sid, stage, "done" if ok else "error", str(job.get("error") or "")[:300])
        self.set_status(sid, "draft" if ok else "failed")

    # ------------------------------------------------------------- dashboard
    def dashboard(self) -> dict[str, Any]:
        projects = self.store.list_projects()
        editor = self._editor_projects()
        active = [j for j in self.jobs.values() if j.get("status") == "running"]
        failed = [j for j in self.jobs.values() if j.get("status") == "error"]
        completed = sum(1 for p in projects if p.get("status") == "completed")
        by_status: dict[str, int] = {}
        for p in projects:
            by_status[str(p.get("status", "draft"))] = by_status.get(str(p.get("status", "draft")), 0) + 1
        usage = self.store.usage()
        storage = self.store.storage_bytes()
        outputs = []
        for p in projects:
            for out in (p.get("render") or {}).get("outputs", [])[-2:]:
                outputs.append({**out, "project": p.get("title"), "sid": p.get("id")})
        return {
            "counts": {
                "projects": len(projects),
                "completed": completed,
                "processing": by_status.get("processing", 0) + by_status.get("rendering", 0),
                "failed": len(failed),
                "drafts": by_status.get("draft", 0),
                "editor_projects": len(editor),
            },
            "render_seconds": round(float(usage.get("render_seconds", 0)), 1),
            "generation": usage,
            "costs": {"local": 0.0, "estimated_usd": 0.0,
                      "note": "All enabled providers are local. Remote provider costs depend on your contract."},
            "storage": storage,
            "recent_projects": projects[:8],
            "editor_projects": editor[:8],
            "activity": self.store.activity(20),
            "queue": sorted([self._job_state(j["id"]) | {"project_title": self._title(j.get("project"))}
                             for j in self.jobs.values()], key=lambda x: x.get("id", ""), reverse=True)[:20],
            "outputs": outputs[-8:],
            "stages": STAGES,
        }

    def _title(self, sid: str | None) -> str:
        if not sid:
            return ""
        p = self.store.get_project_optional(str(sid))
        return str(p.get("title") or "") if p else ""

    def _editor_projects(self) -> list[dict[str, Any]]:
        out = []
        root: Path = self.ctx["projects_dir"]
        for d in root.iterdir() if root.exists() else []:
            pj = d / "project.json"
            if not pj.exists():
                continue
            try:
                data = _json_load(pj, {})
                out.append({"id": d.name, "name": data.get("name", d.name), "mtime": pj.stat().st_mtime,
                            "width": data.get("width"), "height": data.get("height"),
                            "clips": len(data.get("clips") or [])})
            except Exception:
                continue
        out.sort(key=lambda x: -float(x.get("mtime") or 0))
        return out

    # ------------------------------------------------------------- projects
    def create(self, body: dict[str, Any]) -> dict[str, Any]:
        kind = str(body.get("type") or "story")
        data = self.store.create_project(str(body.get("title") or "Untitled"), kind)
        self._init_stages(data)
        aspect = str(body.get("aspect") or "16:9")
        w, h = ASPECTS.get(aspect, ASPECTS["16:9"])
        settings = data["settings"]
        settings.update({"aspect": aspect, "width": w, "height": h,
                         "target_lang": body.get("target_lang") or "km",
                         "source_lang": body.get("source_lang") or "auto",
                         "voice": body.get("voice") or settings["voice"]})
        data["description"] = str(body.get("description") or "")[:2000]
        data["source_lang"] = str(body.get("source_lang") or "auto")
        data["target_lang"] = str(body.get("target_lang") or "km")
        self.store.save_project(data)
        return data

    def list(self, kind: str = "", status: str = "", q: str = "", archived: bool = False,
             include_deleted: bool = False, tag: str = "", sort: str = "updated",
             order: str = "desc") -> list[dict[str, Any]]:
        out = []
        for p in self.store.list_projects(include_deleted=include_deleted):
            if bool(p.get("archived")) != bool(archived):
                continue
            if kind and p.get("type") != kind:
                continue
            if status and p.get("status") != status:
                continue
            if tag and tag not in (p.get("tags") or []):
                continue
            if q:
                hay = f"{p.get('title', '')} {p.get('description', '')} {' '.join(p.get('tags') or [])}"
                if q.lower() not in hay.lower():
                    continue
            out.append(p)
        keyfn = {
            "updated": lambda x: float(x.get("updated") or 0),
            "created": lambda x: float(x.get("created") or 0),
            "title": lambda x: str(x.get("title") or "").lower(),
            "status": lambda x: str(x.get("status") or ""),
        }.get(sort, lambda x: float(x.get("updated") or 0))
        out.sort(key=keyfn, reverse=(order != "asc"))
        return out

    def save_tags(self, sid: str, tags: list[str]) -> dict[str, Any]:
        data = self.project(sid)
        clean: list[str] = []
        for t in tags or []:
            t = str(t).strip()[:30]
            if t and t not in clean:
                clean.append(t)
        data["tags"] = clean[:20]
        self.store.save_project(data)
        return data

    def tags(self) -> list[str]:
        seen: set[str] = set()
        for p in self.store.list_projects(include_deleted=True):
            for t in p.get("tags") or []:
                if t:
                    seen.add(str(t))
        return sorted(seen, key=lambda x: x.lower())

    def get(self, sid: str) -> dict[str, Any]:
        data = self.project(sid)
        data["_media"] = self._project_media(data)
        data["_voices"] = [{"id": v["id"], "name": v.get("name"), "gender": v.get("gender"),
                            "age": v.get("age"), "note": v.get("note")} for v in self.ctx["list_voices"]()]
        data["_jobs"] = [j for j in self.store.jobs() if j.get("project") == sid][-20:]
        return data

    def _project_media(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        pid = data.get("editor_pid")
        if not pid:
            return []
        try:
            project = self.ctx["read_project"](str(pid))
        except Exception:
            return []
        out = [{"id": m.get("id"), "name": m.get("name"), "kind": m.get("kind"),
                "duration": m.get("duration"), "file": m.get("file"),
                "url": f"/files/{pid}/{m.get('file')}" if m.get("file") else ""}
               for m in (project.get("media") or {}).values()]
        return out

    # ------------------------------------------------------------- document upload / extraction
    def extract_document(self, sid: str, filename: str, stream: Any) -> dict[str, Any]:
        data = self.project(sid)
        ext = Path(filename or "").suffix.lower()
        if ext not in (".txt", ".docx", ".pptx", ".pdf"):
            raise ValueError("Unsupported document. Use .txt, .docx, .pptx or .pdf")
        dst = self.store.project_dir(sid) / "source" / f"{uuid.uuid4().hex[:8]}{ext}"
        dst.parent.mkdir(parents=True, exist_ok=True)
        with dst.open("wb") as fh:
            shutil.copyfileobj(stream, fh, 1024 * 1024)
        text = self._read_document(dst)
        if not text.strip():
            raise ValueError("រកមិនឃើញអត្ថបទក្នុងឯកសារនេះ (no text found)")
        data.setdefault("source", {})["document"] = {"name": _safe(filename), "path": str(dst),
                                                     "chars": len(text)}
        self.store.save_project(data)
        return {"text": text[:500_000], "chars": len(text), "name": _safe(filename)}

    def _read_document(self, path: Path) -> str:
        ext = path.suffix.lower()
        if ext == ".txt":
            raw = path.read_bytes()
            for enc in ("utf-8-sig", "utf-16", "cp1252"):
                try:
                    return raw.decode(enc)
                except UnicodeDecodeError:
                    continue
            return raw.decode("utf-8", errors="replace")
        if ext == ".docx":
            import docx
            doc = docx.Document(str(path))
            parts = [p.text for p in doc.paragraphs]
            for table in doc.tables:
                for row in table.rows:
                    parts.append(" | ".join(c.text for c in row.cells))
            return "\n".join(x for x in parts if x.strip())
        if ext == ".pptx":
            from pptx import Presentation
            prs = Presentation(str(path))
            parts = []
            for i, slide in enumerate(prs.slides, 1):
                texts = [s.text for s in slide.shapes if hasattr(s, "text") and s.text.strip()]
                notes = ""
                if slide.has_notes_slide:
                    notes = slide.notes_slide.notes_text_frame.text
                parts.append(f"Slide {i}\n" + "\n".join(texts + ([notes] if notes.strip() else [])))
            return "\n\n".join(parts)
        if ext == ".pdf":
            pdftotext = shutil.which("pdftotext")
            if pdftotext:
                out = subprocess.run([pdftotext, "-layout", str(path), "-"], capture_output=True, timeout=120)
                if out.returncode == 0:
                    return out.stdout.decode("utf-8", errors="replace")
            try:
                import pypdf  # type: ignore
                return "\n".join((p.extract_text() or "") for p in pypdf.PdfReader(str(path)).pages)
            except Exception as exc:
                raise ValueError("PDF text needs pdftotext or the 'pypdf' package: " + str(exc))
        return ""

    # ------------------------------------------------------------- script
    def generate_script(self, sid: str, body: dict[str, Any]) -> dict[str, Any]:
        data = self.project(sid)
        self.checkpoint(sid, "before-generate")
        topic = str(body.get("topic") or "").strip()
        source = str(body.get("source_text") or "").strip()
        if not topic and not source:
            raise ValueError("សូមវាយប្រធានបទ ឬដាក់អត្ថបទ (topic or source text required)")
        lang = str(body.get("lang") or data.get("target_lang") or "km")
        seconds = float(body.get("seconds") or data["settings"].get("duration") or 60)
        tone = str(body.get("tone") or "story")
        mt = str(body.get("mt_model") or "1.3B")
        self.set_status(sid, "generating")

        def target(jid: str) -> None:
            self.jobs[jid].update(stage="script", progress=0.05)
            result = self._write_script(topic, source, lang, seconds, tone, mt, self.jobs[jid])
            self.jobs[jid]["result"] = result

        def after(jid: str, job: dict[str, Any]) -> None:
            if job.get("status") != "done":
                self._finish_stage("script", sid, job, "script")
                return
            r = job.get("result") or {}
            d = self.project(sid)
            scenes = content.normalize_scenes(r.get("scenes") or [], lang)
            d["script"] = {"title": r.get("title") or d.get("title"), "scenes": scenes,
                           "moods": r.get("moods") or [], "words": r.get("words") or 0,
                           "topic": topic, "source_lang": lang}
            if not d.get("title") or d["title"] == "Untitled":
                d["title"] = r.get("title") or topic[:80]
            d["settings"]["duration"] = seconds
            d["status"] = "draft"
            self.store.save_project(d)
            self.set_stage(sid, "script", "done")
            self.set_stage(sid, "scenes", "done" if scenes else "pending")
            self.store.log_activity("script.generated", f"AI សរសេរ Script {len(scenes)} Scene", sid)

        return {"job": self._spawn("ai-script", sid, target, after=after, stage="script")}

    def _write_script(self, topic: str, source: str, lang: str, seconds: float, tone: str,
                      mt: str, job: dict[str, Any]) -> dict[str, Any]:
        import scriptgen as SG
        # source document: the local LLM rewrites/condenses it when available, otherwise the
        # existing deterministic scene splitter is used (still a real result, clearly labelled).
        if source:
            words = len(source.split())
            if words > 40:
                try:
                    import dubfit as DF
                    job.update(stage="script", progress=0.1)
                    with DF.progress_span(job, 0.1, 0.7, "🤖 Writing the script"):
                        raw = DF.chat(
                            "You write a narrated video script in English. Keep every real fact from the source. "
                            "Reply with JSON only: {\"title\":..., \"scenes\":[{\"title\":...,\"text\":...,\"visual\":...}]}.",
                            f"Source:\n{source[:12000]}\n\nMake about {max(3, int(seconds / 12))} scenes, "
                            f"total about {int(seconds * 2.3)} words.", max_new_tokens=2400, temperature=0.3)
                    parsed = self._parse_script_json(raw)
                    if parsed.get("scenes"):
                        if lang == "km":
                            job.update(stage="translate", progress=0.7)
                            import translate as TR
                            texts = [parsed.get("title", "")] + [s["title"] for s in parsed["scenes"]] + \
                                    [s["text"] for s in parsed["scenes"]]
                            with DF.progress_span(job, 0.7, 0.97, "🌐 Translating to Khmer"):
                                out = TR.translate(texts, "en", "km", mt, job)
                            pos = 0
                            parsed["title"] = out[pos]; pos += 1
                            for s in parsed["scenes"]:
                                s["title"] = out[pos]; pos += 1
                            for s in parsed["scenes"]:
                                s["text"] = out[pos]; pos += 1
                        parsed["lang"] = lang
                        return parsed
                except Exception:
                    traceback.print_exc()
            scenes = self._scenes_from_text(source, seconds)
            return {"title": topic or (scenes[0]["title"] if scenes else "Script"),
                    "scenes": scenes, "lang": lang, "words": len(source.split())}
        return SG.write(topic, lang, seconds, tone, mt, 0, "", job)

    @staticmethod
    def _parse_script_json(raw: str) -> dict[str, Any]:
        m = re.search(r"\{.*\}", raw or "", re.S)
        if not m:
            return {}
        txt = m.group(0)
        for attempt in (txt, re.sub(r",\s*([\]}])", r"\1", txt)):
            try:
                d = json.loads(attempt)
                if isinstance(d, dict):
                    return d
            except Exception:
                continue
        return {}

    @staticmethod
    def _scenes_from_text(text: str, seconds: float) -> list[dict[str, Any]]:
        sentences = [s.strip() for s in re.split(r"(?<=[។៕.!?])\s+|\n+", text) if s.strip()]
        if not sentences:
            return []
        target = max(1, int(round(seconds / 15)))
        per = max(1, len(sentences) // target)
        out = []
        for i in range(0, len(sentences), per):
            chunk = " ".join(sentences[i:i + per])
            out.append({"title": f"Scene {len(out) + 1}", "text": chunk, "visual": ""})
        return out

    def save_script(self, sid: str, body: dict[str, Any]) -> dict[str, Any]:
        d = self.project(sid)
        self.checkpoint(sid, "before-script-save")
        scenes = content.normalize_scenes(body.get("scenes") or (d.get("script") or {}).get("scenes") or [],
                                          str(body.get("lang") or d.get("target_lang") or "km"))
        d["script"] = {**(d.get("script") or {}), "title": body.get("title") or (d.get("script") or {}).get("title", ""),
                       "scenes": scenes}
        if body.get("title"):
            d["title"] = str(body["title"])[:120]
        self.store.save_project(d)
        self.set_stage(sid, "scenes", "done" if scenes else "pending")
        return d

    def split_scene(self, sid: str, index: int, at: str | None) -> dict[str, Any]:
        d = self.project(sid)
        scenes = list((d.get("script") or {}).get("scenes") or [])
        if not (0 <= index < len(scenes)):
            raise ValueError("Scene not found")
        a, b = content.split_scene(scenes[index], at)
        a["id"] = scenes[index].get("id") or a["id"]  # the first half keeps its storyboard picture
        scenes[index:index + 1] = [a, b]
        for i, s in enumerate(scenes):
            s["num"] = i + 1
        d["script"]["scenes"] = scenes
        self.store.save_project(d)
        return d

    def merge_scenes(self, sid: str, index: int) -> dict[str, Any]:
        d = self.project(sid)
        scenes = list((d.get("script") or {}).get("scenes") or [])
        if not (0 <= index < len(scenes) - 1):
            raise ValueError("No next scene to merge")
        merged = content.merge_scenes(scenes[index], scenes[index + 1])
        scenes[index:index + 2] = [merged]
        for i, s in enumerate(scenes):
            s["num"] = i + 1
        d["script"]["scenes"] = scenes
        self.store.save_project(d)
        return d

    def delete_scene(self, sid: str, index: int) -> dict[str, Any]:
        d = self.project(sid)
        scenes = list((d.get("script") or {}).get("scenes") or [])
        if not (0 <= index < len(scenes)):
            raise ValueError("Scene not found")
        scenes.pop(index)
        for i, s in enumerate(scenes):
            s["num"] = i + 1
        d["script"]["scenes"] = scenes
        self.store.save_project(d)
        return d

    def duplicate_scene(self, sid: str, index: int) -> dict[str, Any]:
        d = self.project(sid)
        scenes = list((d.get("script") or {}).get("scenes") or [])
        if not (0 <= index < len(scenes)):
            raise ValueError("Scene not found")
        copy = json.loads(json.dumps(scenes[index], ensure_ascii=False))
        copy["id"] = content.nid("sc")
        scenes.insert(index + 1, copy)
        for i, s in enumerate(scenes):
            s["num"] = i + 1
        d["script"]["scenes"] = scenes
        self.store.save_project(d)
        return d

    # ------------------------------------------------------------- website -> video
    def _website_project(self, sid: str) -> dict[str, Any]:
        d = self.project(sid)
        if d.get("type") != "website":
            raise ValueError("This is not a Website → Video project")
        if any(j.get("project") == sid and j.get("status") == "running" for j in list(self.jobs.values())):
            raise RuntimeError("គម្រោងនេះកំពុងមានការងារដំណើរការ សូមរង់ចាំ ឬបោះបង់សិន (a job is already running)")
        return d

    def _login_file(self, url: str) -> Path:
        """One saved session per site, shared by all projects and outside them: it never enters an exported project."""
        from urllib.parse import urlsplit
        from . import website as WEB
        u = urlsplit(WEB.normalize_url(url))
        key = hashlib.sha1(f"{u.scheme}://{u.netloc}".lower().encode()).hexdigest()[:20]
        return self.store.dir / "website_logins" / f"{key}.json"

    def website_login_state(self, sid: str, url: str) -> dict[str, Any]:
        self.project(sid)
        try:
            return {"saved": self._login_file(url).exists()}
        except ValueError:  # asked while the user is still typing the address
            return {"saved": False}

    def website_forget_login(self, sid: str, url: str) -> dict[str, Any]:
        self.project(sid)
        self._login_file(url).unlink(missing_ok=True)
        return {"saved": False}

    def _website_job(self, kind: str, sid: str, work: Callable[[dict[str, Any], Callable[[], bool]], None]) -> str:
        """A helper job (login, menu scan): it must leave the project's status and steps as they were."""
        before = self.project(sid).get("status") or "draft"

        def target(jid: str) -> None:
            job = self.jobs[jid]

            def cancelled() -> bool:
                return bool(job.get("cancel"))
            try:
                work(job, cancelled)
                if cancelled():
                    job["status"] = "cancelled"
            except Exception as exc:
                if not cancelled():
                    traceback.print_exc()
                job.update(status="cancelled" if cancelled() else "error", error="" if cancelled() else str(exc))
            finally:
                job["waiting_login"] = False

        return self._spawn(kind, sid, target, after=lambda jid, job: self.set_status(sid, before))

    def website_login(self, sid: str, body: dict[str, Any]) -> dict[str, Any]:
        from . import website as WEB
        self._website_project(sid)
        url = WEB.normalize_url(str(body.get("url") or ""))

        user, password = str(body.get("user") or "").strip(), str(body.get("password") or "")
        if user and not password:
            raise ValueError("សូមបំពេញពាក្យសម្ងាត់ (password is required)")
        if max(len(user), len(password)) > 500:
            raise ValueError("User or password is too long")

        def work(job: dict[str, Any], cancelled: Callable[[], bool]) -> None:
            if password:  # used once, kept only in this call: never in the job, the project or a file
                WEB.sign_in(url, self._login_file(url), user=user, password=password, cancelled=cancelled,
                            progress=lambda f, msg: job.update(stage=msg, progress=round(f, 3)))
                return
            job.update(waiting_login=True, stage="🔐 សូម Login ក្នុងផ្ទាំង Browser ដែលបានបើក")
            WEB.login(url, self._login_file(url), confirmed=lambda: bool(job.get("login_confirmed")), cancelled=cancelled,
                      progress=lambda f, msg: job.update(stage=msg))

        return {"job": self._website_job("website-login", sid, work)}

    def website_login_confirm(self, sid: str, jid: str) -> dict[str, Any]:
        job = self.jobs.get(jid)
        if not job or job.get("project") != sid or not job.get("waiting_login"):
            raise ValueError("មិនមានផ្ទាំង Login កំពុងបើកទេ (no login window is open)")
        job["login_confirmed"] = True
        return {"ok": True}

    def discover_website(self, sid: str, body: dict[str, Any]) -> dict[str, Any]:
        from . import website as WEB
        self._website_project(sid)
        url = WEB.normalize_url(str(body.get("url") or ""))

        def work(job: dict[str, Any], cancelled: Callable[[], bool]) -> None:
            found = WEB.discover(url, state_path=self._login_file(url), deep=bool(body.get("deep")), cancelled=cancelled,
                                 progress=lambda f, msg: job.update(stage=msg, progress=round(max(0.0, min(1.0, f)), 3)))
            if cancelled():
                return
            p = self.project(sid)
            p.setdefault("source", {})["system"] = found
            self.store.save_project(p)
            self.store.log_activity("website.discovered", f"ស្កេនឃើញ {len(found['pages'])} Page", sid)

        return {"job": self._website_job("website-scan", sid, work)}

    def _chosen_pages(self, url: str, raw: Any) -> list[dict[str, str]]:
        """Pages ticked by the user. Only the system's own address: the saved login must not travel elsewhere."""
        from urllib.parse import urlsplit
        from . import website as WEB
        if not isinstance(raw, list) or not raw:
            return []
        if len(raw) > 30:
            raise ValueError("ជ្រើសបានច្រើនបំផុត 30 Page (30 pages at most)")
        home, out = urlsplit(url), []
        for x in raw:
            x = x if isinstance(x, dict) else {}
            page = WEB.normalize_url(str(x.get("url") or ""))
            u = urlsplit(page)
            if (u.scheme, u.netloc.lower()) != (home.scheme, home.netloc.lower()):
                raise ValueError(f"Page នេះមិនមែនរបស់ System នេះទេ (other site): {page[:200]}")
            out.append({"url": page, "title": str(x.get("title") or "").strip()[:120], "group": str(x.get("group") or "").strip()[:120]})
        return out

    def analyze_website(self, sid: str, body: dict[str, Any]) -> dict[str, Any]:
        """Read a web page, write one narrated scene per section and use the page's screenshots as storyboard."""
        from . import website as WEB
        d = self._website_project(sid)
        url = WEB.normalize_url(str(body.get("url") or ""))
        system = (d.get("source") or {}).get("system") or {}
        base = url
        if system.get("url") == url and system.get("final_url"):  # e.g. http -> https, www
            base = str(system["final_url"])
        chosen = self._chosen_pages(base, body.get("pages"))
        try:
            pages = max(1, min(8, int(body.get("max_pages") or 1)))
            seconds = max(15.0, min(600.0, float(body.get("seconds") or 60)))
        except (TypeError, ValueError, OverflowError):
            raise ValueError("Bad max_pages or seconds") from None
        lang = "en" if body.get("lang") == "en" else "km"
        tone = str(body.get("tone") or "educational")[:30]
        aspect = str(body.get("aspect") or d["settings"].get("aspect") or "16:9")
        aspect = aspect if aspect in ASPECTS else "16:9"
        w, h = ASPECTS[aspect]
        self.checkpoint(sid, "before-website")

        def target(jid: str) -> None:
            from . import webscript as WS
            job = self.jobs[jid]
            shots = self.store.project_dir(sid) / "storyboard" / f"web_{_safe(jid)}"

            def step(a: float, b: float) -> Callable[[float, str], None]:
                return lambda f, msg: job.update(stage=msg, progress=round(a + (b - a) * max(0.0, min(1.0, f)), 3))

            def cancelled() -> bool:
                return bool(job.get("cancel"))

            try:
                if chosen:
                    site = WEB.capture_pages(chosen, shots, width=w, height=h, state_path=self._login_file(url),
                                             hide=body.get("hide") is not False, progress=step(0.02, 0.4), cancelled=cancelled)
                else:
                    site = WEB.capture(url, shots, width=w, height=h, max_pages=pages,
                                       max_sections=max(4, min(20, round(seconds / 10) + 2)),
                                       progress=step(0.02, 0.4), cancelled=cancelled)
                import dubfit as DF
                import translate as TR
                try:
                    script = WS.write(site, lang=lang, seconds=seconds, tone=tone, chat=DF.chat, tr=TR,
                                      progress=step(0.42, 0.98), cancelled=cancelled, job=job)
                finally:
                    if self.ctx.get("unload"):  # the voice model needs this GPU memory next
                        self.ctx["unload"]("llm", "mt")
                if cancelled():
                    raise WEB.Cancelled()
            except Exception:
                shutil.rmtree(shots, ignore_errors=True)
                if cancelled():
                    job.update(status="cancelled", error="")
                    return
                raise
            job["result"] = {"site": site, "script": script}

        def after(jid: str, job: dict[str, Any]) -> None:
            res = job.pop("result", None)  # page texts are saved in the project, not repeated in every job poll
            if job.get("status") != "done" or not res:
                for row in self.project(sid)["stages"]:
                    if row.get("status") == "running":
                        self.set_stage(sid, row["id"], "pending", "cancelled")
                self.set_status(sid, "cancelled")
                return
            site, script = res["site"], res["script"]
            p = self.project(sid)
            raw = script["scenes"]
            # new ids on every analysis: a frame can never be matched to a scene of an older script
            scenes = content.normalize_scenes([{**s, "id": content.nid("sc")} for s in raw], lang)
            frames = []
            for sc, src in zip(scenes, raw):
                sec = site["sections"][int(src["section"])]
                frames.append({"scene_id": sc["id"], "num": sc["num"], "title": sc["title"], "prompt": sc["visual"],
                               "file": sec.get("image") or "", "source": "website", "license": "website screenshot",
                               "credit": sec.get("url") or site.get("final_url") or url, "approved": bool(sec.get("image")),
                               "motion": "ken-burns", "transition": "dissolve"})
            title = str(script.get("title") or site.get("title") or p["title"])[:120]
            p["title"] = title
            p["script"] = {"title": title, "scenes": scenes, "moods": [], "words": script.get("words") or 0,
                           "topic": title, "source_lang": lang}
            p["storyboard"] = {"frames": frames, "approved": all(f["approved"] for f in frames)}
            p.setdefault("source", {})["website"] = {
                **{k: site.get(k) for k in ("url", "final_url", "title", "site", "description", "lang", "pages")},
                **({"url": url, "selected": [x["url"] for x in chosen]} if chosen else {}),
                "max_pages": pages, "sections": len(site["sections"]), "method": script.get("method"),
                "warnings": [str(x) for x in (site.get("warnings") or []) + (script.get("warnings") or [])][:20]}
            p["settings"].update({"aspect": aspect, "width": w, "height": h, "duration": seconds, "tone": tone,
                                  "target_lang": lang})
            p["target_lang"] = lang
            p["status"] = "draft"
            self.store.save_project(p)
            for stage in ("capture", "script", "scenes", "storyboard"):
                self.set_stage(sid, stage, "done")
            for stage in ("build", "render"):  # what was built before shows the old script
                self.set_stage(sid, stage, "pending")
            self.store.log_activity("website.analyzed", f"អាន Website និងសរសេរ {len(scenes)} Scene", sid)

        return {"job": self._spawn("website", sid, target, after=after, stage="capture")}

    # ------------------------------------------------------------- website: record real steps
    def _recording(self, sid: str) -> tuple[dict[str, Any], dict[str, Any]]:
        d = self.project(sid)
        rec = (d.get("source") or {}).get("recording")
        if not rec or not rec.get("steps"):
            raise ValueError("មិនទាន់មានជំហានថតទេ (no recorded steps yet)")
        return d, rec

    def start_recording(self, sid: str, body: dict[str, Any]) -> dict[str, Any]:
        """The user works in a visible browser; every click and field becomes a step with a picture."""
        from . import website as WEB
        self._website_project(sid)
        url = WEB.normalize_url(str(body.get("url") or ""))
        aspect = str(body.get("aspect") or "16:9")
        aspect = aspect if aspect in ASPECTS else "16:9"
        w, h = ASPECTS[aspect]

        def work(job: dict[str, Any], cancelled: Callable[[], bool]) -> None:
            from . import recorder as REC
            # unblurred pictures live in cache/: never exported or copied with the project
            cache = self.store.project_dir(sid) / "cache"
            out = cache / f"rec_{_safe(str(job['id']))}"
            job.update(recording=True, steps=0, stage="⏺ សូមធ្វើការងារក្នុងផ្ទាំង Browser")
            try:
                found = REC.record(url, out, width=w, height=h, state_path=self._login_file(url),
                                   stopped=lambda: bool(job.get("stop")), cancelled=cancelled,
                                   progress=lambda f, msg: job.update(stage=msg),
                                   on_step=lambda n: job.update(steps=n))
                if cancelled():
                    raise WEB.Cancelled()
                if not found["steps"]:
                    raise WEB.WebsiteError("មិនមានជំហានណាត្រូវបានថតទេ (nothing was recorded)")
            except BaseException:
                shutil.rmtree(out, ignore_errors=True)
                raise
            finally:
                job["recording"] = False
            p = self.project(sid)
            p.setdefault("source", {})["recording"] = {
                **{k: found.get(k) for k in ("title", "site", "steps")}, "url": url, "aspect": aspect, "dir": out.name,
                "warnings": [str(x) for x in found.get("warnings") or []][:20]}
            self.store.save_project(p)
            for old in cache.glob("rec_*"):  # pictures of the recording this one replaces
                if old != out:
                    shutil.rmtree(old, ignore_errors=True)
            self.store.log_activity("website.recorded", f"ថតបាន {len(found['steps'])} ជំហាន", sid)

        return {"job": self._website_job("website-record", sid, work)}

    def stop_recording(self, sid: str, jid: str) -> dict[str, Any]:
        job = self.jobs.get(jid)
        if not job or job.get("project") != sid or not job.get("recording"):
            raise ValueError("មិនមានការថតកំពុងដំណើរការទេ (nothing is being recorded)")
        job["stop"] = True
        return {"ok": True}

    def save_recording(self, sid: str, raw: Any) -> dict[str, Any]:
        """New order, labels and blur boxes. Password boxes cannot be taken away."""
        d, rec = self._recording(sid)
        if not isinstance(raw, list):
            raise ValueError("Bad steps")
        have = {s["id"]: s for s in rec["steps"]}
        out, changed = [], []
        for x in raw:
            old = have.pop(str((x or {}).get("id") or ""), None) if isinstance(x, dict) else None
            if not old:
                continue
            before, masks = old.get("masks") or [], [m for m in old.get("masks") or [] if m.get("why") == "password"]
            for m in (x.get("masks") or [])[:400]:
                rect = _rect(m.get("rect")) if isinstance(m, dict) else None
                if rect and m.get("why") != "password":
                    masks.append({"rect": rect, "why": str(m.get("why") or "manual")[:20], "on": bool(m.get("on", True))})
            out.append({**old, "label": content.clean_text(x.get("label") or "").replace("\n", " ")[:120], "masks": masks})
            if masks != before:
                changed.append(out[-1])
        rec["steps"] = out
        for step in changed:  # a script made earlier must not keep the less blurred picture
            for f in (d.get("storyboard") or {}).get("frames") or []:
                if f.get("step") == step["id"] and Path(str(f.get("file") or "x")).is_file():
                    shutil.copyfile(self._step_picture(sid, rec, step, True), f["file"])
        self.store.save_project(d)
        return d

    def recording_image(self, sid: str, step_id: str, hidden: bool) -> Path:
        _, rec = self._recording(sid)
        step = next((s for s in rec["steps"] if s["id"] == step_id), None)
        if not step:
            raise KeyError("Step not found")
        return self._step_picture(sid, rec, step, hidden)

    def _step_picture(self, sid: str, rec: dict[str, Any], step: dict[str, Any], hidden: bool) -> Path:
        folder = self.store.project_dir(sid) / "cache" / _safe(str(rec.get("dir") or ""))
        raw = folder / Path(str(step.get("raw") or "x")).name
        if not raw.is_file():
            raise FileNotFoundError("រូបភាពនៃជំហាននេះបាត់ សូមថតម្តងទៀត (picture missing, record again)")
        # a password box is always drawn, also on the "original" in the editor
        masks = [{**m, "on": True} for m in step.get("masks") or [] if m.get("why") == "password" or (hidden and m.get("on"))]
        if not masks:
            return raw
        from . import privacy
        key = hashlib.sha1(json.dumps([masks, step.get("rect")]).encode()).hexdigest()[:12]
        done = folder / f"{raw.stem}_hidden_{key}.png"
        if not done.is_file():
            part = folder / f"{uuid.uuid4().hex}.png"
            try:
                privacy.apply(raw, part, masks, keep=step.get("rect"))
                part.replace(done)
            finally:
                part.unlink(missing_ok=True)
        return done

    def script_from_recording(self, sid: str, body: dict[str, Any]) -> dict[str, Any]:
        """One narrated scene per step, with the blurred pictures as storyboard."""
        from . import steps as ST
        self._website_project(sid)
        d, rec = self._recording(sid)
        lang = "en" if body.get("lang") == "en" else "km"
        try:
            per_step = max(2.0, min(15.0, float(body.get("seconds_per_step") or 5)))
        except (TypeError, ValueError, OverflowError):
            raise ValueError("Bad seconds_per_step") from None
        aspect = rec.get("aspect") if rec.get("aspect") in ASPECTS else "16:9"
        w, h = ASPECTS[aspect]
        self.checkpoint(sid, "before-recording-script")
        by_id = {s["id"]: s for s in rec["steps"]}
        name = rec["name"] = content.clean_text(body.get("title") or "").replace("\n", " ")[:100]
        raw = ST.to_scenes(rec["steps"], lang=lang, title=name or str(rec.get("title") or ""))
        scenes = content.normalize_scenes([{**s, "id": content.nid("sc")} for s in raw], lang)
        shots = self.store.project_dir(sid) / "storyboard" / f"rec_{uuid.uuid4().hex[:8]}"
        shots.mkdir(parents=True, exist_ok=True)
        frames = []
        for sc, src in zip(scenes, raw):
            step = by_id[src["step"]]
            file = shots / f"{sc['num']:03d}.png"
            if step.get("raw"):  # without a picture the video keeps showing the one before it
                shutil.copyfile(self._step_picture(sid, rec, step, True), file)
            sc["duration"] = max(per_step, float(sc["duration"]))
            frames.append({"scene_id": sc["id"], "num": sc["num"], "title": sc["title"], "prompt": sc["visual"],
                           "file": str(file) if step.get("raw") else "", "step": step["id"], "source": "recording", "license": "website screenshot",
                           "credit": str(step.get("url") or rec.get("url") or ""), "approved": True,
                           "motion": "ken-burns", "transition": "dissolve",
                           "rect": None if step["kind"] == "page" or not step.get("raw") else _rect(step.get("rect")),
                           "click": step["kind"] in ("click", "check", "select")})
        title = name or str(rec.get("title") or d["title"])[:120]
        d["title"] = title
        d["script"] = {"title": title, "scenes": scenes, "moods": [], "words": sum(len(s["text"].split()) for s in scenes),
                       "topic": title, "source_lang": lang}
        d["storyboard"] = {"frames": frames, "approved": True}
        d["settings"].update({"aspect": aspect, "width": w, "height": h, "target_lang": lang, "seconds_per_step": per_step})
        d["target_lang"] = lang
        self.store.save_project(d)
        for old in shots.parent.glob("rec_*"):
            if old != shots:
                shutil.rmtree(old, ignore_errors=True)
        for stage in ("capture", "script", "scenes", "storyboard"):
            self.set_stage(sid, stage, "done")
        for stage in ("build", "render"):
            self.set_stage(sid, stage, "pending")
        self.store.log_activity("website.recording_script", f"សរសេរ {len(scenes)} Scene ពីជំហានដែលបានថត", sid)
        return self.project(sid)

    # ------------------------------------------------------------- characters
    def detect_characters(self, sid: str) -> dict[str, Any]:
        d = self.project(sid)
        scenes = (d.get("script") or {}).get("scenes") or []
        chars = content.detect_characters(scenes, d.get("characters") or [])
        d["characters"] = chars
        self.store.save_project(d)
        self.set_stage(sid, "characters", "done" if chars else "pending")
        return d

    def save_characters(self, sid: str, chars: list[dict[str, Any]]) -> dict[str, Any]:
        d = self.project(sid)
        self.checkpoint(sid, "before-characters")
        clean = []
        for c in chars or []:
            name = str(c.get("name") or "").strip()[:60]
            if not name:
                continue
            clean.append({
                "id": c.get("id") or content.nid("ch"),
                "name": name,
                "role": c.get("role") or "supporting",
                "gender": c.get("gender") or "unspecified",
                "age": c.get("age") or "adult",
                "personality": str(c.get("personality") or "")[:300],
                "appearance": str(c.get("appearance") or "")[:500],
                "clothing": str(c.get("clothing") or "")[:300],
                "voice": str(c.get("voice") or ""),
                "lines": int(c.get("lines") or 0),
                "scenes": c.get("scenes") or [],
                "reference_image": c.get("reference_image") or "",
            })
        d["characters"] = clean
        self.store.save_project(d)
        self.set_stage(sid, "characters", "done" if clean else "pending")
        return d

    # ------------------------------------------------------------- storyboard
    def plan_storyboard(self, sid: str) -> dict[str, Any]:
        d = self.project(sid)
        self.checkpoint(sid, "before-storyboard")
        scenes = (d.get("script") or {}).get("scenes") or []
        if not scenes:
            raise ValueError("Generate a script first")
        style = str(d["settings"].get("style") or "cinematic")
        chars = d.get("characters") or []
        frames = []
        for sc in scenes:
            prompt = content.scene_prompt(sc, style, chars)
            frames.append({"scene_id": sc.get("id"), "num": sc.get("num"), "title": sc.get("title"),
                           "prompt": prompt, "file": "", "source": "", "license": "", "credit": "",
                           "approved": bool(sc.get("approved")), "motion": "ken-burns",
                           "transition": sc.get("transition") or "dissolve"})
        d["storyboard"] = {"frames": frames, "approved": False}
        for sc in scenes:
            sc["image_prompt"] = next((f["prompt"] for f in frames if f["scene_id"] == sc.get("id")), "")
        self.store.save_project(d)
        self.set_stage(sid, "storyboard", "running")
        return d

    def storyboard_stock_search(self, q: str) -> dict[str, Any]:
        import stock as ST
        results = ST.search(q, limit=18)
        return {"results": results}

    def storyboard_from_stock(self, sid: str, index: int, item: dict[str, Any]) -> dict[str, Any]:
        import stock as ST
        d = self.project(sid)
        frames = (d.get("storyboard") or {}).get("frames") or []
        if not (0 <= index < len(frames)):
            raise ValueError("Frame not found")
        src = ST.download(item)
        dst = self.store.project_dir(sid) / "storyboard" / f"{index + 1:03d}_{src.name}"
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        info = ST.info(src)
        frames[index].update({"file": str(dst), "source": "wikimedia", "license": info.get("license", ""),
                              "credit": info.get("credit", ""), "approved": False})
        d["storyboard"]["frames"] = frames
        self.store.save_project(d)
        self.store.add_usage(stock_images=1)
        return d

    def storyboard_upload(self, sid: str, index: int, filename: str, stream: Any) -> dict[str, Any]:
        d = self.project(sid)
        frames = (d.get("storyboard") or {}).get("frames") or []
        if not (0 <= index < len(frames)):
            raise ValueError("Frame not found")
        ext = Path(filename or "").suffix.lower()
        if ext not in (".png", ".jpg", ".jpeg", ".webp"):
            raise ValueError("Image must be PNG, JPG or WEBP")
        dst = self.store.project_dir(sid) / "storyboard" / f"{index + 1:03d}_upload{ext}"
        dst.parent.mkdir(parents=True, exist_ok=True)
        with dst.open("wb") as fh:
            shutil.copyfileobj(stream, fh, 1024 * 1024)
        frames[index].update({"file": str(dst), "source": "upload", "license": "user-provided",
                              "credit": "", "approved": False})
        d["storyboard"]["frames"] = frames
        self.store.save_project(d)
        return d

    def storyboard_generate_one(self, sid: str, index: int) -> dict[str, Any]:
        d = self.project(sid)
        frames = (d.get("storyboard") or {}).get("frames") or []
        if not (0 <= index < len(frames)):
            raise ValueError("Frame not found")
        pid = self.providers.default_for("image")
        if not pid:
            raise RuntimeError("No image generation provider is available. Configure one in AI Provider Settings, "
                               "or use a free Wikimedia photo / upload your own image.")
        out = self.store.project_dir(sid) / "storyboard" / f"{index + 1:03d}_ai.png"
        meta = self.providers.generate_image(pid, frames[index]["prompt"], out)
        frames[index].update({"file": str(out), "source": f"ai:{pid}", "license": "generated",
                              "credit": "", "approved": False})
        d["storyboard"]["frames"] = frames
        self.store.save_project(d)
        self.store.add_usage(images_generated=1)
        return {**d, "_image": meta}

    def storyboard_generate_all(self, sid: str, confirm: bool) -> dict[str, Any]:
        d = self.project(sid)
        if not confirm:
            raise ValueError("Batch image generation needs explicit confirmation (confirm=true)")
        frames = (d.get("storyboard") or {}).get("frames") or []
        pid = self.providers.default_for("image")
        if not pid:
            raise RuntimeError("No image generation provider is configured. Use stock photos or upload images.")
        if not frames:
            raise ValueError("Plan the storyboard first")

        def target(jid: str) -> None:
            for i, frame in enumerate(frames):
                if self.jobs[jid].get("cancel"):
                    break
                if frame.get("approved") and frame.get("file"):
                    continue
                self.jobs[jid].update(stage=f"image {i + 1}/{len(frames)}", progress=i / len(frames))
                out = self.store.project_dir(sid) / "storyboard" / f"{i + 1:03d}_ai.png"
                self.providers.generate_image(pid, frame["prompt"], out)
                frame.update({"file": str(out), "source": f"ai:{pid}", "license": "generated",
                              "credit": "", "approved": False})
                data = self.store.get_project(sid)
                data["storyboard"]["frames"] = frames
                self.store.save_project(data)
                self.store.add_usage(images_generated=1)
            self.jobs[jid].update(status="done", progress=1.0)

        def after(jid: str, job: dict[str, Any]) -> None:
            self._finish_stage("image-batch", sid, job, "storyboard")

        return {"job": self._spawn("image-batch", sid, target, after=after, stage="storyboard")}

    def approve_storyboard(self, sid: str, index: int | None, approved: bool) -> dict[str, Any]:
        d = self.project(sid)
        self.checkpoint(sid, "before-approve")
        frames = (d.get("storyboard") or {}).get("frames") or []
        if index is None:
            d["storyboard"]["approved"] = approved
            for f in frames:
                f["approved"] = approved
        elif 0 <= index < len(frames):
            frames[index]["approved"] = approved
            d["storyboard"]["approved"] = all(f.get("approved") for f in frames) and bool(frames)
        else:
            raise ValueError("Frame not found")
        self.store.save_project(d)
        return d

    # ------------------------------------------------------------- build story video
    def build_story(self, sid: str, body: dict[str, Any]) -> dict[str, Any]:
        d = self.project(sid)
        self.checkpoint(sid, "before-build")
        scenes = (d.get("script") or {}).get("scenes") or []
        if not scenes:
            raise ValueError("No scenes to build")
        settings = {**d["settings"], **{k: v for k, v in (body.get("settings") or {}).items() if v is not None}}
        aspect = str(settings.get("aspect") or "16:9")
        w, h = ASPECTS.get(aspect, ASPECTS["16:9"])
        if body.get("width") and body.get("height"):
            w, h = int(body["width"]), int(body["height"])
        name = str(body.get("name") or d.get("title") or "AI Story")[:60]
        pid, pdir, _ = self.ctx["new_project"](name, w, h, int(settings.get("fps") or 30))
        # the document pipeline's plain-text format: blank line = scene, short first line = title
        doc = pdir / "cache" / "script.txt"
        # One AI Studio scene must become exactly one document scene: every per-scene list below (caption
        # styles, pictures, visuals, focus) is matched by position. So blank lines inside a scene are
        # collapsed (a blank line would start a new scene) and empty scenes are left out of all of them.
        blocks, kept = [], []
        for i, sc in enumerate(scenes):
            title = str(sc.get("title") or "").strip()
            text = str(sc.get("text") or "").strip()
            block = f"{title}\n{text}" if title else text
            block = re.sub(r"\n\s*\n+", "\n", block.replace("\r\n", "\n").replace("\r", "\n")).strip()
            if block:
                blocks.append(block)
                kept.append(i)
        if not blocks:
            raise ValueError("All scenes are empty")
        doc.write_text("\n\n".join(blocks), encoding="utf-8")
        frames = (d.get("storyboard") or {}).get("frames") or []
        usable = [(i, f) for i, f in enumerate(frames) if f.get("file") and (f.get("approved") or body.get("use_unapproved"))]
        ids = {sc.get("id") for sc in scenes}
        if any(f.get("scene_id") in ids for f in frames):  # scenes may have been moved, split or removed since
            by_id = {f.get("scene_id"): str(f["file"]) for _, f in usable}
            images = {i: by_id[sc["id"]] for i, sc in enumerate(scenes) if sc.get("id") in by_id}
        else:
            images = {int(f.get("num") or i + 1) - 1: str(f["file"]) for i, f in usable}
        new_index = {old: new for new, old in enumerate(kept)}
        images = {new_index[i]: f for i, f in images.items() if i in new_index}
        scenes = [scenes[i] for i in kept]
        scene_styles = [content.clean_caption_style(sc.get("style") or {}) for sc in scenes]
        has_scene_styles = any(scene_styles)
        website = d.get("type") == "website"
        if website and images:  # a scene split in two has no own screenshot: keep showing the one before it
            last = images[min(images)]
            for i in range(len(scenes)):
                last = images.setdefault(i, last)
        opts = {
            "width": w, "height": h, "fps": int(settings.get("fps") or 30),
            "voice": settings.get("voice") or "m_vichet",
            "preset": settings.get("preset") or "reading",
            "cap_style": settings.get("cap_style") or ("box" if d.get("type") == "website" else "outline"),
            "cap_anim": settings.get("cap_anim") or "karaoke",
            "cap_color": settings.get("cap_color") or "#ffffff",
            "transition": settings.get("transition") or "dissolve",
            "ken_burns": settings.get("ken_burns", True),
            "gap": settings.get("gap", 0.6),
            "stock": bool(body.get("stock", False)) and not images,
            "visuals": [sc.get("visual") or sc.get("title") for sc in scenes],
            "stock_topic": d.get("title"),
            "speak_numbers": str(d.get("target_lang") or "km") != "en",
            "title_secs": 3 if website else 0,  # the box would cover the page's own heading
            "read_titles": not website,  # on a website the heading is shown, the narration already says it
            "name": name,
        }
        if "caption" in settings:
            opts["caption"] = content.clean_caption_style(settings.get("caption") or {})
        if has_scene_styles:
            opts["scene_styles"] = scene_styles
        if any(f.get("source") == "recording" for _, f in usable):
            places = {f.get("scene_id"): f for _, f in usable if f.get("rect")}
            opts["min_scene"] = float(settings.get("seconds_per_step") or 0)
            opts["focus"] = {str(i): {"rect": places[sc["id"]]["rect"], "click": bool(places[sc["id"]].get("click"))}
                             for i, sc in enumerate(scenes) if sc.get("id") in places}
        if images:
            opts["storyboard_images"] = {str(i): p for i, p in images.items()}
        d = self.project(sid)
        d["editor_pid"] = pid
        d["status"] = "processing"
        self.store.save_project(d)
        self.set_stage(sid, "build", "running")

        def target(jid: str) -> None:
            self.ctx["run_docvideo"](jid, pid, doc, opts, None, None)

        def after(jid: str, job: dict[str, Any]) -> None:
            dd = self.project(sid)
            ok = job.get("status") == "done"
            if ok:
                dd["editor_pid"] = pid
            dd["status"] = "draft" if ok else "failed"
            self.store.save_project(dd)
            self.set_stage(sid, "build", "done" if ok else "error", str(job.get("error") or "")[:300])
            if ok:
                self.set_stage(sid, "voices", "done")
                self._capture_editor_subtitles(sid, pid, str(dd.get("target_lang") or "km"))
                self.store.log_activity("story.built", "បង្កើត Timeline + សំឡេង AI រួចរាល់", sid)

        return {"job": self._spawn("docvideo", sid, target, after=after, stage="build"), "editor_pid": pid}

    # ------------------------------------------------------------- uploads (auto editor / dubbing)
    def upload_video(self, sid: str, filename: str, stream: Any, size_hint: int | None = None) -> dict[str, Any]:
        d = self.project(sid)
        settings = self.store.settings()
        max_bytes = int(settings.get("max_upload_mb") or 2048) * 1024 * 1024
        if size_hint and size_hint > max_bytes:
            raise ValueError(f"File is larger than the configured limit ({settings['max_upload_mb']} MB)")
        ext = Path(filename or "").suffix.lower()
        allowed = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".wmv", ".flv", ".mts", ".ts"}
        if ext not in allowed:
            raise ValueError("Unsupported video format")
        w, h = int(d["settings"].get("width") or 1920), int(d["settings"].get("height") or 1080)
        pid, pdir, _ = self.ctx["new_project"](d.get("title") or "Uploaded video", w, h, 30)
        src = pdir / "cache" / f"upload{ext}"
        with src.open("wb") as fh:
            shutil.copyfileobj(stream, fh, 1024 * 1024)
        if src.stat().st_size > max_bytes:
            shutil.rmtree(pdir, ignore_errors=True)
            raise ValueError(f"File is larger than the configured limit ({settings['max_upload_mb']} MB)")
        meta = self.ctx["ffprobe"](src)
        streams = meta.get("streams") or []
        if not any(s.get("codec_type") == "video" for s in streams):
            shutil.rmtree(pdir, ignore_errors=True)
            raise ValueError("Uploaded file has no video stream")
        duration = float((meta.get("format") or {}).get("duration") or 0)
        if duration and duration > float(settings.get("max_duration_s") or 7200):
            shutil.rmtree(pdir, ignore_errors=True)
            raise ValueError("Video is longer than the configured maximum duration")
        # move into the project's media folder and let the existing analyzer build the entry
        dst = pdir / "media" / f"{uuid.uuid4().hex[:6]}_{_safe(filename)}"
        shutil.move(str(src), str(dst))
        m = self.ctx["analyze_media"](pdir, dst, _safe(filename))
        d = self.project(sid)
        d["editor_pid"] = pid
        d["media_id"] = m["id"]
        d["media"] = {k: m.get(k) for k in ("id", "name", "kind", "duration", "width", "height", "hasAudio", "file")}
        d["status"] = "uploaded"
        self.store.save_project(d)
        self.set_stage(sid, "upload", "done")
        self.store.add_usage(uploads=1)
        self.store.log_activity("video.uploaded", f"Upload “{_safe(filename)}” ({duration:.1f}s)", sid)
        return {"project": d, "media": m, "editor_pid": pid, "duration": duration}

    def _media(self, d: dict[str, Any]) -> tuple[dict[str, Any], Path]:
        mid = d.get("media_id")
        if not mid:
            raise ValueError("Upload a video first")
        pid = d.get("editor_pid")
        project = self.ctx["read_project"](str(pid))
        m = (project.get("media") or {}).get(str(mid))
        if not m:
            raise ValueError("Uploaded media is missing from the editor project")
        return m, self.ctx["project_dir"](str(pid)) / m["file"]

    # ------------------------------------------------------------- auto editor
    def transcribe(self, sid: str, body: dict[str, Any]) -> dict[str, Any]:
        d = self.project(sid)
        m, src = self._media(d)
        if not m.get("hasAudio"):
            raise ValueError("This video has no audio stream")
        lang = str(body.get("language") or d.get("source_lang") or "km")
        self.set_status(sid, "analyzing")

        def target(jid: str) -> None:
            self.ctx["run_transcribe"](jid, src, 0.0, float(m.get("duration") or 0), {
                "language": lang, "max_chars": int(body.get("max_chars") or 45),
                "model": body.get("model") or self.ctx["asr_default"](lang),
            })

        def after(jid: str, job: dict[str, Any]) -> None:
            dd = self.project(sid)
            if job.get("status") == "done":
                dd["transcript"] = {"language": lang, "segments": job.get("segments") or [],
                                    "speakers": []}
                self.store.save_project(dd)
                self.set_stage(sid, "transcribe", "done")
                self.set_status(sid, "draft")
                self.store.add_usage(asr_seconds=float(m.get("duration") or 0))
                self.store.log_activity("autoedit.transcribed", f"រកឃើញអក្សរ {len(job.get('segments') or [])} ប្រយោគ", sid)
            else:
                self._finish_stage("transcribe", sid, job, "transcribe")

        return {"job": self._spawn("transcribe", sid, target, after=after, stage="transcribe")}

    def save_captions(self, sid: str, segments: list[dict[str, Any]]) -> dict[str, Any]:
        d = self.project(sid)
        self.checkpoint(sid, "before-captions")
        clean = []
        for s in segments or []:
            text = str(s.get("text") or "").strip()
            if not text:
                continue
            a = max(0.0, float(s.get("start") or 0))
            b = max(a + 0.1, float(s.get("end") or a + 1))
            clean.append({"start": round(a, 3), "end": round(b, 3), "text": text,
                          "speaker": s.get("speaker")})
        d["transcript"]["segments"] = clean
        self.store.save_project(d)
        return d

    def assemble_autoedit(self, sid: str, body: dict[str, Any]) -> dict[str, Any]:
        d = self.project(sid)
        pid = d.get("editor_pid")
        if not pid:
            raise ValueError("Upload a video first")
        pdir = self.ctx["project_dir"](str(pid))
        project = self.ctx["read_project"](str(pid))
        self.snapshot(d, "before-autoedit")
        import docvideo as DV
        W, H, fps = int(project["width"]), int(project["height"]), float(project.get("fps", 30))
        m = project["media"].get(str(d.get("media_id")))
        if not m:
            raise ValueError("Uploaded media missing")
        dur = float(m.get("duration") or 0)
        clip = next((c for c in project["clips"] if c.get("media") == m["id"] and c.get("type") in ("video", "audio")), None)
        if clip is None:
            clip = DV.visual_clip(m, "V1", 0, dur, W, H, "fit" if m.get("kind") == "image" else "fill")
            project["clips"].append(clip)
        clip.update({"mute": False, "enabled": True})
        if body.get("ken_burns"):
            clip["kf"] = {**(clip.get("kf") or {}), "scale": [[0, 1.05], [dur, 1.0]]}
        # subtitles replace only our previous caption track within the source range
        segs = list((d.get("transcript") or {}).get("segments") or [])
        if body.get("segments") is not None:
            segs = list(body["segments"])
        if segs:
            track = next((t for t in project["tracks"] if t.get("kind") == "text" and t.get("subtitle")), None)
            if not track:
                track = {"id": "T1", "kind": "text", "name": "Subtitles", "subtitle": True}
                project["tracks"].append(track)
            project["clips"] = [c for c in project["clips"] if not (c.get("track") == track["id"] and c.get("type") == "text")]
            lay = DV.layout(W, H)
            fonts = self.ctx["font_info"]()
            font = "Kantumruy Pro" if "Kantumruy Pro" in fonts else "Khmer OS Battambang"
            settings = d.get("settings") or {}
            cap_opts = {"cap_style": body.get("caption_style") or "outline",
                        "cap_anim": body.get("cap_anim") or "karaoke", "cap_entrance": "none"}
            if "caption" in settings:
                cap_opts["caption"] = settings["caption"]
            props = DV.caption_props(cap_opts, lay, font, fonts=fonts)
            props.setdefault("shadow", True)
            cap_y = props.pop("y", lay["cap_y"])
            max_chars = int(body.get("max_chars") or lay["cap_chars"])
            for row in segs:
                for piece in DV.split_caption_units(str(row.get("text") or ""), float(row["start"]),
                                                    float(row["end"]), max_chars):
                    project["clips"].append(DV.text_clip(track["id"], piece["start"], max(0.2, piece["end"] - piece["start"]),
                                                         piece["text"], W / 2, cap_y, **props))
        self.ctx["write_project"](str(pid), project)
        d = self.project(sid)
        d["editor_pid"] = pid
        d["status"] = "draft"
        if segs:
            d.setdefault("translation", {})["subtitle_segments"] = [
                {"start": round(float(r.get("start") or 0), 3),
                 "end": round(max(float(r.get("start") or 0) + 0.1, float(r.get("end") or 0)), 3),
                 "text": str(r.get("text") or "").strip()}
                for r in segs if str(r.get("text") or "").strip()
            ]
            d["translation"]["subtitle_lang"] = str((d.get("transcript") or {}).get("language") or "km")
        self.store.save_project(d)
        self.set_stage(sid, "captions", "done")
        self.set_stage(sid, "assemble", "done")
        self.store.log_activity("autoedit.assembled", "បង្កើត Timeline + Caption រួចរាល់", sid)
        return {"editor_pid": pid, "clips": len(project["clips"]), "segments": len(segs)}

    # ------------------------------------------------------------- dubbing
    def translate_video(self, sid: str, body: dict[str, Any]) -> dict[str, Any]:
        d = self.project(sid)
        self.checkpoint(sid, "before-translate")
        m, src = self._media(d)
        source = str(body.get("source") or d.get("source_lang") or "auto")
        target = str(body.get("target") or d.get("target_lang") or "km")
        self.set_status(sid, "analyzing")

        def target_job(jid: str) -> None:
            self.ctx["run_translate_video"](jid, src, {
                "source": source, "targets": [target], "mt_model": body.get("mt_model") or "1.3B",
                "asr_model": body.get("asr_model") or None, "speakers": body.get("speakers") or "auto",
                "emotion": body.get("emotion", True), "media": str(d.get("media_id")),
            })

        def after(jid: str, job: dict[str, Any]) -> None:
            dd = self.project(sid)
            if job.get("status") == "done":
                rows = job.get("rows") or []
                dd["transcript"] = {"language": job.get("source") or source, "segments": [],
                                    "speakers": job.get("speakers") or []}
                dd["translation"] = {"source": job.get("source") or source, "target": target,
                                     "rows": rows, "asr_model": job.get("asr_model")}
                dd["source_lang"] = job.get("source") or source
                dd["target_lang"] = target
                self.store.save_project(dd)
                self.set_stage(sid, "translate", "done")
                self.set_stage(sid, "review", "running")
                self.set_status(sid, "draft")
                self.store.add_usage(asr_seconds=float(m.get("duration") or 0),
                                     translated_chars=sum(len(str(r.get("text") or "")) for r in rows))
                self.store.log_activity("dubbing.translated", f"បកប្រែ {len(rows)} ប្រយោគ → ខ្មែរ", sid)
            else:
                self._finish_stage("translate", sid, job, "translate")

        return {"job": self._spawn("translate", sid, target_job, after=after, stage="translate")}

    def save_translation(self, sid: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
        d = self.project(sid)
        self.checkpoint(sid, "before-translation-save")
        target = str(d.get("translation", {}).get("target") or d.get("target_lang") or "km")
        clean = []
        for i, r in enumerate(rows or []):
            tr = r.get("tr") or {}
            text = str(tr.get(target) or r.get("text") or "").strip()
            clean.append({"id": i, "start": round(float(r.get("start") or 0), 3),
                          "end": round(float(r.get("end") or 0), 3),
                          "text": str(r.get("text") or ""), "tr": {target: text},
                          "speaker": r.get("speaker"), "emotion": r.get("emotion"),
                          "edited": bool(r.get("edited")), "voice": r.get("voice")})
        d["translation"]["rows"] = clean
        self.store.save_project(d)
        if clean:
            self.set_stage(sid, "review", "done")
            self.set_stage(sid, "voices", "running")
        return d

    def separate(self, sid: str) -> dict[str, Any]:
        d = self.project(sid)
        self.checkpoint(sid, "before-separate")
        m, _ = self._media(d)
        self.set_status(sid, "processing")

        def target(jid: str) -> None:
            self.ctx["run_separate"](jid, self.ctx["project_dir"](str(d.get("editor_pid"))), m)

        def after(jid: str, job: dict[str, Any]) -> None:
            dd = self.project(sid)
            if job.get("status") == "done":
                project = self.ctx["read_project"](str(dd.get("editor_pid")))
                for key in ("vocals", "background"):
                    mm = job.get(key)
                    if mm:
                        project["media"][mm["id"]] = mm
                self.ctx["write_project"](str(dd.get("editor_pid")), project)
                dd["audio"]["stems"] = {k: job.get(k) for k in ("vocals", "background") if job.get(k)}
                dd["audio"]["separation"] = "done"
                self.store.save_project(dd)
                self.set_stage(sid, "separate", "done")
                self.set_status(sid, "draft")
                self.store.add_usage(separation_seconds=float(m.get("duration") or 0))
                self.store.log_activity("dubbing.separated", "បំបែកសំឡេងនិយាយ / ផ្ទៃក្រោយ រួចរាល់", sid)
            else:
                self._finish_stage("separate", sid, job, "separate")

        return {"job": self._spawn("separate", sid, target, after=after, stage="separate")}

    def dub(self, sid: str, body: dict[str, Any]) -> dict[str, Any]:
        d = self.project(sid)
        self.checkpoint(sid, "before-dub")
        pid = str(d.get("editor_pid"))
        pdir = self.ctx["project_dir"](pid)
        rows = list(body.get("rows") or (d.get("translation") or {}).get("rows") or [])
        target = str(d.get("translation", {}).get("target") or d.get("target_lang") or "km")
        if not rows:
            raise ValueError("Translate the video first")
        params = {k: v for k, v in (body.get("params") or {}).items() if k != "text"}
        for r in rows:
            v = str(r.get("voice") or params.get("voice") or "")
            if v and not v.startswith("spk:"):
                self.ctx["get_voice"](v)
        self.set_status(sid, "generating")

        def target_job(jid: str) -> None:
            payload = []
            starts = [float(r.get("start") or 0) for r in rows]
            for i, r in enumerate(rows):
                text = str((r.get("tr") or {}).get(target) or r.get("text") or "").strip()
                if not text:
                    continue
                end = float(r.get("end") or 0)
                room = max(end - float(r.get("start") or 0),
                           min((starts[i + 1] if i + 1 < len(starts) else end + 1) - float(r.get("start") or 0),
                               end - float(r.get("start") or 0) + 1.2))
                payload.append({"id": i, "start": float(r.get("start") or 0), "end": end, "text": text,
                                "emotion": r.get("emotion"), "room": room,
                                "src": str(r.get("text") or "") if not r.get("edited") else "",
                                "voice": r.get("voice") or params.get("voice") or ""})
            p = {**params, "source": d.get("source_lang"), "target": target}
            self.ctx["run_dub"](jid, pdir, payload, p, None)

        def after(jid: str, job: dict[str, Any]) -> None:
            dd = self.project(sid)
            if job.get("status") == "done":
                dd["audio"]["dubs"] = job.get("results") or []
                dd["audio"]["dub_params"] = params
                dd["status"] = "draft"
                self.store.save_project(dd)
                self.set_stage(sid, "voices", "done")
                self.set_stage(sid, "dub", "done")
                self.store.add_usage(tts_chars=sum(len(str(r.get("text") or "")) for r in rows))
                self.store.log_activity("dubbing.tts", f"បង្កើតសំឡេងខ្មែរ {len(job.get('results') or [])} ប្រយោគ", sid)
            else:
                self._finish_stage("dub", sid, job, "dub")

        return {"job": self._spawn("tts", sid, target_job, after=after, stage="dub")}

    def assemble_dubbing(self, sid: str, body: dict[str, Any]) -> dict[str, Any]:
        d = self.project(sid)
        pid = str(d.get("editor_pid"))
        pdir = self.ctx["project_dir"](pid)
        project = self.ctx["read_project"](pid)
        self.snapshot(d, "before-dubbing")
        import docvideo as DV
        W, H, fps = int(project["width"]), int(project["height"]), float(project.get("fps", 30))
        m = project["media"].get(str(d.get("media_id")))
        if not m:
            raise ValueError("Uploaded media missing")
        stems = (d.get("audio") or {}).get("stems") or {}
        bg = stems.get("background")
        if not bg and str(body.get("keep_original") or "muted") == "muted":
            raise ValueError("Run stem separation first: the original dialogue cannot be muted safely without it")
        dubs = (d.get("audio") or {}).get("dubs") or []
        if not dubs:
            raise ValueError("Generate the Khmer voice-over first")
        dur = float(m.get("duration") or 0)
        clip = next((c for c in project["clips"] if c.get("media") == m["id"]), None)
        if clip is None:
            clip = DV.visual_clip(m, "V1", 0, dur, W, H, "fill")
            project["clips"].append(clip)
        clip["enabled"] = True
        orig = str(body.get("keep_original") or "muted")
        clip["mute"] = orig == "muted"
        clip["volume"] = 0.15 if orig == "low" else 1
        # remove previous generated audio inside the source range (keeps user edits elsewhere)
        project["clips"] = [c for c in project["clips"]
                            if not (c.get("gen") in ("dub", "stem") and c.get("start", 0) < dur)]
        if bg:
            project["media"][bg["id"]] = bg
            mt = next((t for t in project["tracks"] if t.get("kind") == "audio" and t.get("role") == "music"), None) \
                or next((t for t in project["tracks"] if t.get("kind") == "audio"), None)
            if mt:
                bc = DV.audio_clip(bg, mt["id"], 0, min(dur, float(bg.get("duration") or dur)), volume=1.0)
                bc["gen"] = "stem"
                project["clips"].append(bc)
        vt = next((t for t in project["tracks"] if t.get("kind") == "audio" and t.get("role") == "voice"), None) \
            or next((t for t in project["tracks"] if t.get("kind") == "audio"), None)
        for item in dubs:
            media = item.get("media")
            if not media or not vt:
                continue
            project["media"][media["id"]] = media
            at = max(0.0, float(item.get("start") or 0))
            c = DV.audio_clip(media, vt["id"], at, float(media.get("duration") or 0.5), volume=1.0)
            c["gen"] = "dub"
            nxt = next((float(x.get("start")) for x in dubs if float(x.get("start") or 0) > at + 0.01), dur)
            room = max(0.3, nxt - at)
            if c["dur"] > room and body.get("fit", True):
                c["speed"] = min(1.5, c["dur"] / room)
                c["dur"] = round(c["dur"] / c["speed"], 4)
            project["clips"].append(c)
        # Khmer subtitles
        rows = (d.get("translation") or {}).get("rows") or []
        target = str((d.get("translation") or {}).get("target") or "km")
        segs = self.subtitle_segments(d, target)
        segs = segs or [{"start": r["start"], "end": r["end"],
                         "text": str((r.get("tr") or {}).get(target) or r.get("text") or "")} for r in rows]
        if segs and body.get("subtitles", True):
            track = next((t for t in project["tracks"] if t.get("kind") == "text" and t.get("subtitle")), None)
            if not track:
                track = {"id": "T1", "kind": "text", "name": "Subtitles", "subtitle": True}
                project["tracks"].append(track)
            project["clips"] = [c for c in project["clips"] if c.get("track") != track["id"] or c.get("type") != "text"]
            lay = DV.layout(W, H)
            fonts = self.ctx["font_info"]()
            font = "Kantumruy Pro" if "Kantumruy Pro" in fonts else "Khmer OS Battambang"
            settings = d.get("settings") or {}
            cap_opts = {"cap_anim": body.get("cap_anim") or "karaoke", "cap_entrance": "none"}
            if "caption" in settings:
                cap_opts["caption"] = settings["caption"]
            props = DV.caption_props(cap_opts, lay, font, fonts=fonts)
            cap_y = props.pop("y", lay["cap_y"])
            for row in segs:
                for piece in DV.split_caption_units(str(row.get("text") or ""), float(row["start"]),
                                                    float(row["end"]), int(body.get("max_chars") or lay["cap_chars"])):
                    project["clips"].append(DV.text_clip(
                        track["id"], piece["start"], max(0.2, piece["end"] - piece["start"]), piece["text"],
                        W / 2, cap_y, **props))
        self.ctx["write_project"](pid, project)
        d = self.project(sid)
        d["status"] = "draft"
        d["audio"]["mix"] = {"original": orig, "background": bool(bg), "khmer_dialogue": True,
                             "subtitles": bool(body.get("subtitles", True))}
        if segs:
            d.setdefault("translation", {})["subtitle_segments"] = [
                {"start": round(float(x.get("start") or 0), 3),
                 "end": round(max(float(x.get("start") or 0) + 0.1, float(x.get("end") or 0)), 3),
                 "text": str(x.get("text") or "").strip()}
                for x in segs if str(x.get("text") or "").strip()
            ]
            d["translation"]["subtitle_lang"] = target
        self.store.save_project(d)
        self.set_stage(sid, "assemble", "done")
        self.store.log_activity("dubbing.assembled", "លាយសំឡេង + Subtitle ខ្មែរ រួចរាល់", sid)
        return {"editor_pid": pid, "clips": len(project["clips"]), "dubs": len(dubs), "background": bool(bg)}

    def subtitle_segments(self, d: dict[str, Any], lang: str | None = None) -> list[dict[str, Any]]:
        rows = (d.get("translation") or {}).get("rows") or []
        target = lang or str((d.get("translation") or {}).get("target") or "km")
        manual = (d.get("translation") or {}).get("subtitle_segments")
        if manual:
            return list(manual)
        out = []
        for r in rows:
            text = str((r.get("tr") or {}).get(target) or (r.get("text") if target == d.get("source_lang") else "") or "")
            if not text.strip():
                continue
            try:
                from docvideo import split_caption_units
                out.extend(split_caption_units(text, float(r.get("start") or 0), float(r.get("end") or 0), 42))
            except Exception:
                out.append({"start": float(r.get("start") or 0), "end": float(r.get("end") or 0), "text": text})
        if not out:
            # Auto editor: show/export the captions that came from ASR or were edited
            # manually even before the timeline is assembled.
            for s in (d.get("transcript") or {}).get("segments") or []:
                text = str(s.get("text") or "").strip()
                if not text:
                    continue
                a = max(0.0, float(s.get("start") or 0))
                b = max(a + 0.1, float(s.get("end") or a + 1))
                out.append({"start": round(a, 3), "end": round(b, 3), "text": text,
                            "speaker": s.get("speaker")})
        return out

    def _capture_editor_subtitles(self, sid: str, pid: str, lang: str = "km") -> None:
        """Keep the concrete subtitle clips produced in the editor so they can be edited/exported."""
        try:
            project = self.ctx["read_project"](str(pid))
            tracks = {t.get("id"): t for t in project.get("tracks") or []}
            segs = []
            for c in project.get("clips") or []:
                if c.get("type") != "text" or not str(c.get("text") or "").strip():
                    continue
                if not (tracks.get(c.get("track")) or {}).get("subtitle"):
                    continue
                a = max(0.0, float(c.get("start") or 0))
                b = a + float(c.get("dur") or 0)
                if b <= a:
                    continue
                segs.append({"start": round(a, 3), "end": round(b, 3), "text": str(c["text"]).strip()})
            if not segs:
                return
            d = self.project(sid)
            d.setdefault("translation", {})["subtitle_segments"] = segs
            d["translation"]["subtitle_lang"] = lang
            self.store.save_project(d)
        except Exception:
            traceback.print_exc()

    def save_subtitles(self, sid: str, segments: list[dict[str, Any]], lang: str = "km") -> dict[str, Any]:
        d = self.project(sid)
        self.checkpoint(sid, "before-subtitles")
        clean = []
        for s in segments or []:
            text = str(s.get("text") or "").strip()
            if not text:
                continue
            a = max(0.0, float(s.get("start") or 0))
            b = max(a + 0.1, float(s.get("end") or a + 1))
            clean.append({"start": round(a, 3), "end": round(b, 3), "text": text})
        d.setdefault("translation", {})["subtitle_segments"] = clean
        d["translation"]["subtitle_lang"] = lang
        self.store.save_project(d)
        return d

    def export_subtitles(self, sid: str, fmt: str, lang: str = "km") -> dict[str, Any]:
        d = self.project(sid)
        segs = self.subtitle_segments(d, lang)
        if not segs:
            raise ValueError("No subtitle segments yet")
        fmt = fmt.lower()
        if fmt == "srt":
            text = content.to_srt(segs)
        elif fmt == "vtt":
            text = content.to_vtt(segs)
        elif fmt == "ass":
            text = content.to_ass(segs)
        else:
            raise ValueError("Format must be srt, vtt or ass")
        out = self.store.project_dir(sid) / "subtitles" / f"subtitles_{lang}.{fmt}"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        return {"file": str(out), "name": out.name, "url": f"/api/video-studio/projects/{sid}/subtitles/file/{out.name}"}

    # ------------------------------------------------------------- render
    def render(self, sid: str, body: dict[str, Any]) -> dict[str, Any]:
        d = self.project(sid)
        self.checkpoint(sid, "before-render")
        pid = d.get("editor_pid")
        if not pid:
            raise ValueError("Build a timeline first")
        project = self.ctx["read_project"](str(pid))
        if not any(c.get("enabled", True) for c in project.get("clips") or []):
            raise ValueError("The editor timeline is empty")
        opts = {
            "format": body.get("format") or "mp4",
            "quality": body.get("quality") or self.store.settings().get("render_quality") or "high",
            "encoder": body.get("encoder") or "auto",
            "filename": body.get("filename") or d.get("title") or "ai-video",
        }
        if body.get("range"):
            opts["range"] = body["range"]
        self.set_status(sid, "rendering")
        self.ctx["write_project"](str(pid), project)

        def target(jid: str) -> None:
            self.ctx["run_export"](jid, str(pid), project, opts)

        def after(jid: str, job: dict[str, Any]) -> None:
            dd = self.project(sid)
            ok = job.get("status") == "done"
            if ok:
                out = {"url": job.get("url"), "file": job.get("output"), "size": job.get("size"),
                       "elapsed": round(float(job.get("elapsed") or 0), 1), "at": now(), "format": opts["format"]}
                dd["render"]["outputs"] = ((dd.get("render") or {}).get("outputs") or [])[-9:] + [out]
                dd["status"] = "completed"
                self.set_stage(sid, "render", "done")
                self.store.add_usage(render_seconds=float(job.get("elapsed") or 0),
                                     renders=1, output_bytes=float(job.get("size") or 0))
                self.store.log_activity("render.done", "Render វីដេអូរួចរាល់", sid)
            else:
                dd["status"] = "failed"
                self.set_stage(sid, "render", "error", str(job.get("error") or "")[:300])
            self.store.save_project(dd)

        return {"job": self._spawn("render", sid, target, after=after, stage="render")}

    # ------------------------------------------------------------- version history
    def versions(self, sid: str) -> dict[str, Any]:
        self.project(sid)  # 404 when unknown
        return {"versions": self.store.list_versions(sid), "current": self.store.get_project(sid).get("updated")}

    def create_version(self, sid: str, label: str = "manual") -> dict[str, Any]:
        self.project(sid)
        name = self.store.snapshot_project(sid, label or "manual", force=True)
        return {"ok": bool(name), "name": name, "versions": self.store.list_versions(sid)}

    def restore_version(self, sid: str, name: str) -> dict[str, Any]:
        data = self.store.restore_version(sid, name)
        return {"ok": True, "project": data, "versions": self.store.list_versions(sid)}

    def delete_version(self, sid: str, name: str) -> dict[str, Any]:
        ok = self.store.delete_version(sid, name)
        if not ok:
            raise KeyError(name)
        return {"ok": True, "versions": self.store.list_versions(sid)}

    # ------------------------------------------------------------- export / import
    def export_bundle(self, sid: str) -> tuple[Path, str]:
        self.project(sid)
        return self.store.export_bundle(sid)

    def import_bundle(self, stream: Any) -> dict[str, Any]:
        return self.store.import_bundle(stream)

    # ------------------------------------------------------------- render queue
    def _queue_file(self) -> Path:
        return self.store.dir / "queue.json"

    def _get_queue(self) -> list[dict[str, Any]]:
        with self._queue_lock:
            if self._queue is None:
                items = _json_load(self._queue_file(), [])
                if not isinstance(items, list):
                    items = []
                # Jobs live in memory only; after a restart, in-flight items are retried.
                for it in items:
                    if it.get("status") in ("running", "cancelling"):
                        it["status"] = "queued"
                        it["job"] = None
                        it["error"] = "requeued after restart"
                self._queue = items
            return self._queue

    def _save_queue(self) -> None:
        with self._queue_lock:
            _atomic_json(self._queue_file(), self._queue or [])

    def enqueue_render(self, sid: str, body: dict[str, Any]) -> dict[str, Any]:
        d = self.project(sid)
        if not d.get("editor_pid"):
            raise ValueError("Build a timeline first")
        opts = {
            "format": body.get("format") or "mp4",
            "quality": body.get("quality") or self.store.settings().get("render_quality") or "high",
            "encoder": body.get("encoder") or "auto",
            "filename": body.get("filename") or d.get("title") or "ai-video",
        }
        item = {"id": f"q_{uuid.uuid4().hex[:8]}", "sid": sid, "title": d.get("title") or sid,
                "opts": opts, "status": "queued", "created": now(), "started": None,
                "finished": None, "job": None, "error": "", "progress": 0.0, "stage": ""}
        q = self._get_queue()
        with self._queue_lock:
            q.append(item)
        self._save_queue()
        self.store.log_activity("render.queued", f"ដាក់ជួរបង្កើតវីដេអូ “{item['title']}”", sid)
        self._queue_pump()
        return item

    def queue_view(self) -> dict[str, Any]:
        items = [dict(it) for it in self._get_queue()]
        for it in items:
            jid = it.get("job")
            j = self.jobs.get(jid or "") if jid else None
            if j:
                it["progress"] = j.get("progress", it.get("progress", 0.0))
                it["stage"] = j.get("stage", it.get("stage", ""))
                if j.get("status") in STATUS_TERMINAL and it.get("status") not in STATUS_TERMINAL:
                    it["status"] = "done" if j.get("status") == "done" else (
                        "cancelled" if j.get("status") == "cancelled" else "error")
                    it["error"] = str(j.get("error") or "")
        running = [it for it in items if it.get("status") in ("running", "cancelling")]
        queued = [it for it in items if it.get("status") == "queued"]
        history = [it for it in items if it.get("status") in STATUS_TERMINAL]
        return {"running": running, "queued": queued,
                "history": list(reversed(history))[:30], "count": len(items)}

    def cancel_queue_item(self, qid: str) -> dict[str, Any]:
        items = self._get_queue()
        item = next((it for it in items if it.get("id") == qid), None)
        if not item:
            raise KeyError(qid)
        if item.get("status") == "queued":
            item["status"] = "cancelled"
            item["finished"] = now()
        elif item.get("status") == "running":
            jid = item.get("job")
            if jid:
                self.cancel_job(jid)
            item["status"] = "cancelling"
        self._save_queue()
        return item

    def remove_queue_item(self, qid: str) -> dict[str, Any]:
        with self._queue_lock:
            items = self._get_queue()
            item = next((it for it in items if it.get("id") == qid), None)
            if not item:
                raise KeyError(qid)
            if item.get("status") in ("running", "cancelling"):
                raise ValueError("Cancel the running item before removing it")
            self._queue = [it for it in items if it.get("id") != qid]
        self._save_queue()
        return {"ok": True}

    def _queue_pump(self) -> None:
        with self._queue_lock:
            if self._queue_worker and self._queue_worker.is_alive():
                return
            self._queue_worker = threading.Thread(target=self._queue_loop, daemon=True,
                                                  name="aistudio-render-queue")
            self._queue_worker.start()

    def _queue_loop(self) -> None:
        while True:
            with self._queue_lock:
                item = next((it for it in (self._queue or []) if it.get("status") == "queued"), None)
                if not item:
                    self._queue_worker = None
                    return
                item["status"] = "running"
                item["started"] = now()
            self._save_queue()
            jid: str | None = None
            job: dict[str, Any] = {}
            try:
                res = self.render(item["sid"], dict(item.get("opts") or {}))
                jid = res.get("job")
                with self._queue_lock:
                    item["job"] = jid
                self._save_queue()
                while True:
                    job = self.jobs.get(jid or "") or {}
                    if job.get("status") in STATUS_TERMINAL:
                        break
                    time.sleep(1.0)
                final = job.get("status")
                with self._queue_lock:
                    if item.get("status") == "cancelling" or final == "cancelled":
                        item["status"] = "cancelled"
                    else:
                        item["status"] = "done" if final == "done" else "error"
                    item["error"] = str(job.get("error") or "")
                    item["progress"] = job.get("progress", item.get("progress", 1.0))
            except Exception as exc:
                traceback.print_exc()
                with self._queue_lock:
                    item["status"] = "error"
                    item["error"] = str(exc)
            finally:
                with self._queue_lock:
                    item["finished"] = now()
                self._save_queue()

    # ------------------------------------------------------------- media library
    def media_library(self, q: str = "", kind: str = "") -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        for m in self.store.media_index():
            items.append({**m, "scope": "studio"})
        for p in self.store.list_projects():
            pid = p.get("editor_pid")
            if not pid:
                continue
            try:
                project = self.ctx["read_project"](str(pid))
            except Exception:
                continue
            for m in (project.get("media") or {}).values():
                if m.get("file"):
                    items.append({"id": f"{pid}:{m.get('id')}", "name": m.get("name"), "kind": m.get("kind"),
                                  "duration": m.get("duration"), "url": f"/files/{pid}/{m.get('file')}",
                                  "scope": "project", "project": p.get("title"), "sid": p.get("id")})
        try:
            import stock as ST
            for m in ST.downloaded()[-120:]:
                items.append({"id": f"stock:{Path(m.get('file', '')).name}", "name": m.get("title"),
                              "kind": "image", "url": f"/api/stock/file/{Path(m.get('file', '')).name}",
                              "scope": "stock", "credit": m.get("credit")})
        except Exception:
            pass
        if kind:
            items = [x for x in items if x.get("kind") == kind]
        if q:
            ql = q.lower()
            items = [x for x in items if ql in str(x.get("name") or "").lower()]
        return {"items": items[:1000], "count": len(items)}

    def upload_media(self, filename: str, stream: Any, size_hint: int | None = None) -> dict[str, Any]:
        settings = self.store.settings()
        max_bytes = int(settings.get("max_upload_mb") or 2048) * 1024 * 1024
        if size_hint and size_hint > max_bytes:
            raise ValueError(f"File is larger than {settings['max_upload_mb']} MB")
        ext = Path(filename or "").suffix.lower()
        allowed = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".mov", ".mkv", ".webm",
                   ".wav", ".mp3", ".m4a", ".aac", ".ogg", ".flac"}
        if ext not in allowed:
            raise ValueError("Unsupported media type")
        mid = uuid.uuid4().hex[:10]
        dst = self.store.media_dir / f"{mid}{ext}"
        with dst.open("wb") as fh:
            shutil.copyfileobj(stream, fh, 1024 * 1024)
        if dst.stat().st_size > max_bytes:
            dst.unlink(missing_ok=True)
            raise ValueError("File too large")
        kind = "image" if ext in {".png", ".jpg", ".jpeg", ".webp", ".gif"} else \
            "video" if ext in {".mp4", ".mov", ".mkv", ".webm"} else "audio"
        item = {"id": mid, "name": _safe(filename), "kind": kind, "file": dst.name,
                "size": dst.stat().st_size, "created": now()}
        if kind != "image":
            try:
                meta = self.ctx["ffprobe"](dst)
                item["duration"] = round(float((meta.get("format") or {}).get("duration") or 0), 2)
            except Exception:
                pass
        self.store.add_media(item)
        self.store.add_usage(uploads=1)
        return {**item, "url": f"/api/video-studio/media/file/{dst.name}", "scope": "studio"}

    def delete_media(self, mid: str) -> None:
        for item in self.store.media_index():
            if item.get("id") == mid:
                (self.store.media_dir / str(item.get("file"))).unlink(missing_ok=True)
                self.store.remove_media(mid)
                return
        raise ValueError("Media not found")

    # ------------------------------------------------------------- voices / presets
    def voices(self) -> dict[str, Any]:
        st = self.providers.status("local-voxcpm")
        return {"voices": self.ctx["list_voices"]()[:500],
                "presets": self.ctx["load_presets"](),
                "provider": st,
                "khmer_supported": st["status"] == "available"}

    # ------------------------------------------------------------- jobs / providers
    def jobs_view(self) -> list[dict[str, Any]]:
        live = {j["id"]: j for j in self.jobs.values()}
        rows = []
        for rec in self.store.jobs(200):
            j = live.get(rec["id"]) or {}
            rows.append({**rec, "status": j.get("status", rec.get("status")),
                         "progress": j.get("progress", rec.get("progress", 0)),
                         "stage": j.get("stage", rec.get("kind")),
                         "error": j.get("error", rec.get("error", ""))})
        for j in self.jobs.values():
            if not any(r["id"] == j["id"] for r in rows):
                rows.append(self._job_state(j["id"]))
        rows.sort(key=lambda x: -float(x.get("created") or 0))
        return rows

    def job(self, jid: str) -> dict[str, Any]:
        j = self.jobs.get(jid)
        if j:
            return self._job_state(jid)
        for rec in self.store.jobs(1000):
            if rec["id"] == jid:
                return rec
        raise KeyError(jid)

    def cancel_job(self, jid: str) -> None:
        j = self.jobs.get(jid)
        if not j:
            raise ValueError("Job is not running")
        j["cancel"] = True
        if j.get("proc"):
            try:
                j["proc"].kill()
            except Exception:
                pass
        self.store.update_job(jid, status="cancelled")

    # ------------------------------------------------------------- admin / system
    def system(self) -> dict[str, Any]:
        return {
            "settings": self.store.settings(),
            "storage": self.store.storage_bytes(),
            "usage": self.store.usage(),
            "providers": self.providers.view(),
            "jobs_live": len([j for j in self.jobs.values() if j.get("status") == "running"]),
            "python": f"{os.sys.version_info.major}.{os.sys.version_info.minor}.{os.sys.version_info.micro}",
            "ffmpeg": shutil.which("ffmpeg") or "",
            "root": str(self.store.root),
            "counts": {
                "projects": len(self.store.list_projects()),
                "editor_projects": len(self._editor_projects()),
            },
        }
