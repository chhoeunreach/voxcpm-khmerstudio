"""HTTP routes for the AI Video Studio.

The router is mounted by ``scripts/studio/server.py`` under
``/api/video-studio`` and shares the existing ``JOBS`` registry, project
folders, voices and render/analysis functions through ``init_context``.
Every expensive action returns a job id; nothing heavy runs inside a request.
"""

from __future__ import annotations

import mimetypes
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from .providers import ProviderRegistry
from .services import StudioService
from .store import StudioStore

router = APIRouter(prefix="/api/video-studio", tags=["ai-video-studio"])

_CTX: dict[str, Any] | None = None
_STORE: StudioStore | None = None
_REGISTRY: ProviderRegistry | None = None
_SERVICE: StudioService | None = None


def init_context(ctx: dict[str, Any]) -> None:
    """Called once by server.py with the existing app's helpers."""
    global _CTX, _STORE, _REGISTRY, _SERVICE
    _CTX = ctx
    root = Path(ctx.get("root") or Path(ctx["projects_dir"]).parent)
    _STORE = StudioStore(root)
    _REGISTRY = ProviderRegistry(_STORE.dir)
    _SERVICE = StudioService(ctx, _STORE, _REGISTRY)


def service() -> StudioService:
    if _SERVICE is None:
        raise HTTPException(503, "AI Studio backend is not initialised")
    return _SERVICE


def _call(fn, *args, **kwargs):
    """Map service exceptions to proper HTTP responses."""
    try:
        return fn(*args, **kwargs)
    except HTTPException:
        raise
    except KeyError as exc:
        raise HTTPException(404, "Not found") from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc


# ---------------------------------------------------------------- dashboard / system
@router.get("/dashboard")
def dashboard():
    return _call(service().dashboard)


@router.get("/system")
def system():
    return _call(service().system)


@router.patch("/system/settings")
def save_settings(body: dict[str, Any] = Body(default_factory=dict)):
    svc = service()
    data = _call(svc.store.save_settings, body or {})
    if set(body or {}) - {"appearance"}:  # the look of the app is not worth an Activity entry
        svc.store.log_activity("settings.updated", "កែប្រែការកំណត់ AI Studio")
    return {"ok": True, "settings": data}


# ---------------------------------------------------------------- projects
@router.get("/projects")
def list_projects(kind: str = "", status: str = "", q: str = "", archived: bool = False,
                  deleted: bool = False, tag: str = "", sort: str = "updated", order: str = "desc"):
    svc = service()
    return {"projects": _call(svc.list, kind, status, q, archived, deleted, tag, sort, order),
            "tags": svc.tags()}


@router.post("/projects")
def create_project(body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().create, body or {})


@router.get("/projects/{sid}")
def get_project(sid: str):
    return _call(service().get, sid)


@router.patch("/projects/{sid}")
def patch_project(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    svc = service()
    allowed = ("title", "description", "status", "settings", "source_lang", "target_lang",
               "script", "characters", "transcript", "translation", "audio", "storyboard")
    patch = {k: v for k, v in (body or {}).items() if k in allowed}
    return _call(svc.store.update_project, sid, patch)


@router.delete("/projects/{sid}")
def delete_project(sid: str, hard: bool = False):
    svc = service()
    _call(svc.store.delete_project, sid, hard)
    return {"ok": True}


@router.post("/projects/{sid}/duplicate")
def duplicate_project(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().store.duplicate_project, sid, (body or {}).get("title"))


@router.post("/projects/{sid}/archive")
def archive_project(sid: str):
    return _call(service().store.archive_project, sid)


@router.post("/projects/{sid}/restore")
def restore_project(sid: str):
    return _call(service().store.restore_project, sid)


@router.put("/projects/{sid}/tags")
def save_tags(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().save_tags, sid, (body or {}).get("tags") or [])


# ---------------------------------------------------------------- version history
@router.get("/projects/{sid}/versions")
def list_versions(sid: str):
    return _call(service().versions, sid)


@router.post("/projects/{sid}/versions")
def create_version(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().create_version, sid, str((body or {}).get("label") or "manual"))


@router.post("/projects/{sid}/versions/{name}/restore")
def restore_version(sid: str, name: str):
    return _call(service().restore_version, sid, name)


@router.delete("/projects/{sid}/versions/{name}")
def delete_version(sid: str, name: str):
    return _call(service().delete_version, sid, name)


# ---------------------------------------------------------------- export / import
@router.get("/projects/{sid}/export")
def export_project(sid: str):
    path, fname = _call(service().export_bundle, sid)
    return FileResponse(path, media_type="application/zip",
                        filename=fname, headers={"Cache-Control": "no-store"})


@router.post("/import")
def import_project(file: UploadFile = File(...)):
    return _call(service().import_bundle, file.file)


# ---------------------------------------------------------------- document / script
@router.post("/projects/{sid}/document")
def upload_document(sid: str, file: UploadFile = File(...)):
    return _call(service().extract_document, sid, file.filename or "document.txt", file.file)


@router.post("/projects/{sid}/script/generate")
def generate_script(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().generate_script, sid, body or {})


@router.put("/projects/{sid}/script")
def save_script(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().save_script, sid, body or {})


@router.post("/projects/{sid}/scenes/{index}/split")
def split_scene(sid: str, index: int, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().split_scene, sid, index, (body or {}).get("at"))


@router.post("/projects/{sid}/scenes/{index}/merge")
def merge_scene(sid: str, index: int):
    return _call(service().merge_scenes, sid, index)


@router.delete("/projects/{sid}/scenes/{index}")
def delete_scene(sid: str, index: int):
    return _call(service().delete_scene, sid, index)


@router.post("/projects/{sid}/scenes/{index}/duplicate")
def duplicate_scene(sid: str, index: int):
    return _call(service().duplicate_scene, sid, index)


# ---------------------------------------------------------------- website -> video
@router.get("/projects/{sid}/website/login")
def website_login_state(sid: str, url: str = ""):
    return _call(service().website_login_state, sid, url)


@router.delete("/projects/{sid}/website/login")
def website_forget_login(sid: str, url: str = ""):
    return _call(service().website_forget_login, sid, url)


@router.post("/projects/{sid}/website/login")
def website_login(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().website_login, sid, body or {})


@router.post("/projects/{sid}/website/login/confirm")
def website_login_confirm(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().website_login_confirm, sid, str((body or {}).get("job") or ""))


@router.post("/projects/{sid}/website/discover")
def website_discover(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().discover_website, sid, body or {})


@router.post("/projects/{sid}/website/analyze")
def analyze_website(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().analyze_website, sid, body or {})


@router.post("/projects/{sid}/recording/start")
def start_recording(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().start_recording, sid, body or {})


@router.post("/projects/{sid}/recording/stop")
def stop_recording(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().stop_recording, sid, str((body or {}).get("job") or ""))


@router.put("/projects/{sid}/recording")
def save_recording(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().save_recording, sid, (body or {}).get("steps"))


@router.get("/projects/{sid}/recording/{step_id}/image")
def recording_image(sid: str, step_id: str, hidden: int = 1):
    return FileResponse(_call(service().recording_image, sid, step_id, bool(hidden)), media_type="image/png",
                        headers={"Cache-Control": "no-store"})


@router.post("/projects/{sid}/recording/script")
def script_from_recording(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().script_from_recording, sid, body or {})


# ---------------------------------------------------------------- characters
@router.post("/projects/{sid}/characters/detect")
def detect_characters(sid: str):
    return _call(service().detect_characters, sid)


@router.put("/projects/{sid}/characters")
def save_characters(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().save_characters, sid, (body or {}).get("characters") or [])


# ---------------------------------------------------------------- storyboard
@router.post("/projects/{sid}/storyboard/plan")
def plan_storyboard(sid: str):
    return _call(service().plan_storyboard, sid)


@router.get("/storyboard/search")
def storyboard_search(q: str):
    return _call(service().storyboard_stock_search, q)


@router.post("/projects/{sid}/storyboard/{index}/stock")
def storyboard_stock(sid: str, index: int, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().storyboard_from_stock, sid, index, body or {})


@router.post("/projects/{sid}/storyboard/{index}/upload")
def storyboard_upload(sid: str, index: int, file: UploadFile = File(...)):
    return _call(service().storyboard_upload, sid, index, file.filename or "image.png", file.file)


@router.post("/projects/{sid}/storyboard/{index}/generate")
def storyboard_generate_one(sid: str, index: int):
    return _call(service().storyboard_generate_one, sid, index)


@router.post("/projects/{sid}/storyboard/generate-all")
def storyboard_generate_all(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().storyboard_generate_all, sid, bool((body or {}).get("confirm")))


@router.post("/projects/{sid}/storyboard/approve")
def storyboard_approve(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    body = body or {}
    index = body.get("index")
    return _call(service().approve_storyboard, sid, None if index is None else int(index),
                 bool(body.get("approved", True)))


@router.get("/projects/{sid}/storyboard/{index}/image")
def storyboard_image(sid: str, index: int):
    svc = service()
    data = _call(svc.project, sid)
    frames = (data.get("storyboard") or {}).get("frames") or []
    if not (0 <= index < len(frames)):
        raise HTTPException(404, "Frame not found")
    path = Path(str(frames[index].get("file") or ""))
    root = svc.store.project_dir(sid).resolve()
    try:
        path = path.resolve()
        path.relative_to(root)
    except (ValueError, OSError):
        raise HTTPException(404, "Frame image not found")
    if not path.is_file():
        raise HTTPException(404, "Frame image not found")
    return FileResponse(path, media_type=mimetypes.guess_type(path.name)[0] or "image/png",
                        headers={"Cache-Control": "no-cache"})


@router.post("/projects/{sid}/build")
def build_story(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().build_story, sid, body or {})


# ---------------------------------------------------------------- auto editor
@router.post("/projects/{sid}/upload")
def upload_video(sid: str, file: UploadFile = File(...)):
    size = getattr(file, "size", None)
    return _call(service().upload_video, sid, file.filename or "video.mp4", file.file, size)


@router.post("/projects/{sid}/transcribe")
def transcribe(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().transcribe, sid, body or {})


@router.put("/projects/{sid}/captions")
def save_captions(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().save_captions, sid, (body or {}).get("segments") or [])


@router.post("/projects/{sid}/assemble")
def assemble_autoedit(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().assemble_autoedit, sid, body or {})


# ---------------------------------------------------------------- dubbing
@router.post("/projects/{sid}/translate")
def translate_video(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().translate_video, sid, body or {})


@router.put("/projects/{sid}/translation")
def save_translation(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().save_translation, sid, (body or {}).get("rows") or [])


@router.post("/projects/{sid}/separate")
def separate(sid: str):
    return _call(service().separate, sid)


@router.post("/projects/{sid}/dub")
def dub(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().dub, sid, body or {})


@router.post("/projects/{sid}/assemble-dub")
def assemble_dubbing(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().assemble_dubbing, sid, body or {})


# ---------------------------------------------------------------- subtitles
@router.get("/projects/{sid}/subtitles")
def get_subtitles(sid: str, lang: str = "km"):
    svc = service()
    data = _call(svc.project, sid)
    return {"segments": svc.subtitle_segments(data, lang), "lang": lang}


@router.put("/projects/{sid}/subtitles")
def save_subtitles(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    body = body or {}
    return _call(service().save_subtitles, sid, body.get("segments") or [], body.get("lang") or "km")


@router.post("/projects/{sid}/subtitles/export")
def export_subtitles(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    body = body or {}
    return _call(service().export_subtitles, sid, body.get("format") or "srt", body.get("lang") or "km")


@router.get("/projects/{sid}/subtitles/file/{name}")
def subtitle_file(sid: str, name: str):
    svc = service()
    base = (svc.store.project_dir(sid) / "subtitles").resolve()
    path = (base / Path(name).name).resolve()
    try:
        path.relative_to(base)
    except ValueError:
        raise HTTPException(404, "Subtitle file not found")
    if not path.is_file():
        raise HTTPException(404, "Subtitle file not found")
    return FileResponse(path, media_type="text/plain; charset=utf-8")


# ---------------------------------------------------------------- render / jobs
@router.post("/projects/{sid}/render")
def render(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().render, sid, body or {})


# ---------------------------------------------------------------- render queue
@router.get("/queue")
def queue():
    return _call(service().queue_view)


@router.post("/projects/{sid}/queue")
def enqueue_render(sid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().enqueue_render, sid, body or {})


@router.post("/queue/{qid}/cancel")
def cancel_queue_item(qid: str):
    return _call(service().cancel_queue_item, qid)


@router.delete("/queue/{qid}")
def remove_queue_item(qid: str):
    return _call(service().remove_queue_item, qid)


@router.get("/jobs")
def jobs():
    return {"jobs": _call(service().jobs_view)}


@router.get("/jobs/{jid}")
def job(jid: str):
    return _call(service().job, jid)


@router.post("/jobs/{jid}/cancel")
def cancel_job(jid: str):
    _call(service().cancel_job, jid)
    return {"ok": True}


# ---------------------------------------------------------------- media / voices
@router.get("/media")
def media(q: str = "", kind: str = ""):
    return _call(service().media_library, q, kind)


@router.post("/media")
def upload_media(file: UploadFile = File(...)):
    size = getattr(file, "size", None)
    return _call(service().upload_media, file.filename or "media", file.file, size)


@router.delete("/media/{mid}")
def delete_media(mid: str):
    _call(service().delete_media, mid)
    return {"ok": True}


@router.get("/media/file/{name}")
def media_file(name: str):
    svc = service()
    path = (svc.store.media_dir / Path(name).name).resolve()
    try:
        path.relative_to(svc.store.media_dir.resolve())
    except ValueError:
        raise HTTPException(404, "Media not found")
    if not path.is_file():
        raise HTTPException(404, "Media not found")
    return FileResponse(path, media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream")


@router.get("/voices")
def voices():
    return _call(service().voices)


@router.get("/editor-projects")
def editor_projects():
    svc = service()
    return {"projects": svc._editor_projects()}


# ---------------------------------------------------------------- providers
@router.get("/providers")
def providers():
    return _call(service().providers.view)


@router.patch("/providers/{pid}")
def update_provider(pid: str, body: dict[str, Any] = Body(default_factory=dict)):
    return _call(service().providers.update, pid, body or {})


@router.post("/providers/{pid}/test")
def test_provider(pid: str):
    return _call(service().providers.test, pid)
