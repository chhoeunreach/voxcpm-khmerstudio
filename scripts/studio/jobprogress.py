"""Real progress for long steps (AI answers, translation) without passing callbacks through every function.

A job opens a span:   with progress_span(job, 0.15, 0.45, "🤖 Writing the script"): ...
and the code inside reports how far it is:   report(0.4, "✍ writing · 410 tokens")
which sets job["progress"] (0.15 → 0.45) and job["detail"]. Spans nest: a span opened without a job maps
into the span around it, so a function can split its own work into parts. Outside any span, report() does
nothing. A job with job["cancel"] set makes report() raise RuntimeError("cancelled").
"""
from __future__ import annotations

import contextlib
import contextvars
from typing import Any, Callable

_CURRENT: contextvars.ContextVar = contextvars.ContextVar("job_progress", default=None)


def current() -> Callable[..., None] | None:
    return _CURRENT.get()


def report(frac: float, detail: str = "", finished: bool = False) -> None:
    fn = _CURRENT.get()
    if fn is not None:
        fn(frac, detail, finished)


@contextlib.contextmanager
def progress_span(job: dict[str, Any] | None, lo: float, hi: float, label: str = "", calls: int = 1):
    """Map 0..1 reports inside this block to lo..hi of the job (or of the span around it when job is None).
    `calls`: how many separate pieces of work (each ending with finished=True) share the range."""
    parent = _CURRENT.get()
    if job is None and parent is None:
        yield
        return
    state = {"done": 0}

    def fn(frac: float, detail: str = "", finished: bool = False) -> None:
        part = min(calls, state["done"] + max(0.0, min(1.0, frac))) / max(1, calls)
        value = lo + (hi - lo) * part
        text = f"{label} · {detail}" if label and detail else (label or detail)
        if finished:
            state["done"] += 1
        if job is not None:
            if job.get("cancel"):
                raise RuntimeError("cancelled")
            job["progress"] = round(max(float(job.get("progress") or 0), value), 3)  # never goes backwards
            job["detail"] = text
        else:
            parent(value, text, False)

    token = _CURRENT.set(fn)
    try:
        yield
    finally:
        _CURRENT.reset(token)
        if job is not None:
            job["detail"] = ""
        else:  # an inner part is over: the bar reaches its end and the line shows the outer step again
            try:
                parent(hi, "", False)
            except RuntimeError:
                pass  # cancelled: the exception already on its way says so
