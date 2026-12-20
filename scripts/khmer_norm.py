"""Native Khmer speech normalization for the AI voice.

Two jobs, both only for what the *voice reads* (captions and subtitles keep the written text):

1. International / loan words — Latin names and phrases (Facebook, WiFi, AI, online, ...) are
   read with Khmer sounds instead of English ones. A curated library in
   ``resources/foreign_words.json`` wins; an unknown Latin word is spelled with Khmer sounds
   (best effort) so the sentence never switches to an English accent. Acronyms (CEO, GDP, USB)
   are read letter by letter the Khmer way.
2. Khmer grammar / orthography — common misspellings (សំរាប់ -> សម្រាប់, អោយ -> ឱ្យ), zero-width
   characters, spaces before punctuation and repeated punctuation are cleaned before the model
   reads. Extra fixes and regex rules live in ``resources/khmer_grammar.json``.

Left alone on purpose (khprosody reads or drops them later): URLs, e-mail addresses, file names,
and a unit right after a number (5km, 10kg, 512MB).
"""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FOREIGN_PATH = ROOT / "resources" / "foreign_words.json"
GRAMMAR_PATH = ROOT / "resources" / "khmer_grammar.json"

KH = re.compile(r"[ក-៿]")
ZW = re.compile("[​‌‍﻿]")
# units that khprosody turns into Khmer words later: keep them untouched. Single letters are
# case-sensitive so "5G" is still read as 5G, while "5m" / "5kg" are left for khprosody.
_PROTECT = re.compile(
    r"(?i:(?:https?://|www\.)\S+)"
    r"|(?i:\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b)"
    r"|(?i:\b[\w-]+\.(?:wav|mp3|mp4|mov|avi|mkv|png|jpe?g|gif|webp|svg|pdf|docx?|pptx?|xlsx?|txt|json|csv|zip|rar|exe|apk)\b)"
    r"|(?i:(?<=\d)\s*(?:km|kg|cm|mm|ml|mg|GHz|MHz|GB|MB|KB|TB|kWh|kW|mAh|ha|ft|in)(?![A-Za-z]))"
    r"|(?<=\d)(?:m|g|l|W|V|A)(?![A-Za-z])"
)
_LATIN = re.compile(r"(?<![A-Za-z0-9])(?:\d+[A-Za-z][A-Za-z0-9]*|[A-Za-z][A-Za-z0-9]*)(?:['’\-][A-Za-z0-9]+)*")

# ------------------------------------------------------------------ foreign words
_FOREIGN_DEFAULT: dict[str, Any] = {"words": {}, "letters": {}, "fallback": True}
_FOREIGN_CACHE: dict[str, Any] = {"mtime": None, "words": {}, "letters": {}, "fallback": True}
_FOREIGN_LOCK = threading.Lock()

# a word in CAPITALS that is a real word, not an initialism (SALE is not S-A-L-E)
_NOT_ACRONYM = {
    "sale", "free", "new", "hot", "top", "live", "love", "good", "best", "yes", "no", "all",
    "off", "now", "win", "open", "close", "plus", "max", "pro", "buy", "sell", "shop", "news",
}


def _load_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        return json.loads(json.dumps(default))
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return json.loads(json.dumps(default))
    return data if isinstance(data, dict) else json.loads(json.dumps(default))


def _foreign() -> tuple[dict[str, str], dict[str, str], bool]:
    mtime = FOREIGN_PATH.stat().st_mtime if FOREIGN_PATH.exists() else -1
    with _FOREIGN_LOCK:
        if _FOREIGN_CACHE["mtime"] != mtime:
            data = _load_json(FOREIGN_PATH, _FOREIGN_DEFAULT)
            words = {str(k).lower(): str(v) for k, v in (data.get("words") or {}).items() if str(v).strip()}
            letters = {str(k).lower(): str(v) for k, v in (data.get("letters") or {}).items() if str(v).strip()}
            _FOREIGN_CACHE.update(mtime=mtime, words=words, letters=letters,
                                  fallback=bool(data.get("fallback", True)))
        return _FOREIGN_CACHE["words"], _FOREIGN_CACHE["letters"], _FOREIGN_CACHE["fallback"]


# Khmer-sound spelling for Latin letters, used only for words not in the library.
_VOWEL = {
    "a": "ា", "e": "េ", "i": "ិ", "o": "ោ", "u": "ុ", "y": "ី",
    "aa": "ា", "ee": "ី", "ea": "ី", "ie": "ី", "oo": "ូ", "ou": "ូ", "ow": "ៅ",
    "oa": "ោ", "oi": "យ", "oy": "យ", "ai": "ៃ", "ay": "េ", "au": "ៅ", "ew": "ូ",
    "ui": "យ", "ue": "ូ", "ei": "េ", "ey": "ី",
}
_CONSONANT = {
    "b": "ប", "c": "ក", "d": "ដ", "f": "ហ្វ", "g": "ហ្គ", "h": "ហ", "j": "ជ", "k": "ខ",
    "l": "ល", "m": "ម", "n": "ន", "p": "ព", "q": "គ", "r": "រ", "s": "ស", "t": "ត",
    "v": "វ", "w": "វ", "x": "កស", "z": "ហ្ស",
    "ch": "ឆ", "sh": "ស", "th": "ថ", "ph": "ហ្វ", "kh": "ខ", "gh": "ហ្គ", "ck": "ក",
    "ng": "ង", "nk": "ង", "qu": "គ",
}


def _translit(word: str) -> str:
    """Best-effort Latin -> Khmer-sound spelling for a word missing from the library."""
    s = word.lower()
    out: list[str] = []
    i, prev_cons = 0, False
    while i < len(s):
        two = s[i:i + 2]
        if two in _CONSONANT:
            out.append(_CONSONANT[two])
            i += 2
            prev_cons = True
            continue
        if two in _VOWEL:
            out.append(_VOWEL[two] if (out and prev_cons) else ("អ" + _VOWEL[two]))
            i += 2
            prev_cons = False
            continue
        ch = s[i]
        if ch in _VOWEL:
            out.append(_VOWEL[ch] if (out and prev_cons) else ("អ" + _VOWEL[ch]))
            i += 1
            prev_cons = False
            continue
        if ch in _CONSONANT:
            out.append(_CONSONANT[ch])
            i += 1
            prev_cons = True
            continue
        if ch.isdigit():
            out.append(ch)
            i += 1
            prev_cons = False
            continue
        if ch in " -_./":
            out.append(" ")
            i += 1
            prev_cons = False
            continue
        i += 1
    return "".join(out).strip()


def _is_acronym(token: str) -> bool:
    core = re.sub(r"[^A-Za-z]", "", token)
    return 2 <= len(core) <= 5 and core.isupper() and core.lower() not in _NOT_ACRONYM


def _read_token(token: str, words: dict[str, str], letters: dict[str, str], fallback: bool) -> str | None:
    key = token.lower()
    if key in words:
        return words[key]
    bare = re.sub(r"['’]s$", "", key)
    if bare != key and bare in words:
        return words[bare]
    letters_only = re.sub(r"\d+$", "", key)
    if letters_only != key and letters_only in words:
        return words[letters_only] + key[len(letters_only):]
    if _is_acronym(token):
        spelled = "".join(letters.get(c, "") for c in key if c.isalpha())
        if spelled:
            return spelled
    if fallback:
        got = _translit(key)
        return got or None
    return None


def _convert(segment: str, words: dict[str, str], letters: dict[str, str], fallback: bool,
             hits: list[dict[str, str]] | None) -> str:
    def sub(m: re.Match) -> str:
        spoken = _read_token(m.group(0), words, letters, fallback)
        if not spoken or spoken == m.group(0):
            return m.group(0)
        if hits is not None:
            hits.append({"written": m.group(0), "spoken": spoken, "note": "international"})
        return spoken

    return _LATIN.sub(sub, segment)


def _convert_protected(text: str, hits: list[dict[str, str]] | None) -> str:
    """Convert every Latin word in `text`, leaving URLs / e-mails / files / units untouched."""
    words, letters, fallback = _foreign()
    out: list[str] = []
    last = 0
    for m in _PROTECT.finditer(text):
        out.append(_convert(text[last:m.start()], words, letters, fallback, hits))
        out.append(m.group(0))
        last = m.end()
    out.append(_convert(text[last:], words, letters, fallback, hits))
    return "".join(out)


def read_latin(text: str, hits: list[dict[str, str]] | None = None) -> str:
    """Latin words of one segment -> the Khmer-sound spelling (no Khmer-presence guard).

    Used by langmix's "auto" mode for single-word loanwords inside Khmer text.
    """
    if not text or not _LATIN.search(text):
        return text
    return _convert_protected(text, hits)


def read_foreign(text: str, hits: list[dict[str, str]] | None = None) -> str:
    """Latin / international words -> the Khmer spelling the voice should read.

    Text without any Khmer is left alone, so English dubbing is not turned into Khmer sounds.
    """
    if not text or not _LATIN.search(text) or not KH.search(text):
        return text
    return _convert_protected(text, hits)


def latin_word_count(text: str) -> int:
    """How many Latin word tokens a segment has (langmix "auto" policy uses this)."""
    return len(_LATIN.findall(text or ""))


# ------------------------------------------------------------------ grammar / orthography
_GRAMMAR_DEFAULT: dict[str, Any] = {"fixes": [], "rules": []}
_GRAMMAR_CACHE: dict[str, Any] = {"mtime": None, "rx": None, "fixes": {}, "rules": []}
_GRAMMAR_LOCK = threading.Lock()


def _grammar() -> tuple[re.Pattern[str] | None, dict[str, str], list[tuple[re.Pattern[str], str]]]:
    mtime = GRAMMAR_PATH.stat().st_mtime if GRAMMAR_PATH.exists() else -1
    with _GRAMMAR_LOCK:
        if _GRAMMAR_CACHE["mtime"] != mtime:
            data = _load_json(GRAMMAR_PATH, _GRAMMAR_DEFAULT)
            fixes: dict[str, str] = {}
            for item in data.get("fixes") or []:
                wrong = ZW.sub("", str(item.get("wrong") or "")).strip()
                right = ZW.sub("", str(item.get("right") or "")).strip()
                if wrong and right and wrong != right:
                    fixes[wrong] = right
            rx = re.compile("|".join(re.escape(w) for w in sorted(fixes, key=len, reverse=True))) if fixes else None
            rules = []
            for item in data.get("rules") or []:
                pattern = str(item.get("pattern") or "")
                if not pattern.strip():
                    continue
                try:
                    rules.append((re.compile(pattern), str(item.get("replace") or "")))
                except re.error:
                    pass
            _GRAMMAR_CACHE.update(mtime=mtime, rx=rx, fixes=fixes, rules=rules)
        return _GRAMMAR_CACHE["rx"], _GRAMMAR_CACHE["fixes"], _GRAMMAR_CACHE["rules"]


def _outside_protected(text: str, fn) -> str:
    """Apply `fn` only to the parts that are not a URL / e-mail / file / unit."""
    out: list[str] = []
    last = 0
    for m in _PROTECT.finditer(text):
        out.append(fn(text[last:m.start()]))
        out.append(m.group(0))
        last = m.end()
    out.append(fn(text[last:]))
    return "".join(out)


def _punct(segment: str) -> str:
    # a few very safe punctuation / spacing rules (never ":" — it would break URLs;
    # never a comma between digits — it is a thousands separator)
    segment = re.sub(r"[ \t]*([,!?។៕])(?![0-9])[ \t]*", r"\1 ", segment)
    segment = re.sub(r"([,!?។៕])\1+", r"\1", segment)
    segment = re.sub(r"\.{3,}", "… ", segment)
    return re.sub(r"[ \t]{2,}", " ", segment)


def fix_grammar(text: str, hits: list[dict[str, str]] | None = None) -> str:
    """Clean written Khmer for the voice: misspellings, zero-width chars, punctuation spacing."""
    if not text:
        return text
    out = ZW.sub("", str(text))
    out = _outside_protected(out, _punct)

    rx, fixes, rules = _grammar()
    if rx is not None:
        def sub(m: re.Match) -> str:
            if hits is not None:
                hits.append({"written": m.group(0), "spoken": fixes[m.group(0)], "note": "grammar"})
            return fixes[m.group(0)]
        out = rx.sub(sub, out)
    for pattern, replace in rules:
        new = pattern.sub(replace, out)
        if new != out and hits is not None:
            hits.append({"rule": pattern.pattern, "spoken": replace, "note": "grammar"})
        out = new
    return out.strip(" \t")


def prepare(text: str, hits: list[dict[str, str]] | None = None, *, grammar: bool = True,
            foreign: bool = True, lang_mode: str | None = None) -> str:
    """Full native-speech pass used by lexicon.apply(): grammar first, then the language policy.

    lang_mode: "auto" (default — single loanwords get Khmer sounds, multi-word Latin stays
    native), "native" (Latin untouched) or "khmer" (traditional: all Latin -> Khmer sounds).
    """
    if grammar:
        text = fix_grammar(text, hits)
    if foreign:
        import langmix
        text = langmix.read_by_lang(text, lang_mode or "auto", hits)
    return text


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    samples = [
        "ថ្ងៃនេះខ្ញុំលេង Facebook និង TikTok ជាមួយ WiFi ។",
        "សំរាប់អ្នកប្រើ iPhone សូមចុច Download ហើយ Login ។",
        "យើងមានផលិតផល AI ថ្មី និងបច្ចេកវិទ្យា 5G ។",
        "អតិថិជន VIP ទទួលបានការបញ្ចុះតម្លៃ 20% ពី Google ។",
        "Hello អ្នកទាំងអស់គ្នា! នេះជាការសាកល្បង OpenAI ។",
        "This is an English sentence only, do not change it.",
    ]
    for s in samples:
        print("•", s)
        print("  →", prepare(s))
