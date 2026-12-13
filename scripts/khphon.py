"""Khmer pronunciation from Google's lexicon (resources/dict/google_km_lexicon.tsv, 69k words, CC BY 4.0).

Khmer spelling does not always say how a word sounds — Pali/Sanskrit words especially:
    កញ្ចនា  ->  k a ɲ . c a ʔ . n aa  ->  កាញ់·ចៈ·ណា   (ណា: first-series "naa", not នា "niə")
The lexicon gives the sounds; respell() writes them back in plain Khmer spelling the voice reads
unambiguously, one syllable at a time, choosing the consonant of the right series for each vowel:
first series (សំឡេងអ / អឃោសៈ: ក ច ត ណ ប៉ ម៉ ...) or second series (សំឡេងអូ / ឃោសៈ: គ ជ ទ ន ព ម ...).
"""
from __future__ import annotations

import re
import threading
from functools import lru_cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
LEX = ROOT / "resources" / "dict" / "google_km_lexicon.tsv"
_lock = threading.Lock()
_data: dict[str, Any] = {"lex": None}

COENG = "្"
SH1, SH2 = "៉", "៊"  # ៉ (to first series) · ៊ (to second series)
# onset consonant phoneme -> (first-series spelling, second-series spelling)
ONSET = {
    "k": ("ក", "គ"), "kh": ("ខ", "ឃ"), "c": ("ច", "ជ"), "ch": ("ឆ", "ឈ"), "t": ("ត", "ទ"), "th": ("ថ", "ធ"),
    "p": ("ប" + SH1, "ព"), "ph": ("ផ", "ភ"), "ɓ": ("ប", "ប" + SH2), "ɗ": ("ដ", "ឌ"),
    "ŋ": ("ង" + SH1, "ង"), "ɲ": ("ញ" + SH1, "ញ"), "n": ("ណ", "ន"), "m": ("ម" + SH1, "ម"),
    "j": ("យ" + SH1, "យ"), "r": ("រ" + SH1, "រ"), "l": ("ឡ", "ល"), "w": ("វ" + SH1, "វ"),
    "s": ("ស", "ស" + SH2), "h": ("ហ", "ហ" + SH2), "ʔ": ("អ", "អ" + SH2),
    "f": ("ហ្វ", "ហ្វ" + SH2), "g": ("ហ្គ", "ហ្គ" + SH2), "z": ("ហ្ស", "ហ្ស" + SH2),
}
# second consonant of a cluster (written as a subscript; the cluster follows the first consonant's series)
SUB = {"k": "ក", "kh": "ខ", "c": "ច", "ch": "ឆ", "t": "ត", "th": "ថ", "p": "ព", "ph": "ផ", "ɓ": "ប", "ɗ": "ដ",
       "ŋ": "ង", "ɲ": "ញ", "n": "ន", "m": "ម", "j": "យ", "r": "រ", "l": "ល", "w": "វ", "s": "ស", "h": "ហ",
       "ʔ": "អ", "f": "ហ្វ", "g": "គ", "z": "ហ្ស"}
CODA = {"k": "ក", "ŋ": "ង", "c": "ច", "ɲ": "ញ", "t": "ត", "n": "ន", "p": "ប", "m": "ម", "j": "យ", "w": "វ",
        "l": "ល", "r": "រ", "s": "ស", "h": "ស", "f": "ហ្វ"}
# vowel -> (series 1 or 2, sign for an open syllable, sign + "{C}" template for a closed one)
VOWEL = {
    "aa": (1, "ា", "ា{C}"), "ie": (2, "ា", "ា{C}"), "a": (1, "ៈ", "ា{C}់"), "ea": (2, "ៈ", "ា{C}់"),
    "oa": (2, "ៈ", "ា{C}់"), "ɑɑ": (1, "", "{C}"), "ɑ": (1, "ៈ", "{C}់"), "ɔɔ": (2, "", "{C}"),
    "ɔ": (2, "ៈ", "{C}់"), "ii": (2, "ី", "ី{C}"), "i": (2, "ិ", "ិ{C}"), "e": (1, "ិ", "ិ{C}"),
    "ee": (2, "េ", "េ{C}"), "ə": (1, "ឹ", "ឹ{C}"), "ɨ": (2, "ឹ", "ឹ{C}"), "əə": (2, "ើ", "ើ{C}"),
    "aə": (1, "ើ", "ើ{C}"), "ɨɨ": (2, "ឺ", "ឺ{C}"), "ɨə": (2, "ឿ", "ឿ{C}"), "iə": (2, "ៀ", "ៀ{C}"),
    "uə": (2, "ួ", "ួ{C}"), "u": (2, "ុ", "ុ{C}"), "o": (1, "ុ", "ុ{C}"), "uu": (2, "ូ", "ូ{C}"),
    "oo": (2, "ោ", "ោ{C}"), "ao": (1, "ោ", "ោ{C}"), "ae": (1, "ែ", "ែ{C}"), "ɛɛ": (2, "ែ", "ែ{C}"),
    "ɛə": (2, "ែ", "ែ{C}"), "ɛ": (2, "ែ", "ែ{C}់"),
}
# vowel + h written with ះ (short "h" endings)
VOWEL_H = {"a": (1, "ះ"), "ea": (2, "ះ"), "ɑ": (1, "ះ"), "o": (1, "ុះ"), "u": (2, "ុះ"), "e": (1, "េះ"),
           "i": (2, "េះ"), "ɔ": (1, "ោះ"), "uə": (2, "ោះ")}
SONORANT = {"ŋ", "ɲ", "n", "m", "j", "r", "l", "w"}
# a short vowel + j / w is written with one sign: ៃ ៅ (first series aj aw, second series ɨj ɨw)
DIPH = {("a", "j"): (1, "ៃ"), ("a", "w"): (1, "ៅ"), ("ɨ", "j"): (2, "ៃ"), ("ɨ", "w"): (2, "ៅ"),
        ("ə", "j"): (1, "ី")}  # first-series ី = əj (ស្ដី)
NEUTRAL = {"iə", "uə", "ɨə"}  # ៀ ួ ឿ sound the same in both series: use the plain letter


def norm(text: str) -> str:
    from khunicode import normalize  # one typing order for lexicon words and the text looked up
    return normalize(text).replace("្ដ", "្ត")


def load() -> dict[str, list[list[str]]]:
    if _data["lex"] is None:
        with _lock:
            if _data["lex"] is None:
                lex: dict[str, list[list[str]]] = {}
                try:
                    for line in LEX.read_text(encoding="utf-8").splitlines():
                        if not line or line.startswith("#") or "\t" not in line:
                            continue
                        w, ph = line.split("\t", 1)
                        # ្ដ and ្ត (subscript da / ta) are written both ways: look words up in one form
                        lex.setdefault(norm(w.strip()), [s.split() for s in ph.split(" . ") if s.split()])
                except OSError:
                    pass
                _data["lex"] = lex
    return _data["lex"]


def _syllable(ph: list[str]) -> str:
    vi = next((i for i, p in enumerate(ph) if p in VOWEL), None)
    if vi is None:  # no vowel: a bare consonant (rare)
        return "".join(ONSET.get(p, ("", ""))[0] for p in ph)
    onset, vowel, coda = ph[:vi], ph[vi], ph[vi + 1:]
    series, open_sign, closed = VOWEL[vowel]
    if not onset:
        onset = ["ʔ"]
    if coda and (vowel, coda[0]) in DIPH:
        series, sign = DIPH[(vowel, coda[0])]
        open_sign, closed, coda = sign, sign, []
    first = ONSET.get(onset[0], ("អ", "អ"))[series - 1]
    if vowel in NEUTRAL and first.endswith((SH1, SH2)):
        first = ONSET.get(onset[0], ("អ", "អ"))[2 - series]
    if len(onset) > 1 and series == 1 and SH1 in first:
        first = first.replace(SH1, "")  # in a cluster ប is already "p" (ប្រ), a sonorant head follows its subscript
    subs = "".join(COENG + SUB.get(p, "") for p in onset[1:] if SUB.get(p))
    # the series shifter belongs after the subscripts, before the vowel
    shift = ""
    if first.endswith((SH1, SH2)):
        first, shift = first[:-1], first[-1]
    head = first + subs + shift
    if not coda or coda == ["ʔ"]:
        return head + (open_sign if (coda or open_sign != "ៈ") else open_sign)
    c = coda[0]
    if c == "h" and vowel in VOWEL_H:
        s2, sign = VOWEL_H[vowel]
        head = ONSET.get(onset[0], ("អ", "អ"))[s2 - 1]
        sh = ""
        if head.endswith((SH1, SH2)):
            head, sh = head[:-1], head[-1]
        return head + subs + sh + sign
    if c == "ʔ":
        return head + open_sign
    return head + closed.replace("{C}", CODA.get(c, ""))


def respell(sylls: list[list[str]], sep: str = "") -> str:
    return sep.join(_syllable(s) for s in sylls)


@lru_cache(maxsize=20000)
def lookup(word: str) -> dict[str, Any] | None:
    sylls = load().get(norm(word))
    if not sylls:
        return None
    return {"word": word, "phonemes": " . ".join(" ".join(s) for s in sylls),
            "spoken": respell(sylls), "syllables": [_syllable(s) for s in sylls]}


def analyze(text: str) -> list[dict[str, Any]]:
    """Khmer words of a text with their dictionary pronunciation (longest dictionary word first)."""
    lex = load()
    out, seen = [], set()
    for run in re.findall(r"[ក-៓៝]+", norm(text)):
        i, n = 0, len(run)
        while i < n:
            hit = None
            for j in range(min(n, i + 24), i, -1):
                if run[i:j] in lex:
                    hit = run[i:j]
                    break
            if hit:
                if hit not in seen:
                    seen.add(hit)
                    out.append(lookup(hit))
                i += len(hit)
            else:
                i += 1
    return out


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    for w in sys.argv[1:] or ["កញ្ចនា", "អត្តនោ", "នាថោ", "សប្បាយ", "ធនាគារ", "ទេសនា", "ធម៌", "ព្រះពុទ្ធ", "វិទ្យាល័យ",
                               "ជាតិ", "កញ្ញា", "ប្រទេស", "កម្ពុជា", "សួស្តី", "ភាសា", "ពលរដ្ឋ", "រដ្ឋាភិបាល", "មនុស្ស",
                               "សាសនា", "ចេតនា", "វេទនា", "ឧបាសក", "សុខភាព", "ព្រះអាទិត្យ", "ផ្កាឈូក"]:
        r = lookup(w)
        print(w, "→", "·".join(r["syllables"]) if r else "?", " ", r["phonemes"] if r else "")
