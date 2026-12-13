"""Khmer Unicode normalisation: the same word always stored in the same order of characters.

Text typed with different keyboards, or pasted from Word/PowerPoint/legacy fonts, often has the
right look but the wrong code order (vowel typed before the subscript, ្រ typed before another
subscript, េ + ា instead of ោ, a mark typed twice, invisible characters). The voice, the
dictionary and the spell-checker then see a different "word". normalize() puts every syllable in
the standard order:

    base [robat ៌] [subscripts ្X …, ្រ last] [register shifter ៉/៊] [vowel] [signs ំ ះ ់ …]

The result looks the same on screen and is safe to show in captions.
"""
from __future__ import annotations

import re

COENG = "្"
RO = "រ"
ROBAT = "៌"
SHIFTERS = "៉៊"
INVISIBLE = re.compile("[​﻿­឴឵]")
# deprecated letters and their standard spelling
DEPRECATED = {"ឣ": "អ", "ឤ": "អា", "៘": "។ល។"}
# two vowel signs typed one after the other for one combined vowel
VOWEL_PAIRS = {("េ", "ា"): "ោ", ("េ", "ី"): "ើ", ("េ", "ិ"): "ើ"}


def _is_cons(ch: str) -> bool:
    return "ក" <= ch <= "អ"


def _is_base(ch: str) -> bool:
    return "ក" <= ch <= "ឳ"


def _is_vowel(ch: str) -> bool:
    return "ា" <= ch <= "ៅ"


def _is_sign(ch: str) -> bool:  # marks after the vowel
    return ch in "ំះៈ់៍៎៏័៑៓៝"


def _is_mark(ch: str) -> bool:
    return "ា" <= ch <= "៓" or ch == "៝"


def _cluster(base: str, marks: list[str]) -> str:
    items: list[tuple[int, str]] = []
    i = 0
    while i < len(marks):
        ch = marks[i]
        if ch == COENG and i + 1 < len(marks) and _is_cons(marks[i + 1]):
            items.append((3 if marks[i + 1] == RO else 2, COENG + marks[i + 1]))
            i += 2
            continue
        if ch == ROBAT:
            items.append((1, ch))
        elif ch in SHIFTERS:
            items.append((4, ch))
        elif _is_vowel(ch):
            items.append((5, ch))
        else:  # signs, a stray coeng
            items.append((6, ch))
        i += 1
    items.sort(key=lambda x: x[0])  # stable: the order within one kind is kept
    out: list[str] = []
    for _, s in items:
        if out and out[-1] == s:  # the same mark typed twice
            continue
        out.append(s)
    vowels = [s for s in out if _is_vowel(s)]
    if len(vowels) == 2 and tuple(vowels) in VOWEL_PAIRS:
        k = out.index(vowels[0])
        out[k] = VOWEL_PAIRS[tuple(vowels)]
        out.remove(vowels[1])
    return base + "".join(out)


def normalize(text: str) -> str:
    """Khmer text in standard character order (non-Khmer text is left as it is)."""
    if not text or not re.search("[ក-៿]", text):
        return text
    text = re.sub(COENG + "{2,}", COENG, INVISIBLE.sub("", text))
    for a, b in DEPRECATED.items():
        text = text.replace(a, b)
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if _is_base(ch):
            j = i + 1
            marks: list[str] = []
            while j < n and (_is_mark(text[j]) or (text[j - 1] == COENG and _is_cons(text[j]))):
                marks.append(text[j])
                j += 1
            out.append(_cluster(ch, marks) if marks else ch)
            i = j
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def changes(text: str) -> int:
    """How many syllables normalize() would change (0 = already standard)."""
    fixed = normalize(text)
    if fixed == text:
        return 0
    a = re.findall("[ក-៿]+", text)
    b = re.findall("[ក-៿]+", fixed)
    return max(1, sum(x != y for x, y in zip(a, b)) + abs(len(a) - len(b)))


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    for bad, good in [
        ("ក្រ្តី", "ក្ត្រី"),  # ្រ typed before ្ត
        ("សី្ត", "ស្តី"),  # vowel typed before the subscript
        ("កេា", "កោ"),  # េ + ា
        ("មេីល", "មើល"),  # េ + ី
        ("កាា", "កា"),  # double vowel
        ("បិ៉", "ប៉ិ"),  # vowel before shifter
        ("ឣក", "អក"), ("សួ​ស្តី", "សួស្តី"),
    ]:
        got = normalize(bad)
        print("✓" if got == good else "✗", repr(bad), "→", got, "" if got == good else f"(want {good})")
