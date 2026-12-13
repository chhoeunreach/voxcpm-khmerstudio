"""Auto highlights: find the best moments of a long video and cut them into 30-60 s shorts.

Signals, per spoken sentence (Whisper):
  * energy  - how aroused/excited the voice sounds (dubfit emotion model), relative to this video
  * density - how much of the window is speech (no dead air)
  * motion  - how much the picture moves (frame differences)
  * hook    - the first line grabs attention (question, exclamation, energetic start)
  * story   - the window starts after a pause and ends on a finished sentence
  * AI pick - a small language model (Qwen2.5) reads the transcript and proposes the most engaging,
              self-contained moments with a title (not for Khmer/Lao/Burmese text, which it reads poorly)
Windows always start and end on sentence boundaries, so nobody is cut mid-word.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import numpy as np


def motion_curve(src: Path, duration: float, fps: float = 2.0) -> np.ndarray:
    """Picture change per 1/fps s (0..1), from tiny grey frames."""
    w, h = 64, 36
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-an", "-vf", f"fps={fps},scale={w}:{h},format=gray",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    n = len(raw) // (w * h)
    if n < 2:
        return np.zeros(max(1, int(duration * fps)))
    f = np.frombuffer(raw[: n * w * h], np.uint8).reshape(n, h * w).astype(np.float32)
    d = np.abs(np.diff(f, axis=0)).mean(1) / 255.0
    return np.concatenate([[d[0]], d])


def _z(x: np.ndarray) -> np.ndarray:
    s = float(np.std(x))
    return (x - float(np.mean(x))) / s if s > 1e-6 else np.zeros_like(x)


_END = re.compile(r"[.!?។៕。！？…]\s*$")


def candidates(rows: list[dict[str, Any]], arousal: np.ndarray, motion: np.ndarray, mfps: float,
               min_len: float, max_len: float) -> list[dict[str, Any]]:
    """Every sentence-aligned window of min_len..max_len seconds, with its score parts."""
    n = len(rows)
    az = _z(arousal) if n else arousal
    mz = _z(motion) if motion.size else motion
    out = []
    for i in range(n):
        a = rows[i]["start"]
        gap_before = a - rows[i - 1]["end"] if i else 9.0
        for j in range(i, n):
            b = rows[j]["end"]
            dur = b - a
            if dur > max_len:
                break
            if dur < min_len:
                continue
            idx = range(i, j + 1)
            speech = sum(rows[k]["end"] - rows[k]["start"] for k in idx)
            m0, m1 = int(a * mfps), max(int(a * mfps) + 1, int(b * mfps))
            mot = float(np.mean(mz[m0:m1])) if mz.size and m0 < mz.size else 0.0
            first = rows[i]["text"]
            hook = 0.5 * bool(re.search(r"[?!？！]", first)) + 0.5 * max(0.0, float(az[i]))
            story = 0.5 * (gap_before >= 0.4) + 0.5 * bool(_END.search(rows[j]["text"]))
            energy = float(np.mean(az[i:j + 1]))
            # energy counts most; a lively hook and a complete thought make a good short
            score = 1.0 * energy + 0.8 * min(1.0, speech / dur) + 0.35 * mot + 0.4 * hook + 0.4 * story
            out.append({"i": i, "j": j, "start": a, "end": b, "score": score,
                        "parts": {"energy": round(energy, 2), "speech": round(speech / dur, 2), "motion": round(mot, 2),
                                  "hook": round(hook, 2), "story": round(story, 2)}})
    return out


def llm_picks(rows: list[dict[str, Any]], lang: str, n: int, min_len: float, max_len: float,
              job: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """The language model reads the transcript (in ~6-minute parts) and proposes moments: [{i, j, title, why}]."""
    import dubfit as DF
    if lang in DF.NO_LLM or not rows:
        return []
    tok, model = _llm()
    picks: list[dict[str, Any]] = []
    total = rows[-1]["end"]
    win, t = 360.0, 0.0
    parts = max(1, int(np.ceil(total / win)))
    for k in range(parts):
        idx = [i for i, r in enumerate(rows) if t <= r["start"] < t + win + 30]
        t += win
        if len(idx) < 3:
            continue
        if job is not None:
            job.update(stage="ai", current=f"{k + 1}/{parts}")
        lines = "\n".join(f"[{i}] ({rows[i]['start']:.0f}s-{rows[i]['end']:.0f}s) {rows[i]['text']}" for i in idx)
        want = max(1, min(3, round(n * len(idx) / max(1, len(rows))) + 1))
        msg = [{"role": "system", "content": (
            "You are a senior short-form video editor (TikTok, Reels, Shorts). From a transcript with line numbers and "
            "times, choose the most engaging self-contained moments: a strong hook, emotion, humour, surprise, a useful "
            "tip or a key insight that makes sense without context. Each moment must start and end on whole lines and "
            f"last {int(min_len)}-{int(max_len)} seconds. Reply with JSON only: "
            '[{"first": <line>, "last": <line>, "title": "<catchy title, max 8 words, transcript language>", '
            '"why": "<short reason>"}]')},
            {"role": "user", "content": f"Transcript:\n{lines}\n\nChoose up to {want} moments."}]
        inp = tok.apply_chat_template(msg, add_generation_prompt=True, return_tensors="pt", return_dict=True).to(model.device)
        import torch
        import dubfit as DF2
        with DF2._llm["lock"], torch.no_grad():  # one generation at a time on the shared model
            out = model.generate(**inp, max_new_tokens=400, do_sample=False)
        txt = tok.decode(out[0][inp["input_ids"].shape[1]:], skip_special_tokens=True)
        m = re.search(r"\[.*\]", txt, re.S)
        try:
            arr = json.loads(m.group(0)) if m else []
        except ValueError:
            arr = []
        for p in arr if isinstance(arr, list) else []:
            try:
                i, j = int(p.get("first")), int(p.get("last"))
            except (TypeError, ValueError):
                continue
            if 0 <= i <= j < len(rows):
                picks.append({"i": i, "j": j, "title": str(p.get("title") or "")[:80], "why": str(p.get("why") or "")[:160]})
    return picks


def _llm():
    import dubfit as DF
    return DF.llm()


def _fit(i: int, j: int, rows: list[dict[str, Any]], min_len: float, max_len: float) -> tuple[int, int]:
    """Grow/shrink a proposed window on sentence boundaries until it lasts min_len..max_len."""
    while rows[j]["end"] - rows[i]["start"] > max_len and j > i:
        j -= 1
    while rows[j]["end"] - rows[i]["start"] < min_len:
        if j + 1 < len(rows) and rows[j + 1]["end"] - rows[i]["start"] <= max_len:
            j += 1
        elif i > 0 and rows[j]["end"] - rows[i - 1]["start"] <= max_len:
            i -= 1
        else:
            break
    return i, j


def choose(rows: list[dict[str, Any]], cands: list[dict[str, Any]], picks: list[dict[str, Any]], n: int,
           min_len: float, max_len: float) -> list[dict[str, Any]]:
    """Best non-overlapping windows; an AI proposal adds weight to the windows it covers."""
    by_ij = {(c["i"], c["j"]): c for c in cands}
    for p in picks:
        i, j = _fit(p["i"], p["j"], rows, min_len, max_len)
        c = by_ij.get((i, j))
        if c is None and rows[j]["end"] - rows[i]["start"] >= min_len * 0.8:
            c = {"i": i, "j": j, "start": rows[i]["start"], "end": rows[j]["end"], "score": 0.0, "parts": {}}
            cands.append(c)
            by_ij[(i, j)] = c
        if c is not None:
            c["score"] += 1.5
            c["ai"] = True
            c.setdefault("title", p["title"])
            c.setdefault("why", p["why"])
    chosen: list[dict[str, Any]] = []
    for c in sorted(cands, key=lambda c: -c["score"]):
        if any(c["start"] < o["end"] + 2 and o["start"] < c["end"] + 2 for o in chosen):
            continue
        chosen.append(c)
        if len(chosen) >= n:
            break
    return sorted(chosen, key=lambda c: c["start"])


def titles(chosen: list[dict[str, Any]], rows: list[dict[str, Any]], lang: str) -> None:
    """A short title for windows the AI did not name: the model writes one, else the first words."""
    import dubfit as DF
    for c in chosen:
        if c.get("title"):
            continue
        text = " ".join(rows[k]["text"] for k in range(c["i"], c["j"] + 1))
        title = ""
        if lang not in DF.NO_LLM:
            try:
                tok, model = _llm()
                import torch
                msg = [{"role": "system", "content": "Write a catchy title (max 7 words) for a short video clip of this "
                        "transcript, in the transcript's language. Reply with the title only."},
                       {"role": "user", "content": text[:2000]}]
                inp = tok.apply_chat_template(msg, add_generation_prompt=True, return_tensors="pt", return_dict=True).to(model.device)
                with DF._llm["lock"], torch.no_grad():
                    out = model.generate(**inp, max_new_tokens=30, do_sample=False)
                title = tok.decode(out[0][inp["input_ids"].shape[1]:], skip_special_tokens=True).strip().strip('"“”')
            except Exception:
                title = ""
        if not title:
            first = rows[c["i"]]["text"]
            title = first if len(first) <= 50 else first[:48].rsplit(" ", 1)[0] + "…"
        c["title"] = title.split("\n")[0][:80]
