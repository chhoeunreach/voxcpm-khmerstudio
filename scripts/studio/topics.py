"""Topic / idea suggestions for **Text → វីដេអូ**.

Curated Khmer video ideas live in ``resources/topic_ideas.json`` (editable). Each idea has a
tone (the same values as the Script style select), a category, a trend score and a short note.

* Trending = ideas with ``trend >= TREND_MIN``, hottest first (sale + funny lead).
* The other groups keep category order but also surface the hottest idea first.
* Like the template library, this is a curated/seasonal judgement — **not** live TikTok or
  Facebook data (there is no free API for that).
"""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
PATH = ROOT / "resources" / "topic_ideas.json"

TREND_MIN = 70
TREND_MAX = 16

TONES = {"educational", "tips", "news", "story", "promo", "motivation", "funny"}
CAT_TONE = {"sale": "promo"}

_DEFAULT: dict[str, Any] = {"updated": "", "note": "", "groups": [], "ideas": []}
_CACHE: dict[str, Any] = {"mtime": None, "data": _DEFAULT}
_LOCK = threading.Lock()


def _load() -> dict[str, Any]:
    mtime = PATH.stat().st_mtime if PATH.exists() else -1
    with _LOCK:
        if _CACHE["mtime"] != mtime:
            data: Any = {}
            if PATH.exists():
                try:
                    data = json.loads(PATH.read_text(encoding="utf-8"))
                except Exception:
                    data = {}
            _CACHE.update(mtime=mtime, data=data if isinstance(data, dict) else {})
        return _CACHE["data"]


def _score(value: Any) -> int:
    try:
        return max(0, min(100, int(value)))
    except (TypeError, ValueError):
        return 0


def _groups(data: dict[str, Any]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in data.get("groups") or []:
        if not isinstance(raw, dict):
            continue
        gid = str(raw.get("id") or "").strip()
        if not gid or gid in seen:
            continue
        seen.add(gid)
        out.append({"id": gid, "label": str(raw.get("label") or gid),
                    "icon": str(raw.get("icon") or ""), "hint": str(raw.get("hint") or "")})
    return out


def _ideas(data: dict[str, Any], cats: set[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for order, raw in enumerate(data.get("ideas") or []):
        if not isinstance(raw, dict):
            continue
        topic = re.sub(r"\s+", " ", str(raw.get("topic") or "")).strip()
        if not topic:
            continue
        cat = str(raw.get("cat") or "").strip() or "tips"
        if cat not in cats:
            cat = "tips" if "tips" in cats else sorted(cats)[0]
        tone = str(raw.get("tone") or CAT_TONE.get(cat) or cat).strip()
        if tone not in TONES:
            tone = CAT_TONE.get(cat, "educational")
        out.append({"topic": topic, "cat": cat, "tone": tone, "trend": _score(raw.get("trend")),
                    "note": str(raw.get("note") or "").strip(), "_order": order})
    return out


def groups() -> dict[str, Any]:
    """Everything the Studio needs: groups (trending first) with their sorted ideas."""
    data = _load()
    meta = _groups(data)
    if not meta:  # no / broken file: the dialog simply shows no suggestions
        return {"updated": str(data.get("updated") or ""), "note": str(data.get("note") or ""), "groups": []}
    cats = {g["id"] for g in meta}
    ideas = _ideas(data, cats)
    out: list[dict[str, Any]] = []
    for g in meta:
        gid = g["id"]
        if gid == "trending":
            items = sorted((i for i in ideas if i["trend"] >= TREND_MIN),
                           key=lambda i: (-i["trend"], i["_order"]))[:TREND_MAX]
        else:
            items = sorted((i for i in ideas if i["cat"] == gid),
                           key=lambda i: (-i["trend"], i["_order"]))
        if not items and gid == "trending":
            continue
        out.append({**g, "count": len(items),
                    "items": [{k: v for k, v in i.items() if k != "_order"} for i in items]})
    return {"updated": str(data.get("updated") or ""), "note": str(data.get("note") or ""),
            "groups": out}


def main() -> None:
    res = groups()
    print(f"topic ideas · updated {res['updated']}")
    for g in res["groups"]:
        print(f"\n{g['label']}  ({g['count']})")
        for it in g["items"][:6]:
            print(f"  · {it['topic']}  [{it['tone']} · {it['trend']}]")
    print(f"\n{sum(g['count'] for g in res['groups'])} ideas in {len(res['groups'])} groups")


if __name__ == "__main__":
    main()
