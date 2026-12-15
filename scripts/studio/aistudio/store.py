"""File-backed persistence for the AI Video Studio.

The repository has no database and no user authentication: it is a local studio
whose projects live in JSON folders.  This module follows that convention.  All
writes are atomic, projects support soft delete/restore, and every record keeps
created/updated timestamps.  It can be swapped for a SQL repository later without
changing the service layer.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import time
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, Iterable

PROJECT_TYPES = {"story", "autoedit", "dubbing", "website"}
PROJECT_STATUS = {
    "draft", "uploaded", "analyzing", "generating", "processing",
    "rendering", "completed", "failed", "cancelled", "archived",
}
_SID = re.compile(r"^[A-Za-z0-9_\-]+$")


def now() -> float:
    return time.time()


def new_id(prefix: str = "sp") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def _atomic_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f"{path.suffix}.{uuid.uuid4().hex[:8]}.tmp")  # two threads may save at once
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        for wait in (0.01, 0.02, 0.05, 0.1, 0.2, 0.4, 0.8, None):
            try:
                tmp.replace(path)
                return
            except PermissionError:  # Windows: another request is reading the file right now
                if wait is None:
                    raise
                time.sleep(wait)
    finally:
        tmp.unlink(missing_ok=True)


def _read_json(path: Path, default: Any) -> Any:
    for wait in (0.01, 0.03, 0.1, 0.3, 0):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except PermissionError:  # Windows: being replaced right now; "not there" would be the wrong answer
            time.sleep(wait)
        except Exception:
            return default
    return default


class StudioStore:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.dir = self.root / "studio_data"
        self.projects_dir = self.dir / "projects"
        self.media_dir = self.dir / "media"
        self.cache_dir = self.dir / "cache"
        self.activity_file = self.dir / "activity.json"
        self.jobs_file = self.dir / "jobs.json"
        self.settings_file = self.dir / "settings.json"
        self.usage_file = self.dir / "usage.json"
        for d in (self.projects_dir, self.media_dir, self.cache_dir):
            d.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------- projects
    def project_path(self, sid: str) -> Path:
        if not _SID.fullmatch(sid or ""):
            raise ValueError("Bad studio project id")
        return self.projects_dir / f"{sid}.json"

    def create_project(self, title: str, kind: str = "story", **extra: Any) -> dict[str, Any]:
        if kind not in PROJECT_TYPES:
            raise ValueError(f"Unknown project type: {kind}")
        sid = new_id(kind[:2])
        ts = now()
        data: dict[str, Any] = {
            "id": sid,
            "title": (title or "Untitled").strip()[:120],
            "description": "",
            "type": kind,
            "status": "draft",
            "owner": "local",
            "source_lang": "auto",
            "target_lang": "km",
            "editor_pid": None,
            "media_id": None,
            "created": ts,
            "updated": ts,
            "deleted": False,
            "archived": False,
            "tags": [],
            "settings": {
                "width": 1920, "height": 1080, "fps": 30, "aspect": "16:9",
                "style": "cinematic", "audience": "general", "duration": 60,
                "voice": "m_vichet", "preset": "reading", "captions": True,
                "target_lang": "km",
            },
            "stages": [],
            "script": {"title": "", "scenes": [], "moods": [], "words": 0},
            "characters": [],
            "storyboard": {"frames": [], "approved": False},
            "transcript": {"language": "auto", "segments": [], "speakers": []},
            "translation": {"source": "auto", "target": "km", "rows": []},
            "audio": {"stems": {}, "mix": {}, "separation": None},
            "render": {"outputs": []},
        }
        data.update({k: v for k, v in extra.items() if v is not None})
        self.save_project(data)
        self.log_activity("project.created", f"បង្កើតគម្រោង “{data['title']}”", sid)
        return data

    def save_project(self, data: dict[str, Any]) -> dict[str, Any]:
        data["updated"] = now()
        data.setdefault("deleted", False)
        data.setdefault("archived", False)
        _atomic_json(self.project_path(str(data["id"])), data)
        return data

    def get_project(self, sid: str) -> dict[str, Any]:
        data = _read_json(self.project_path(sid), None)
        if not isinstance(data, dict):
            raise KeyError(sid)
        return data

    def get_project_optional(self, sid: str) -> dict[str, Any] | None:
        try:
            return self.get_project(sid)
        except (KeyError, ValueError):
            return None

    def update_project(self, sid: str, patch: dict[str, Any]) -> dict[str, Any]:
        data = self.get_project(sid)
        for k, v in patch.items():
            if k in ("id", "created"):
                continue
            if k in ("settings", "script", "transcript", "translation", "audio", "storyboard", "render") \
                    and isinstance(v, dict) and isinstance(data.get(k), dict):
                data[k].update(v)
            else:
                data[k] = v
        if patch.get("status") in PROJECT_STATUS:
            data["status"] = patch["status"]
        return self.save_project(data)

    def list_projects(self, include_deleted: bool = False) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for p in self.projects_dir.glob("*.json"):
            d = _read_json(p, None)
            if not isinstance(d, dict):
                continue
            if d.get("deleted") and not include_deleted:
                continue
            out.append(d)
        out.sort(key=lambda x: -float(x.get("updated") or 0))
        return out

    def duplicate_project(self, sid: str, title: str | None = None) -> dict[str, Any]:
        src = self.get_project(sid)
        data = json.loads(json.dumps(src, ensure_ascii=False))
        data["id"] = new_id(str(src.get("type", "sp"))[:2])
        data["title"] = (title or f"{src.get('title', 'Project')} (copy)")[:120]
        data["created"] = data["updated"] = now()
        data["status"] = "draft"
        data["editor_pid"] = None
        data["render"] = {"outputs": []}
        # storyboard images are copied, not shared, so deleting one project never hurts the other
        old = self.project_dir(sid)
        new = self.project_dir(str(data["id"]))
        if old.exists():
            shutil.copytree(old, new, dirs_exist_ok=True, ignore=shutil.ignore_patterns("cache"))
        self.save_project(data)
        self.log_activity("project.duplicated", f"ចម្លងគម្រោង “{src.get('title', '')}”", str(data["id"]))
        return data

    def delete_project(self, sid: str, hard: bool = False) -> None:
        data = self.get_project(sid)
        if hard:
            self.project_path(sid).unlink(missing_ok=True)
            shutil.rmtree(self.project_dir(sid), ignore_errors=True)
            return
        data["deleted"] = True
        data["status"] = "cancelled"
        self.save_project(data)
        self.log_activity("project.deleted", f"លុបគម្រោង “{data.get('title', '')}”", sid)

    def restore_project(self, sid: str) -> dict[str, Any]:
        data = self.get_project(sid)
        data["deleted"] = False
        if data.get("status") == "cancelled":
            data["status"] = "draft"
        return self.save_project(data)

    def archive_project(self, sid: str) -> dict[str, Any]:
        data = self.get_project(sid)
        data["archived"] = True
        data["status"] = "archived"
        return self.save_project(data)

    def project_dir(self, sid: str) -> Path:
        if not _SID.fullmatch(sid or ""):
            raise ValueError("Bad studio project id")
        return self.projects_dir / sid

    # ------------------------------------------------------------- version history
    def versions_dir(self, sid: str) -> Path:
        d = self.project_dir(sid) / "versions" / "studio"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @staticmethod
    def _fingerprint(data: dict[str, Any]) -> str:
        # Ignore the volatile "updated" stamp so identical content is de-duplicated.
        body = {k: v for k, v in data.items() if k != "updated"}
        raw = json.dumps(body, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
        return hashlib.sha1(raw).hexdigest()

    def snapshot_project(self, sid: str, label: str = "checkpoint", *, force: bool = False) -> str | None:
        """Save a restore point of the studio project (script, scenes, storyboard, ...).

        Identical back-to-back snapshots are skipped unless ``force`` is set, so
        autosave cannot flood the history. Older than 40 entries are pruned.
        """
        data = self.get_project(sid)
        fp = self._fingerprint(data)
        if not force:
            existing = self.list_versions(sid)
            if existing and existing[0].get("fingerprint") == fp:
                return None
        safe = re.sub(r"[^\w.\-\u1780-\u17FF]+", "-", label or "checkpoint")[:32].strip("-") or "checkpoint"
        name = f"{time.strftime('%Y%m%d_%H%M%S')}_{safe}_{uuid.uuid4().hex[:6]}.json"
        vdir = self.versions_dir(sid)
        _atomic_json(vdir / name, {"label": label, "at": now(), "fingerprint": fp, "data": data})
        for old in sorted(vdir.glob("*.json"))[:-40]:
            old.unlink(missing_ok=True)
        return name

    def list_versions(self, sid: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for p in sorted(self.versions_dir(sid).glob("*.json"), reverse=True):
            d = _read_json(p, {})
            if not isinstance(d, dict):
                continue
            out.append({"name": p.name, "label": str(d.get("label") or ""),
                        "at": float(d.get("at") or 0), "bytes": p.stat().st_size,
                        "fingerprint": str(d.get("fingerprint") or "")})
        return out

    def restore_version(self, sid: str, name: str) -> dict[str, Any]:
        vdir = self.versions_dir(sid)
        path = vdir / Path(name).name
        if path.suffix != ".json" or not path.is_file():
            raise KeyError(name)
        payload = _read_json(path, None)
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
            raise KeyError(name)
        current = self.get_project(sid)
        # Keep the pre-restore state so a restore itself can be undone.
        self.snapshot_project(sid, "before-restore", force=True)
        data = payload["data"]
        data["id"] = sid
        data["created"] = current.get("created", data.get("created", now()))
        data["restored_at"] = now()
        self.save_project(data)
        self.log_activity("project.restored", f"ស្តារគម្រោង “{data.get('title', '')}”", sid,
                          {"version": path.name})
        return data

    def delete_version(self, sid: str, name: str) -> bool:
        path = self.versions_dir(sid) / Path(name).name
        if path.suffix != ".json" or not path.is_file():
            return False
        path.unlink(missing_ok=True)
        return True

    # ------------------------------------------------------------- export / import
    def export_bundle(self, sid: str) -> tuple[Path, str]:
        """Zip the project JSON plus its media into a portable bundle."""
        data = self.get_project(sid)
        base = self.project_dir(sid)
        out_dir = self.cache_dir / "exports"
        out_dir.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^\w.\-\u1780-\u17FF]+", "_", str(data.get("title") or sid))[:60].strip("_") or sid
        fname = f"{slug}_{sid}.zip"
        out = out_dir / fname
        path_map: dict[str, str] = {}
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("project.json", json.dumps(data, ensure_ascii=False, indent=1))
            for f in base.rglob("*"):
                if not f.is_file():
                    continue
                rel = f.relative_to(base).as_posix()
                if rel.startswith("cache/"):
                    continue
                arc = f"files/{rel}"
                zf.write(f, arc)
                path_map[str(f.resolve())] = arc
            zf.writestr("manifest.json", json.dumps({
                "format": "kvs-project", "version": 1, "sid": sid,
                "exported_at": now(), "path_map": path_map,
            }, ensure_ascii=False, indent=1))
        return out, fname

    def import_bundle(self, stream: Any) -> dict[str, Any]:
        """Restore a bundle produced by :meth:`export_bundle` as a new project."""
        tmp = self.cache_dir / f"import_{uuid.uuid4().hex[:8]}.zip"
        try:
            with tmp.open("wb") as fh:
                shutil.copyfileobj(stream, fh, 1024 * 1024)
            with zipfile.ZipFile(tmp) as zf:
                names = zf.namelist()
                for n in names:
                    pp = PurePosixPath(n)
                    if pp.is_absolute() or ".." in pp.parts:
                        raise ValueError("Unsafe archive path")
                if "project.json" not in names:
                    raise ValueError("Not an AI Studio project bundle (missing project.json)")
                project = json.loads(zf.read("project.json").decode("utf-8"))
                if not isinstance(project, dict):
                    raise ValueError("Invalid project.json in bundle")
                manifest = {}
                if "manifest.json" in names:
                    manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
                new_sid = new_id(str(project.get("type") or "sp")[:2])
                dest = self.project_dir(new_sid)
                dest.mkdir(parents=True, exist_ok=True)
                for n in names:
                    if not n.startswith("files/") or n.endswith("/"):
                        continue
                    rel = PurePosixPath(n[len("files/"):])
                    if not rel.parts or ".." in rel.parts:
                        continue
                    target = dest.joinpath(*rel.parts)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(n) as src, target.open("wb") as out:
                        shutil.copyfileobj(src, out, 1024 * 1024)
        finally:
            tmp.unlink(missing_ok=True)

        # Rewrite absolute file paths recorded at export time to the new location.
        remap: dict[str, str] = {}
        for old, arc in (manifest.get("path_map") or {}).items():
            if isinstance(arc, str) and arc.startswith("files/"):
                remap[str(old)] = str(dest.joinpath(*PurePosixPath(arc[len("files/"):]).parts))

        def walk(value: Any) -> Any:
            if isinstance(value, str):
                if value in remap:
                    return remap[value]
                for old, new in remap.items():
                    if old and old in value:
                        return value.replace(old, new)
                return value
            if isinstance(value, list):
                return [walk(x) for x in value]
            if isinstance(value, dict):
                return {k: walk(x) for k, x in value.items()}
            return value

        project = walk(project)
        project["id"] = new_sid
        project["created"] = project["updated"] = now()
        project["deleted"] = False
        project["archived"] = False
        project["tags"] = list(project.get("tags") or [])
        # Editor timelines and render outputs do not travel with the bundle.
        project["editor_pid"] = None
        project["render"] = {"outputs": []}
        project["imported_from"] = str(manifest.get("sid") or "")
        self.save_project(project)
        self.log_activity("project.imported", f"នាំចូលគម្រោង “{project.get('title', '')}”", new_sid)
        return project

    # ------------------------------------------------------------- activity / jobs
    def log_activity(self, kind: str, message: str, project_id: str | None = None,
                     detail: dict[str, Any] | None = None) -> dict[str, Any]:
        items = _read_json(self.activity_file, [])
        if not isinstance(items, list):
            items = []
        row = {"id": new_id("act"), "kind": kind, "message": message, "project": project_id,
               "detail": detail or {}, "at": now()}
        items.append(row)
        _atomic_json(self.activity_file, items[-500:])
        return row

    def activity(self, limit: int = 30) -> list[dict[str, Any]]:
        items = _read_json(self.activity_file, [])
        return list(reversed(items))[:limit] if isinstance(items, list) else []

    def record_job(self, job_id: str, project_id: str | None, kind: str, **extra: Any) -> dict[str, Any]:
        items = _read_json(self.jobs_file, [])
        if not isinstance(items, list):
            items = []
        row = {"id": job_id, "project": project_id, "kind": kind, "status": "running",
               "created": now(), "updated": now(), **extra}
        items.append(row)
        _atomic_json(self.jobs_file, items[-1000:])
        return row

    def update_job(self, job_id: str, **patch: Any) -> None:
        items = _read_json(self.jobs_file, [])
        if not isinstance(items, list):
            return
        for row in items:
            if row.get("id") == job_id:
                row.update(patch)
                row["updated"] = now()
                break
        _atomic_json(self.jobs_file, items[-1000:])

    def jobs(self, limit: int = 100) -> list[dict[str, Any]]:
        items = _read_json(self.jobs_file, [])
        return list(reversed(items))[-limit:] if isinstance(items, list) else []

    # ------------------------------------------------------------- settings / usage
    def settings(self) -> dict[str, Any]:
        defaults = {
            "max_upload_mb": 2048,
            "max_duration_s": 7200,
            "max_concurrent_jobs": 2,
            "default_resolution": "1080p",
            "allow_4k": False,
            "render_quality": "high",
            "monthly_generation_limit": 0,
            "theme": "dark",
        }
        d = _read_json(self.settings_file, {})
        return {**defaults, **(d if isinstance(d, dict) else {})}

    def save_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        data = {**self.settings(), **{k: v for k, v in patch.items() if v is not None}}
        _atomic_json(self.settings_file, data)
        return data

    def usage(self) -> dict[str, Any]:
        d = _read_json(self.usage_file, {})
        return d if isinstance(d, dict) else {}

    def add_usage(self, **counts: float) -> dict[str, Any]:
        d = self.usage()
        for k, v in counts.items():
            d[k] = round(float(d.get(k, 0)) + float(v), 4)
        d["updated"] = now()
        _atomic_json(self.usage_file, d)
        return d

    # ------------------------------------------------------------- media library
    def media_index(self) -> list[dict[str, Any]]:
        d = _read_json(self.media_dir / "index.json", [])
        return d if isinstance(d, list) else []

    def save_media_index(self, items: Iterable[dict[str, Any]]) -> None:
        _atomic_json(self.media_dir / "index.json", list(items)[-5000:])

    def add_media(self, item: dict[str, Any]) -> dict[str, Any]:
        items = self.media_index()
        items.append(item)
        self.save_media_index(items)
        return item

    def remove_media(self, mid: str) -> bool:
        items = self.media_index()
        keep = [x for x in items if x.get("id") != mid]
        if len(keep) == len(items):
            return False
        self.save_media_index(keep)
        return True

    def storage_bytes(self) -> dict[str, int]:
        def size(p: Path) -> int:
            return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0
        return {"studio": size(self.dir), "projects": size(self.root / "projects"),
                "resources": size(self.root / "resources"), "total": size(self.root)}
