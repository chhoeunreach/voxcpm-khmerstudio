"""Khmer is written without spaces, and Word and PowerPoint cut it anywhere at a line end. A zero-width space between
words (the normal practice in Khmer typing) lets them break only where a word ends."""

from __future__ import annotations

import re
import sys
from functools import lru_cache
from pathlib import Path

_RUN = re.compile(r"[ក-៓៝]{4,}")


@lru_cache(maxsize=1)
def _segmenter():
    scripts = str(Path(__file__).resolve().parents[1] / "scripts")
    if scripts not in sys.path:
        sys.path.append(scripts)
    try:
        import khdict
        khdict.segment("សួស្តី")
        return khdict.segment
    except Exception:  # dictionary not available: text is still correct, only the line breaks are worse
        return None


def khmer_breaks(text: str) -> str:
    seg = _segmenter()
    if not text or seg is None:
        return text

    def split(m: re.Match) -> str:
        words = [t["w"] for t in seg(m.group(0))]
        return "​".join(words) if "".join(words) == m.group(0) else m.group(0)

    return _RUN.sub(split, text.replace("​", ""))
