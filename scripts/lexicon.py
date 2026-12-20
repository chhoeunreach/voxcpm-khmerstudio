"""Khmer pronunciation dictionary for the AI voice.

Some words are written one way and said another way, Pali/Sanskrit words above all
(អត្តាហិ អត្តនោនាថោ is chanted "... អត្តណោ នៀថោ"). The voice model reads letters as it learned them,
so before speaking, each written form is replaced by a spelling that sounds right.
Only the voice gets the spoken form: captions and subtitles keep the correct written text.

resources/pronunciation.json:
  {"entries": [{"written": "...", "spoken": "...", "note": "...", "on": true}],
   "rules":   [{"pattern": "regex", "replace": "...", "note": "...", "on": true}]}
Entries: exact text, longest first, all in one pass (a replacement is never replaced again).
Rules (advanced): regular expressions applied afterwards, in order.
"""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any

PATH = Path(__file__).resolve().parent.parent / "resources" / "pronunciation.json"
ZW = re.compile("[​‌‍﻿]")  # zero-width spaces/joiners some Khmer keyboards add

DEFAULT: dict[str, Any] = {
    "entries": [
        {"written": "អត្តនោនាថោ", "spoken": "អត្តណោ នៀថោ", "note": "បាលី · អត្តាហិ អត្តនោនាថោ", "on": True},
        {"written": "អត្តនោ", "spoken": "អត្តណោ", "note": "បាលី · អត្តាហិ អត្តនោនាថោ (ខ្លួនជាទីពឹងនៃខ្លួន)", "on": True},
        {"written": "នាថោ", "spoken": "នៀថោ", "note": "បាលី · ទីពឹង", "on": True},
        {"written": "កញ្ចនា", "spoken": "កាន់ចាក់ណា", "note": "បាលី · ណា សំឡេងអ (វចនានុក្រម: កាញ់·ចៈ·ណា)", "on": True},
        {"written": "កញ្ចានា", "spoken": "កាន់ចាក់ណា", "note": "ណា សំឡេងអ", "on": True},
    ],
    "rules": [],
}

_lock = threading.Lock()
_cache: dict[str, Any] = {"mtime": None, "data": None, "rx": None, "rules": None}


def load() -> dict[str, Any]:
    if not PATH.exists():
        return json.loads(json.dumps(DEFAULT))
    try:
        d = json.loads(PATH.read_text(encoding="utf-8"))
    except Exception:
        return json.loads(json.dumps(DEFAULT))
    return {"entries": list(d.get("entries") or []), "rules": list(d.get("rules") or [])}


def clean(data: dict[str, Any]) -> dict[str, Any]:
    """Validate and tidy what the editor sends. Raises ValueError with a Khmer message."""
    entries, seen = [], set()
    for e in data.get("entries") or []:
        w = ZW.sub("", str(e.get("written") or "")).strip()
        sp = ZW.sub("", str(e.get("spoken") or "")).strip()
        if not w or not sp:
            continue
        if w in seen:
            raise ValueError(f"ពាក្យ “{w}” មានពីរដង")
        seen.add(w)
        entries.append({"written": w, "spoken": sp, "note": str(e.get("note") or "").strip(), "on": e.get("on", True) is not False})
    rules = []
    for r in data.get("rules") or []:
        pat = str(r.get("pattern") or "")
        if not pat.strip():
            continue
        try:
            re.compile(pat)
        except re.error as exc:
            raise ValueError(f"ច្បាប់ “{pat}” មិនត្រឹមត្រូវ: {exc}") from None
        rules.append({"pattern": pat, "replace": str(r.get("replace") or ""), "note": str(r.get("note") or "").strip(),
                      "on": r.get("on", True) is not False})
    return {"entries": entries, "rules": rules}


def save(data: dict[str, Any]) -> dict[str, Any]:
    data = clean(data)
    with _lock:
        PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(PATH)
        _cache["mtime"] = None
    return data


def _compiled():
    mtime = PATH.stat().st_mtime if PATH.exists() else -1
    with _lock:
        if _cache["mtime"] != mtime:
            d = load()
            from khunicode import normalize  # entries match text in standard Khmer order
            ent = {normalize(e["written"]): e["spoken"] for e in d["entries"] if e.get("on", True) and e.get("written")}
            rx = re.compile("|".join(re.escape(w) for w in sorted(ent, key=len, reverse=True))) if ent else None
            rules = []
            for r in d["rules"]:
                if r.get("on", True):
                    try:
                        rules.append((re.compile(r["pattern"]), r.get("replace", "")))
                    except re.error:
                        pass
            _cache.update(mtime=mtime, data=ent, rx=rx, rules=rules)
        return _cache["data"], _cache["rx"], _cache["rules"]


def apply(text: str, hits: list[dict[str, str]] | None = None, *,
          grammar: bool = True, foreign: bool = True, lang_mode: str | None = None) -> str:
    """Written Khmer -> the spelling the voice should read. `hits` (optional) collects what was changed.

    Order: Khmer grammar/orthography cleanup -> your pronunciation entries -> your regex rules ->
    the language policy for Latin words (langmix.py). Captions keep the written text.

    lang_mode: "auto" (default — single loanwords get Khmer sounds, multi-word Latin phrases
    stay native so the model reads them in their own language), "native" (every language keeps
    its script) or "khmer" (traditional: all Latin words -> Khmer sounds).
    """
    if not text:
        return text
    try:
        import khmer_norm
    except ImportError:  # studio adds scripts/ to sys.path; keep a cold import working
        import sys
        from pathlib import Path as _Path
        sys.path.insert(0, str(_Path(__file__).resolve().parent))
        import khmer_norm

    from khunicode import normalize
    out = normalize(ZW.sub("", text))  # typing-order fixes (ស្រ្ត→ស្ត្រ, េា→ោ, …)
    if grammar:
        out = khmer_norm.fix_grammar(out, hits)
    ent, rx, rules = _compiled()
    if rx is not None:
        def sub(m: re.Match) -> str:
            if hits is not None:
                hits.append({"written": m.group(0), "spoken": ent[m.group(0)]})
            return ent[m.group(0)]
        out = rx.sub(sub, out)
    for pat, rep in rules:
        new = pat.sub(rep, out)
        if new != out and hits is not None:
            hits.append({"rule": pat.pattern, "spoken": rep})
        out = new
    if foreign:
        import langmix
        out = langmix.read_by_lang(out, lang_mode or "auto", hits)
    return out
