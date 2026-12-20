"""Language-aware reading for text that mixes languages (Khmer + English + others).

VoxCPM2 reads 30 languages natively — Khmer, English, Thai, Lao, Vietnamese, Chinese, ...
— with no language tag: text in any supported language is spoken directly and the model
infers the right prosody per language. The old pipeline transliterated *every* Latin word
into Khmer sounds, so English sentences were read with a Khmer accent.

This module detects the script/language of each part of the text and applies a reading
policy per language. Three modes (body["lang_mode"] · director --lang-mode · 🌐 selector
in the voice panel):

  "auto"    Smart default. A single Latin loanword inside a Khmer sentence (Facebook, WiFi,
            CEO) is read with Khmer sounds — but greetings ("Hello", "Thanks") and a word that
            opens a sentence stay English. Otherwise loanwords get Khmer (curated resources/foreign_words.json + best-effort spelling), while a
            multi-word Latin phrase/sentence keeps its original script so the model reads it
            as English. Khmer grammar cleanup always applies; other scripts (Thai, Chinese,
            ...) are read natively. Digits become Khmer words only inside Khmer text —
            English digits stay digits and are read in English.
  "native"  Every language keeps its original script; the model reads each one natively.
  "khmer"   Traditional behaviour: all Latin words are read with Khmer sounds.

Thai (ASK_FIRST) is never read automatically: "auto" and "khmer" drop Thai runs from the voice
text (noted as "th_skipped" in hits); only "native" — chosen by the user, or by answering yes
to the Studio's question — reads Thai. analyze()["ask_first"] tells the UI to ask.

Captions and subtitles always keep the written text — only what the voice reads changes.
"""
from __future__ import annotations

import re
import sys
import unicodedata
from pathlib import Path
from typing import Callable

SCRIPTS_DIR = Path(__file__).resolve().parent

MODES = ("auto", "native", "khmer")

# Unicode block -> language code. Latin Extended (0x00C0-0x024F, 0x1E00-0x1EFF, ...) covers
# Vietnamese, French, Spanish, ... — all "la"; the policy treats every Latin script alike and
# latin_lang() only names it for display/analysis.
_RANGES: list[tuple[str, int, int]] = [
    ("km", 0x1780, 0x17FF),                      # Khmer
    ("th", 0x0E00, 0x0E7F),                       # Thai
    ("lo", 0x0E80, 0x0EFF),                       # Lao
    ("my", 0x1000, 0x109F),                       # Myanmar
    ("ar", 0x0600, 0x06FF), ("ar", 0x0750, 0x077F),
    ("he", 0x0590, 0x05FF),
    ("hi", 0x0900, 0x097F),
    ("el", 0x0370, 0x03FF),
    ("ru", 0x0400, 0x04FF),
    ("ko", 0x1100, 0x11FF), ("ko", 0x3130, 0x318F), ("ko", 0xAC00, 0xD7AF),
    ("ja", 0x3040, 0x30FF),
    ("zh", 0x3400, 0x4DBF), ("zh", 0x4E00, 0x9FFF), ("zh", 0xF900, 0xFAFF),
    ("la", 0x0041, 0x007A), ("la", 0x00C0, 0x024F), ("la", 0x1E00, 0x1EFF),
    ("la", 0x2C60, 0x2C7F), ("la", 0xA720, 0xA7FF),
]
_MAX_CP = 0x11000
_MAP: list[str | None] = [None] * _MAX_CP
for _lang, _a, _b in _RANGES:
    for _cp in range(_a, _b + 1):
        _MAP[_cp] = _lang

# Vietnamese-specific letters: strong evidence when a Latin run contains them.
_VI_CHARS = set("ăâđêôơưĂÂĐÊÔƠƯ")
_VI_CHARS |= set("ạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ")
_VI_CHARS |= {c.upper() for c in _VI_CHARS}

# Function words per Latin-script language (lightweight naming for display/analysis).
_FUNC_WORDS = {
    "en": "the of and to in is are was were be been it its this that these those for on with as at by from i you he she we they not no yes do does did have has had will would can could should my your his her our their what when where who why how all some any more most other new",
    "fr": "le la les un une des du de est es vous nous je il elle ne pas plus pour avec sans bonjour merci",
    "es": "el los las un una por para con no que si como mas este esta hola gracias",
    "vi": "cua va la khong co toi ban nay voi se da duoc cho trong khi tu ve dang bi neu thi",
    "de": "der die das und ist sind nicht mit ein eine für auf dem den des sich wir ihr",
    "pt": "nao muito os as uma para com sao obrigado ola",
    "id": "yang dan saya tidak dengan untuk itu ada ini di ke dari para",
    "tl": "ang mga hindi ako ng ito siya daw",
    "tr": "ve bir için ile degil bu o mi",
    "it": "il lo la che non una per con sono ma",
}
_FUNC_SETS = {lang: set(words.split()) for lang, words in _FUNC_WORDS.items()}
_WORD_RE = re.compile(r"[A-Za-z\u00C0-\u024F]+")


def _kn():
    import khmer_norm  # local: khmer_norm.prepare() imports langmix (lazy both ways, no cycle)
    return khmer_norm


def script_of(ch: str) -> str:
    """Script/language code of one character: 'km', 'la', 'th', ... or 'neu' (neutral)."""
    cp = ord(ch)
    lang = _MAP[cp] if cp < _MAX_CP else None
    return lang or "neu"


def latin_lang(segment: str) -> str:
    """Name a Latin-script run: 'vi' by its special letters, else best function-word match, default 'en'."""
    if _VI_CHARS & set(segment):
        return "vi"
    words = [w.lower() for w in _WORD_RE.findall(segment)]
    if not words:
        return "en"
    best, score = "en", 0
    for lang, func in _FUNC_SETS.items():
        hits = sum(1 for w in words if w in func)
        if hits > score:
            best, score = lang, hits
    return best


def runs(text: str) -> list[tuple[str, int, int]]:
    """[(lang, start, end)] runs of strong characters, in order, without overlap.

    Neutral characters (digits, spaces, punctuation) never start a run: they are absorbed
    into the span they sit inside, so the digits in "born in 1990" belong to the English run
    and the digits in "ចុច 5 ដង" belong to the Khmer run. Leading/trailing neutral characters
    stay uncovered (they are never transformed, which is exactly right).
    """
    return _script_runs(text, script_of)


def _script_runs(text: str, classify: Callable[[str], str]) -> list[tuple[str, int, int]]:
    out: list[tuple[str, int, int]] = []
    cur_lang: str | None = None
    cur_start = -1
    for i, ch in enumerate(text):
        lang = classify(ch)
        if lang == "neu":
            continue
        if cur_lang is None:
            cur_lang, cur_start = lang, i
        elif lang != cur_lang:
            out.append((cur_lang, cur_start, i))
            cur_lang, cur_start = lang, i
    if cur_lang is not None:
        out.append((cur_lang, cur_start, len(text)))
    return out


def _voice_script(ch: str) -> str:
    return script_of(ch) if ch.isalpha() else "neu"


def voice_pieces(spoken: str, min_words: int = 2) -> list[dict]:
    """Split prepared speech by script without rewriting or transliterating it.

    Interior Latin runs below the word threshold stay with a neighboring run,
    preferring Khmer when adjacent. Boundary Latin runs always stand on their own.
    """
    spoken = spoken.strip()
    if not spoken:
        return []
    spans = _script_runs(spoken, _voice_script)
    if not spans:
        return [{"lang": "km", "text": spoken}]

    pieces: list[dict] = []
    piece_start = 0
    piece_lang = "en" if spans[0][0] == "la" else spans[0][0]
    for index, (lang, start, end) in enumerate(spans[1:], 1):
        if lang == "la":
            lang = "en"
            if index < len(spans) - 1:
                segment = unicodedata.normalize("NFC", spoken[start:end])
                words = re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)*", segment)
                if len(words) < min_words:
                    next_lang = spans[index + 1][0]
                    lang = "km" if next_lang == "km" else piece_lang
        if lang != piece_lang:
            while start > piece_start and unicodedata.category(spoken[start - 1]) in ("Ps", "Pi"):
                start -= 1
            pieces.append({"lang": piece_lang, "text": spoken[piece_start:start].strip()})
            piece_start, piece_lang = start, lang
    pieces.append({"lang": piece_lang, "text": spoken[piece_start:].strip()})
    return pieces


def analyze(text: str) -> dict:
    """Language profile of a text — for the director/detect command and UI hints.

    {"chars": {"km": n, "en": n, ...}, "percent": {...}, "dominant": "km", "mixed": bool,
     "runs": [{"lang": "en", "text": "..."} (max 60)]}
    """
    text = text or ""
    seq_runs = runs(text)
    has_km = any(lang == "km" for lang, _, _ in seq_runs)
    kn = _kn() if has_km else None
    chars: dict[str, int] = {}
    scores: dict[str, int] = {}
    run_list: list[dict] = []
    for lang, s, e in seq_runs:
        seg = text[s:e]
        if lang == "neu":
            continue
        code = latin_lang(seg) if lang == "la" else lang
        count = sum(1 for ch in seg if script_of(ch) != "neu")
        chars[code] = chars.get(code, 0) + count
        # Single-word Latin loanwords inside Khmer text count toward Khmer dominance.
        if kn is not None and lang == "la" and kn.latin_word_count(seg) <= 1 and not _stays_english(text, s, seg):
            scores["km"] = scores.get("km", 0) + count
        else:
            scores[code] = scores.get(code, 0) + count
        if len(run_list) < 60:
            run_list.append({"lang": code, "text": seg.strip()[:60]})
    total = sum(chars.values()) or 1
    percent = {k: round(100 * v / total) for k, v in chars.items()}
    dominant = max(scores, key=scores.get) if scores else ""
    mixed = sum(1 for v in chars.values() if v * 20 >= total) >= 2  # a language with >=5%
    return {"chars": chars, "percent": percent, "dominant": dominant, "mixed": mixed, "runs": run_list,
            "ask_first": ask_first_langs(text)}


# ------------------------------------------------------------------ reading policy
# Languages read automatically. Everything else (Thai, Lao, Vietnamese, Korean, Japanese, ...)
# is never read automatically: "auto"/"khmer" drop it from the voice text, and the Studio asks
# the user first (yes -> "native" mode for that run).
AUTO_LANGS = ("km", "la", "zh")
ASK_FIRST = ("th", "lo", "vi", "my", "ko", "ja", "ar", "he", "hi", "el", "ru")  # for docs / UI
WORDS_PATH = SCRIPTS_DIR.parent / "resources" / "english_words.json"
_WORDS_CACHE: dict = {"mtime": None, "keep": set(), "loan": set()}


def _word_lists() -> tuple[set[str], set[str]]:
    """(keep_english, khmer_loanword) from resources/english_words.json (reloaded when edited)."""
    try:
        mtime = WORDS_PATH.stat().st_mtime
    except OSError:
        mtime = -1
    if _WORDS_CACHE["mtime"] != mtime:
        keep: set[str] = set()
        loan: set[str] = set()
        if mtime != -1:
            import json
            try:
                data = json.loads(WORDS_PATH.read_text(encoding="utf-8"))
                keep = {re.sub(r"[^a-z]", "", str(w).lower()) for w in data.get("keep_english") or []}
                loan = {re.sub(r"[^a-z0-9]", "", str(w).lower()) for w in data.get("khmer_loanword") or []}
            except (ValueError, OSError):
                pass
        _WORDS_CACHE.update(mtime=mtime, keep=keep - {""}, loan=loan - {""})
    return _WORDS_CACHE["keep"], _WORDS_CACHE["loan"]


# Greetings / interjections: always read in English, even as a single word inside Khmer.
ENGLISH_ALWAYS = set("""hello hi hey bye goodbye byebye thanks sorry please yes yeah yep yup nope wow
oops whoops oh ah hmm yay ouch congratulations congrats cheers hiya""".split())
# sentence end: Khmer/Latin end marks, a line break, or "." followed by a space ("2.0" is not one)
_SENT_BOUNDARY = re.compile(r"[។៕?!\n]|\.(?=\s|$)")
_SUB_SEP = re.compile(r"\s*[,;/、，\n]\s*(?:[-•*]\s+)?")


def _stays_english(text: str, start: int, seg: str) -> bool:
    """auto mode: should this single Latin word keep its English sound?

    1. greetings / interjections ("Hello", "Thanks", keep_english list) -> English, anywhere;
    2. known Khmer loanwords (foreign_words.json, khmer_loanword list) and acronyms
       ("Facebook", "AI", "5G") -> Khmer sounds, anywhere;
    3. any other word that opens a sentence ("Hello តើ...", "Meeting ...") -> English;
    4. a word inside a Khmer sentence -> Khmer sounds.
    """
    raw = seg.strip()
    word = re.sub(r"[^a-z]", "", raw.lower())
    keep, loan = _word_lists()
    if word in ENGLISH_ALWAYS or word in keep:
        return False if word in loan else True
    words, _letters, _fallback = _kn()._foreign()
    if word in loan or raw.lower() in words or word in words:
        return False
    if re.fullmatch(r"[A-Z0-9]{2,6}s?", raw) or re.search(r"\d", raw):
        return False
    before = text[:start]
    m = None
    for m in _SENT_BOUNDARY.finditer(before):
        pass
    head = before[m.end():] if m else before
    return not any(script_of(ch) != "neu" for ch in head)


def _lang_runs(text: str) -> list[tuple[str, int, int]]:
    """runs() with language names: Latin with Vietnamese letters -> "vi"; Han inside text that has
    Japanese kana -> "ja" (Japanese, not Chinese)."""
    rs = runs(text or "")
    has_kana = any(lang == "ja" for lang, _s, _e in rs)
    out = []
    for lang, s, e in rs:
        if lang == "la" and _VI_CHARS & set(text[s:e]):
            lang = "vi"
        elif lang == "zh" and has_kana:
            lang = "ja"
        out.append((lang, s, e))
    return out


def ask_first_langs(text: str) -> list[str]:
    """Languages in `text` that must not be read automatically (e.g. ["th"]) — the UI asks first."""
    found: list[str] = []
    for lang, _s, _e in _lang_runs(text):
        if lang not in AUTO_LANGS and lang not in found:
            found.append(lang)
    return found


def skip_ask_first(text: str, hits: list[dict] | None = None) -> str:
    """Remove runs of not-automatic languages (Thai, ...) from the voice text; noted in `hits`."""
    if not text or not ask_first_langs(text):
        return text
    out: list[str] = []
    last = 0
    for lang, s, e in _lang_runs(text):
        if lang not in AUTO_LANGS:
            out.append(text[last:s])
            out.append(" ")
            if hits is not None:
                hits.append({"written": text[s:e].strip(), "spoken": "", "note": f"{lang}_skipped"})
            last = e
    out.append(text[last:])
    return re.sub(r"[ \t]{2,}", " ", "".join(out)).strip(" \t")


def _latin_parts(text: str, s: int, e: int) -> list[tuple[int, int]]:
    """Sub-spans of a Latin run to judge one by one: a list of loanwords ("Facebook, TikTok",
    "PDF/Word", "link https://x.com") is split; a real English phrase ("Yes, I agree") is not."""
    kn = _kn()
    seg = text[s:e]
    # protected spans (URLs, e-mails, files, "5km") are found in the whole text: a unit needs its digit
    cuts = [(max(m.start(), s) - s, min(m.end(), e) - s) for m in kn._PROTECT.finditer(text)
            if m.end() > s and m.start() < e]
    protected = bool(cuts)
    cuts += [(m.start(), m.end()) for m in _SUB_SEP.finditer(seg)]
    cuts.sort()
    parts: list[tuple[int, int]] = []
    pos = 0
    for a, b in cuts:
        if a < pos:
            continue
        if seg[pos:a].strip():
            parts.append((pos, a))
        pos = b
    if seg[pos:].strip():
        parts.append((pos, len(seg)))
    if (len(parts) > 1 or protected) and all(kn.latin_word_count(seg[a:b]) <= 1 for a, b in parts):
        return parts
    return [(0, len(seg))]


def read_by_lang(text: str, mode: str = "auto", hits: list[dict] | None = None) -> str:
    """Apply the language policy of `mode` to what the voice reads (written text is untouched)."""
    mode = (mode or "auto").strip().lower()
    if mode not in MODES:
        mode = "auto"
    if not text:
        return text
    kn = _kn()
    if mode == "native":
        return text
    # Only Khmer, English and Chinese are read automatically (the user must choose "native").
    text = skip_ask_first(text, hits)
    if mode == "khmer":
        return kn.read_foreign(text, hits)
    # "auto": single-word Latin runs are loanwords -> Khmer sounds (see _stays_english); multi-word
    # runs stay in their original script so the model reads them as English. No Khmer in the
    # text at all -> leave it alone (same guard as read_foreign: English dubbing untouched).
    if not kn.KH.search(text):
        return text
    out: list[str] = []
    last = 0
    for lang, s, e in runs(text):
        if lang != "la":
            continue
        while s > last and text[s - 1].isdigit():  # "5G", "4K", "3D": the digits belong to the word
            s -= 1
        seg = text[s:e]
        for a, b in _latin_parts(text, s, e):
            part = seg[a:b]
            if kn.latin_word_count(part) == 1 and not _stays_english(text, s + a, part):
                out.append(text[last:s + a])
                out.append(kn.read_latin(part, hits))
                last = s + b
    out.append(text[last:])
    return "".join(out)


_SNEAK: object = None
_SNEAK_TRIED = False


def _speak_numbers(text: str) -> str:
    """Digits -> Khmer words, using docvideo.speak_numbers when it can be imported."""
    global _SNEAK, _SNEAK_TRIED
    if not _SNEAK_TRIED:
        _SNEAK_TRIED = True
        try:
            studio_dir = str(SCRIPTS_DIR / "studio")
            if studio_dir not in sys.path:
                sys.path.append(studio_dir)
            from docvideo import speak_numbers
            _SNEAK = speak_numbers
        except ImportError:
            _SNEAK = None
    if _SNEAK is None:
        return text
    assert _SNEAK is not None
    return _SNEAK(text)  # type: ignore[operator]


def numbers(text: str, mode: str = "auto") -> str:
    """Language-aware number reading.

    "khmer" mode reads every digit as a Khmer word (traditional). In "auto"/"native" only
    the Khmer-script runs get Khmer number words — English digits stay digits (the model
    reads them in English), Thai/Chinese digits stay too.
    """
    mode = (mode or "auto").strip().lower()
    if not text:
        return text
    if mode == "khmer":
        return _speak_numbers(text)
    out: list[str] = []
    last = 0
    for lang, s, e in runs(text):
        if lang == "km":
            out.append(text[last:s])
            out.append(_speak_numbers(text[s:e]))
            last = e
    out.append(text[last:])
    return "".join(out)