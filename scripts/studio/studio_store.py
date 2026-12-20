"""JSON storage for AI Studio projects (additive, schema v1).

Does NOT touch existing timeline projects (projects/<id>/project.json).
Each AI Studio project is stored as projects/<id>/studio_project.json.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _slug(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9\u1780-\u17FF]+", "-", (name or "").strip()).strip("-").lower()
    return s[:40] or "studio"


def new_id(name: str = "") -> str:
    # the id is also a folder name and must pass _project_dir's check: Latin letters and digits only
    # (a Khmer name such as "កសិករក្រីក្រ" keeps its full name in project["name"], not in the id)
    ascii_part = re.sub(r"[^a-z0-9]+", "-", _slug(name)).strip("-")[:24] or "project"
    return f"{time.strftime('%Y%m%d_%H%M%S')}_{ascii_part}_{uuid.uuid4().hex[:6]}"


def default_project(name: str = "", project_type: str = "story_to_video") -> dict[str, Any]:
    pid = new_id(name or "project")
    now = _now()
    return {
        "schema_version": SCHEMA_VERSION,
        "id": pid,
        "name": name or "Untitled AI Studio Project",
        "project_type": project_type,
        "status": "draft",
        "created_at": now,
        "updated_at": now,
        "config": {
            "language": "km",
            "target_audience": "general",
            "category": "story",
            "tone": "educational",
            "duration_sec": 60,
            "aspect": "16:9",
            "style": "2d_cartoon",
        },
        "script": {
            "title": "",
            "topic": "",
            "source_text": "",
            "introduction": "",
            "ending": "",
            "moral_lesson": "",
            "raw_text": "",
        },
        "scenes": [],
        "characters": [],
        "voice_assignments": [],
        "storyboard": [],
        "media": [],
        "render_jobs": [],
    }


def _project_dir(projects_dir: Path, pid: str) -> Path:
    # guard against path traversal
    if not re.fullmatch(r"[A-Za-z0-9_\-]+", pid or ""):
        raise ValueError("invalid project id")
    return projects_dir / pid


def project_path(projects_dir: Path, pid: str) -> Path:
    return _project_dir(projects_dir, pid) / "studio_project.json"


def save(projects_dir: Path, project: dict[str, Any]) -> dict[str, Any]:
    pid = str(project.get("id") or "").strip()
    if not pid:
        raise ValueError("project id required")
    pdir = _project_dir(projects_dir, pid)
    pdir.mkdir(parents=True, exist_ok=True)
    project["schema_version"] = SCHEMA_VERSION
    project["updated_at"] = _now()
    path = pdir / "studio_project.json"
    path.write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
    return project


def load(projects_dir: Path, pid: str) -> dict[str, Any]:
    path = project_path(projects_dir, pid)
    if not path.exists():
        raise FileNotFoundError(pid)
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("invalid studio project")
    return data


def list_projects(projects_dir: Path) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if not projects_dir.exists():
        return items
    for p in projects_dir.iterdir():
        if not p.is_dir():
            continue
        sp = p / "studio_project.json"
        if not sp.exists():
            continue
        try:
            data = json.loads(sp.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        items.append({
            "id": data.get("id", p.name),
            "name": data.get("name", p.name),
            "project_type": data.get("project_type", "story_to_video"),
            "status": data.get("status", "draft"),
            "updated_at": data.get("updated_at", ""),
            "created_at": data.get("created_at", ""),
            "scene_count": len(data.get("scenes") or []),
            "character_count": len(data.get("characters") or []),
        })
    items.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
    return items


def delete_project(projects_dir: Path, pid: str) -> bool:
    path = project_path(projects_dir, pid)
    if not path.exists():
        return False
    path.unlink()
    try:  # the folder may also hold a timeline project: remove it only when nothing else is left
        path.parent.rmdir()
    except OSError:
        pass
    return True
