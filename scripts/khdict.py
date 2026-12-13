"""Khmer dictionary: word segmentation, spell-check and suggestions.

Word list: resources/dict/khmerdict.txt (81k words, ICU, Unicode License) + the user's own words in
resources/dict/user_words.txt (names, brands, new words — one per line).

Khmer is written without spaces, so text is cut into orthographic clusters (a consonant with its subscripts and
vowel signs: ស្តី, ប្រា) and then into the fewest dictionary words. Clusters no word covers are "unknown": usually a
typo, a name, or a Pali/Sanskrit word that may need a pronunciation entry (lexicon.py).
"""
from __future__ import annotations

import difflib
import re
import threading
from functools import lru_cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DICT_DIR = ROOT / "resources" / "dict"
BASE = DICT_DIR / "khmerdict.txt"
USER = DICT_DIR / "user_words.txt"
MAX_CLUSTERS = 14  # longest word looked up, in clusters

# consonant / independent vowel + (coeng + consonant)* + signs; digits and other characters stand alone
CLUSTER = re.compile(r"[ក-ឳ](?:្[ក-ឳ]|[឴-៑៓៝‌‍])*"
                     r"|[០-៩]+|[។-៚ៜ]|.", re.S)
KHMER_RUN = re.compile(r"[ក-៓៝‌‍]+")
ZW = re.compile(r"[​﻿]")
_lock = threading.Lock()
_state: dict[str, Any] = {"sig": None, "words": set(), "user": set(), "by_first": {}, "by_tail": {}}


def _read(path: Path) -> set[str]:
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return set()
    from khunicode import normalize  # the word lists mix typing orders (ស្រ្ត / ស្ត្រ): store one
    return {normalize(ZW.sub("", l.strip())) for l in lines if l.strip() and not l.lstrip().startswith("#")}


def words() -> set[str]:
    """All known words (reloaded when a file changes)."""
    sig = tuple(p.stat().st_mtime if p.exists() else 0 for p in (BASE, USER))
    if sig != _state["sig"]:
        with _lock:
            if sig != _state["sig"]:
                user = _read(USER)
                allw = _read(BASE) | user
                by_first: dict[str, list[str]] = {}
                by_tail: dict[str, list[str]] = {}
                for w in allw:
                    by_first.setdefault(w[0], []).append(w)
                    by_tail.setdefault(w[1:], []).append(w)
                _state.update(sig=sig, words=allw, user=user, by_first=by_first, by_tail=by_tail)
                _segment_run.cache_clear()
                _suggest.cache_clear()
    return _state["words"]


def clusters(text: str) -> list[str]:
    return CLUSTER.findall(text)


@lru_cache(maxsize=4096)
def _segment_run(run: str) -> tuple[tuple[str, bool], ...]:
    """Fewest unknown clusters, then fewest cuts that split a syllable from its final consonant, then
    fewest words. -> ((piece, known), ...)

    The ICU list also holds fragments (ដើ, រយឺត), so ដើ|រយឺត and ដើរ|យឺត both use two "words". A lone
    consonant right after a cluster with a vowel sign is almost always that syllable's final (ដើ+រ, យឺ+ត):
    cutting there costs a penalty.
    """
    W = _state["words"]
    cl = clusters(run)
    n = len(cl)
    pen = [0] * (n + 1)
    for i in range(1, n):
        if re.fullmatch(r"[\u1780-\u17A2]", cl[i]) and re.search(r"[\u17B6-\u17C5]$", cl[i - 1]):
            pen[i] = 1
    INF = (10 ** 9, 10 ** 9, 10 ** 9)
    best: list[tuple[int, int, int]] = [INF] * (n + 1)
    back: list[tuple[int, bool]] = [(0, False)] * (n + 1)
    best[0] = (0, 0, 0)
    for i in range(n):
        if best[i] == INF:
            continue
        unk, bad, cnt = best[i]
        bad += pen[i]
        # one unknown cluster
        cand = (unk + 1, bad, cnt + 1)
        if cand < best[i + 1]:
            best[i + 1], back[i + 1] = cand, (i, False)
        piece = ""
        for j in range(i, min(n, i + MAX_CLUSTERS)):
            piece += cl[j]
            if piece in W:
                cand = (unk, bad, cnt + 1)
                if cand < best[j + 1]:
                    best[j + 1], back[j + 1] = cand, (i, True)
    out: list[tuple[str, bool]] = []
    k = n
    while k > 0:
        i, known = back[k]
        out.append(("".join(cl[i:k]), known))
        k = i
    out.reverse()
    merged: list[tuple[str, bool]] = []  # glue neighbouring unknown clusters into one piece
    for piece, known in out:
        if merged and not known and not merged[-1][1]:
            merged[-1] = (merged[-1][0] + piece, False)
        else:
            merged.append((piece, known))
    return tuple(merged)


def segment(text: str) -> list[dict[str, Any]]:
    """[{w, start, end, known, khmer}] covering the whole text."""
    words()
    text = str(text or "")
    out, pos = [], 0
    for m in KHMER_RUN.finditer(text):
        if m.start() > pos:
            out.append({"w": text[pos:m.start()], "start": pos, "end": m.start(), "known": True, "khmer": False})
        p = m.start()
        for piece, known in _segment_run(ZW.sub("", m.group())):
            out.append({"w": piece, "start": p, "end": p + len(piece), "known": known, "khmer": True})
            p += len(piece)
        pos = m.end()
    if pos < len(text):
        out.append({"w": text[pos:], "start": pos, "end": len(text), "known": True, "khmer": False})
    return out


def word_ends(text: str) -> list[int]:
    """Character offsets where words end (for line breaking captions)."""
    return [t["end"] for t in segment(text) if t["w"].strip()]


def suggest(word: str, n: int = 5) -> list[str]:
    """Known words that look like `word` (typo fixes)."""
    words()
    return list(_suggest(word, n)) if word else []


@lru_cache(maxsize=2048)
def _suggest(word: str, n: int) -> tuple[str, ...]:
    pool = [w for w in _state["by_first"].get(word[0], []) if abs(len(w) - len(word)) <= 3]
    got = difflib.get_close_matches(word, pool, n=n, cutoff=0.6)
    if len(got) < n:  # first letter typed wrong
        near = _state["by_tail"].get(word[1:], [])
        got += [w for w in near if w not in got][: n - len(got)]
    return tuple(got)


COMMON = DICT_DIR / "common_misspellings.tsv"


def _common() -> dict[str, str]:
    """Well-known misspellings (ភាសារ, អគុណ, ចំនុច …) -> standard spelling, from common_misspellings.tsv."""
    mtime = COMMON.stat().st_mtime if COMMON.exists() else -1
    if _state.get("common_mtime") != mtime:
        from khunicode import normalize
        table: dict[str, str] = {}
        try:
            for line in COMMON.read_text(encoding="utf-8-sig").splitlines():
                if line.strip() and not line.startswith("#") and "\t" in line:
                    w, r = (normalize(x.strip()) for x in line.split("\t", 1))
                    if w and r and w != r:
                        table[w] = r
        except OSError:
            pass
        _state.update(common=table, common_mtime=mtime,
                      common_rx=re.compile("|".join(map(re.escape, sorted(table, key=len, reverse=True)))) if table else None)
    return _state["common"]


def _common_typos(text: str, found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Misspellings the dictionary cannot see (ភាសារ splits into the entries ភា|សារ). A match that is the
    start of a longer real word (ភាសារស់) is left alone."""
    table = _common()
    rx = _state.get("common_rx")
    if rx is None:
        return []
    allw = words()
    taken = [(x["start"], x["end"]) for x in found]
    out = []
    for m in rx.finditer(text):
        i, j = m.span()
        if any(text[i:k] in allw for k in range(j + 1, min(len(text), j + 12) + 1)):
            continue
        if any(s < j and i < e for s, e in taken):
            continue
        out.append({"word": m.group(0), "start": i, "end": j, "suggestions": [table[m.group(0)]], "common": True})
    return out


def check(text: str, limit: int = 60) -> dict[str, Any]:
    """Unknown words with suggestions. A typo usually breaks its neighbours too, so a short known
    piece next to an unknown one is checked together with it."""
    toks = segment(text)
    common = _common_typos(text, [])
    issues = []
    for i, t in enumerate(toks):
        if t["known"] or not t["khmer"]:
            continue
        short = lambda k: 0 <= k < len(toks) and toks[k]["khmer"] and len(clusters(toks[k]["w"])) <= 2
        left = [a for a in (i - 1, i - 2) if short(a) and all(short(x) for x in range(a, i))]
        right = [b for b in (i + 1, i + 2) if short(b) and all(short(x) for x in range(i + 1, b + 1))]
        spans = [(a, b) for a in [i] + left for b in [i] + right]
        best = None
        for a, b in spans:
            w = "".join(x["w"] for x in toks[a:b + 1])
            sug = suggest(w, 5)
            ratio = difflib.SequenceMatcher(None, w, sug[0]).ratio() if sug else 0
            score = ratio * len(w) if ratio >= 0.85 else ratio  # a close match that explains more text wins
            if best is None or score > best[0]:
                best = (score, a, b, w, sug)
        _, a, b, w, sug = best
        if issues and issues[-1]["start"] >= toks[a]["start"]:
            continue
        issues.append({"word": w, "start": toks[a]["start"], "end": toks[b]["end"], "suggestions": sug})
        if len(issues) >= limit:
            break
    issues = [x for x in issues if not any(c["start"] < x["end"] and x["start"] < c["end"] for c in common)] + common
    issues.sort(key=lambda x: x["start"])
    kh = [t for t in toks if t["khmer"]]
    return {"issues": issues[:limit], "words": len(kh), "known": sum(t["known"] for t in kh),
            "tokens": [{"w": t["w"], "known": t["known"]} for t in toks if t["khmer"]][:400]}


def add_user_words(new: list[str]) -> int:
    """Remember correct words (names, brands...). Returns how many were added."""
    words()
    clean = []
    for w in new:
        w = ZW.sub("", str(w or "").strip())
        if w and re.fullmatch(r"[ក-៿]+", w) and w not in _state["words"] and w not in clean:
            clean.append(w)
    if clean:
        DICT_DIR.mkdir(parents=True, exist_ok=True)
        with open(USER, "a", encoding="utf-8") as f:
            for w in clean:
                f.write(w + "\n")
    return len(clean)


def stats() -> dict[str, Any]:
    return {"words": len(words()), "user": len(_state["user"]), "source": "ICU khmerdict (Unicode License)"}


if __name__ == "__main__":
    import sys
    import time
    sys.stdout.reconfigure(encoding="utf-8")
    t = time.time()
    print(stats(), f"{time.time() - t:.2f}s")
    for s in ["អត្តាហិ អត្តនោនាថោ", "ខ្ញុំស្រលាញ់ប្រទេសកម្ពុជា", "សួស្ដីបងប្អូនទាំងអស់គ្នា",
              "ប្រាសាទអង្គរវត្តស្ថិតនៅខេត្តសៀមរាប", "ខ្ញុំចង់ទៅសាលារៀនថ្ងែនេះ", "បច្ចេកវិទ្យាព័ត៌មានវិទ្យា"]:
        t = time.time()
        r = check(s)
        print(s, "|", " ".join(x["w"] + ("" if x["known"] else "?") for x in r["tokens"]),
              "|", [(x["word"], x["suggestions"][:3]) for x in r["issues"]], f"{(time.time() - t) * 1000:.0f}ms")
