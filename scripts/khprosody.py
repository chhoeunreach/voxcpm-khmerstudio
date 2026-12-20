"""Khmer prosody front-end for the TTS: what is generated in one breath, how long the pauses are,
and how special signs are read.

Why: VoxCPM2 gives every piece of text it is given a complete sentence melody (rising start, falling end).
Cutting a sentence into short pieces (the old 45-character subtitle chunks) made the voice "end" the sentence
in the middle, again and again, with the same pause everywhere. Here:

* plan()      — the written text -> units: whole sentences; a sentence that is too long is cut only at a
                natural phrase break (a space, a comma, before ហើយ / ប៉ុន្តែ / ដើម្បី ...), never inside a word.
                Each unit knows the break after it: phrase < sentence < paragraph.
* speakable() — a unit -> the text the voice reads: ៗ repeats the word (ផ្សេងៗ -> ផ្សេង ផ្សេង), ។ល។ -> ល៉ៈ,
                ព.ស. -> ពុទ្ធសករាជ, dates, times, $ / ៛, symbols, emojis and links dropped; a mid-sentence piece
                ends with a comma (the melody continues), a sentence with a full stop, a តើ-question with "?".
* check_take()— a cheap sanity check of a generated take (speaking rate, long gaps) to retry bad takes.

Captions always keep the written text; only the voice reads the converted one.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

import numpy as np

# ------------------------------------------------------------------ reading rules
MONTHS = ["មករា", "កុម្ភៈ", "មីនា", "មេសា", "ឧសភា", "មិថុនា", "កក្កដា", "សីហា", "កញ្ញា", "តុលា", "វិច្ឆិកា", "ធ្នូ"]
ABBREV = [  # written -> read (the user's pronunciation dictionary is applied before and wins)
    (r"។\s*ល\s*។", " ល៉ៈ"), (r"៘", " ល៉ៈ"),
    (r"ព\.\s*ស\.?", "ពុទ្ធសករាជ"), (r"គ\.\s*ស\.?", "គ្រិស្តសករាជ"), (r"ម\.\s*ស\.?", "មហាសករាជ"),
    (r"ច\.\s*ស\.?", "ចុល្លសករាជ"), (r"ល\.\s*រ\.?", "លេខរៀង"), (r"គ\.\s*ម\.?", "គីឡូម៉ែត្រ"),
]
UNITS = [(r"(?i)(?<=\d)\s*km\b", " គីឡូម៉ែត្រ"), (r"(?i)(?<=\d)\s*kg\b", " គីឡូក្រាម"),
         (r"(?i)(?<=\d)\s*cm\b", " សង់ទីម៉ែត្រ"), (r"(?i)(?<=\d)\s*mm\b", " មីលីម៉ែត្រ"),
         (r"(?i)(?<=\d)\s*kWh\b", " គីឡូវ៉ាត់ម៉ោង"), (r"(?i)(?<=\d)\s*kW\b", " គីឡូវ៉ាត់"),
         (r"(?i)(?<=\d)\s*GHz\b", " ជីហឺត"), (r"(?i)(?<=\d)\s*MHz\b", " មេហ្គាហឺត"),
         (r"(?i)(?<=\d)\s*TB\b", " តេរាបៃ"), (r"(?i)(?<=\d)\s*GB\b", " ជីកាបៃ"),
         (r"(?i)(?<=\d)\s*MB\b", " មេកាបៃ"), (r"(?i)(?<=\d)\s*KB\b", " គីឡូបៃ"),
         (r"(?i)(?<=\d)\s*mAh\b", " មីលីអំពែរម៉ោង"), (r"(?i)(?<=\d)\s*ml\b", " មីលីលីត្រ"),
         (r"(?i)(?<=\d)\s*mg\b", " មីលីក្រាម"), (r"(?i)(?<=\d)\s*ha\b", " ហិកតា"),
         (r"(?i)(?<=\d)\s*ft\b", " ហ្វីត"),
         (r"(?<=\d)\s*m\b", " ម៉ែត្រ"), (r"(?<=\d)\s*g\b", " ក្រាម"), (r"(?<=\d)\s*l\b", " លីត្រ"),
         (r"(?<=\d)\s*°\s*C\b", " អង្សាសេ"), (r"(?<=\d)\s*°", " អង្សា")]
SYMBOLS = [("&", " និង "), ("+", " បូក "), ("=", " ស្មើ "), ("@", " អាត់ "), ("#", " "), ("*", " "), ("•", " "),
           ("«", ""), ("»", ""), ("“", ""), ("”", ""), ('"', ""), ("‘", ""), ("’", ""), ("_", " "), ("~", " ")]
EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿️‍⬀-⯿]")
URL = re.compile(r"(https?://|www\.)\S+")
# break BEFORE these words when a sentence is too long (bonus = how natural the break is)
CONNECTORS = {"ហើយ": .5, "ប៉ុន្តែ": .6, "តែ": .3, "ដោយសារ": .5, "ព្រោះ": .5, "ពីព្រោះ": .6, "ព្រោះតែ": .5,
              "ដើម្បី": .5, "ដូច្នេះ": .6, "ដូច្នោះ": .6, "ប្រសិនបើ": .6, "បើ": .3, "ទោះបី": .5, "ទោះជា": .5,
              "នៅពេល": .4, "ពេលដែល": .4, "ខណៈ": .4, "ក្រោយពី": .4, "មុនពេល": .4, "ព្រមទាំង": .4,
              "ក៏ដូចជា": .4, "រួចហើយ": .4, "ដែល": .15, "និង": .15, "ឬ": .15, "ក៏": .1}
QUESTION_END = re.compile(r"(មែនទេ|ឬទេ|ទេឬ|ឬអត់|ឬនៅ|ទេដឹង|ឬយ៉ាងណា|យ៉ាងម៉េច|ធ្វើម៉េច|ប៉ុន្មាន)\s*$")
END_PUNCT = "។៕?!…"
KH = re.compile(r"[ក-៿]")


def _num(n: int) -> str:
    try:
        from docvideo import khmer_number
    except ImportError:
        sys.path.insert(0, str(Path(__file__).resolve().parent / "studio"))
        from docvideo import khmer_number
    return khmer_number(n)


def _digits(s: str) -> str:
    return s.translate(str.maketrans("០១២៣៤៥៦៧៨៩", "0123456789"))


def _amount(a: str) -> str:
    """1,500.50 -> words (money is always read as words)."""
    a = a.replace(",", "")
    whole, _, frac = a.partition(".")
    out = _num(int(whole)) if whole else ""
    if frac.strip("0"):
        out += "ចុច" + "".join(_num(int(d)) for d in frac)
    return out


def expand_repeat(text: str) -> str:
    """ៗ (លេខទោ) = say the word before it twice: ផ្សេងៗ -> ផ្សេង ផ្សេង, តិចៗ -> តិច តិច."""
    if "ៗ" not in text:
        return text
    try:
        import khdict
    except ImportError:
        khdict = None

    def rep(m: re.Match) -> str:
        run = m.group(1)
        if khdict:
            toks = [t["w"] for t in khdict.segment(run) if t["w"].strip()]
            word = toks[-1] if toks else run
            # a lone 1-cluster piece ("ៗ" after an unknown word) is too short: take the unknown chunk too
            if len(toks) > 1 and len(khdict.clusters(word)) == 1 and not khdict.segment(word)[0]["known"]:
                word = toks[-2] + word
        else:
            word = run[-6:]
        return f"{run} {word}"
    return re.sub(r"([ក-៓៝]+)\s*ៗ", rep, text)


def _dates_times(text: str) -> str:
    t = _digits(text)

    def date(m: re.Match) -> str:
        d, mo, y = int(m.group(1)), int(m.group(2)), m.group(3)
        if not (1 <= d <= 31 and 1 <= mo <= 12):
            return m.group(0)
        yy = int(y) + (2000 if len(y) == 2 else 0)
        return f"ថ្ងៃទី{_num(d)} ខែ{MONTHS[mo - 1]} ឆ្នាំ{_num(yy)}"
    t = re.sub(r"(?:ថ្ងៃ\s*(?:ទី\s*)?)?(?<!\d)(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})(?!\d)", date, t)

    def clock(m: re.Match) -> str:
        h, mi = int(m.group(1)), int(m.group(2))
        if h > 24 or mi > 59:
            return m.group(0)
        return f"ម៉ោង{_num(h)}" + (f" {_num(mi)}នាទី" if mi else "")
    t = re.sub(r"(?:ម៉ោង\s*)?(?<!\d)(\d{1,2}):(\d{2})(?!\d)", clock, t)
    amt = r"(\d[\d,]*(?:\.\d+)?)"
    t = re.sub(r"\$\s*" + amt + r"|" + amt + r"\s*\$", lambda m: _amount(m.group(1) or m.group(2)) + "ដុល្លារ", t)
    t = re.sub(r"៛\s*" + amt + r"|" + amt + r"\s*៛", lambda m: _amount(m.group(1) or m.group(2)) + "រៀល", t)
    if t == _digits(text):
        return text  # nothing changed: keep the original digits (Khmer or Latin)
    return t


def normalize(text: str) -> str:
    """Spoken form of written Khmer (after the pronunciation dictionary)."""
    t = URL.sub(" ", text)
    t = EMOJI.sub(" ", t)
    for pat, rep in ABBREV:
        t = re.sub(pat, rep, t)
    t = _dates_times(t)
    for pat, rep in UNITS:
        t = re.sub(pat, rep, t)
    for a, b in SYMBOLS:
        t = t.replace(a, b)
    t = expand_repeat(t)
    t = re.sub(r"[(\[{]\s*", ", ", t)           # brackets: a short pause around them
    t = re.sub(r"\s*[)\]}]", ", ", t)
    t = re.sub(r"\s*[-–—]{1,2}\s+|\s+[-–—]{1,2}\s*", ", ", t)  # dash between phrases
    t = re.sub(r"\.{3,}|…", "… ", t)
    t = re.sub(r"\s*៖\s*", ", ", t)            # Khmer colon
    t = re.sub(r"\s*([,،、])\s*", ", ", t)
    t = re.sub(r"(,\s*){2,}", ", ", t)
    t = re.sub(r"[​﻿]", "", t)
    t = re.sub(r"[ \t]+", " ", t).strip(" ,")
    return t


def speakable(piece: str, brk: str, speak=None) -> str:
    """Text for the voice. brk = the break after this piece: 'phrase' (sentence continues), else an end."""
    # dates, times, money and units first: the general number reader (inside `speak`) would break their patterns
    t = _dates_times(piece)
    for pat, rep in UNITS:
        t = re.sub(pat, rep, t)
    t = speak(t) if speak else t
    t = normalize(t)
    if not t:
        return t
    question = t.lstrip().startswith("តើ") or bool(QUESTION_END.search(t.rstrip(END_PUNCT + " ")))
    if brk == "phrase":
        t = t.rstrip(END_PUNCT + ",.; ") + ","     # the melody goes on
    elif t[-1] not in END_PUNCT and KH.search(t):
        t = t.rstrip(",.; ") + ("?" if question else "។")
    elif question and t.endswith("។"):
        t = t[:-1] + "?"
    return t


# ------------------------------------------------------------------ units
def _break_points(s: str) -> list[tuple[int, float]]:
    """(position, bonus) where a long sentence may be cut: spaces / commas, or word ends when unspaced."""
    pts: dict[int, float] = {}
    for m in re.finditer(r"[,،៖;]\s*|\s+", s):
        pos = m.end()
        bonus = .35 if m.group().strip() else 0.0
        pts[pos] = max(pts.get(pos, 0), bonus)
    if len(pts) < 2 or max(b - a for a, b in zip([0] + sorted(pts), sorted(pts) + [len(s)])) > 60:
        try:
            import khdict
            for e in khdict.word_ends(s):
                pts.setdefault(e, -.05)  # inside an unspaced run: a little less natural than a space
        except ImportError:
            pass
    for pos in list(pts):
        rest = s[pos:]
        for w, b in CONNECTORS.items():
            if rest.startswith(w):
                pts[pos] += b
                break
    return sorted((p, b) for p, b in pts.items() if 0 < p < len(s))


def _split_long(s: str, max_chars: int) -> list[str]:
    s = s.strip()
    if len(s) <= max_chars:
        return [s]
    pts = [(p, b) for p, b in _break_points(s) if p >= 12 and len(s) - p >= 12]
    if not pts:  # no break at all: cut between syllables (never inside one)
        cl = re.findall(r"[ក-ឳ](?:្[ក-ឳ]|[឴-៑៓៝])*|.", s, re.S)
        half, acc = len(s) // 2, 0
        for i, c in enumerate(cl):
            acc += len(c)
            if acc >= half:
                return _split_long("".join(cl[:i + 1]), max_chars) + _split_long("".join(cl[i + 1:]), max_chars)
        return [s]
    n = len(s)
    # balanced pieces, nudged to natural breaks
    best = max(pts, key=lambda pb: pb[1] - abs(pb[0] - n / 2) / n * 1.6)
    return _split_long(s[:best[0]], max_chars) + _split_long(s[best[0]:], max_chars)


def plan(text: str, max_chars: int = 160) -> list[dict[str, str]]:
    """Written text -> [{text, brk}] in reading order; brk: 'phrase' | 'sentence' | 'para' | 'end'."""
    text = re.sub(r"\r\n?", "\n", str(text or "")).strip()
    if not text:
        return []
    keep = {"។ល។": "", "...": ""}
    for a, b in keep.items():
        text = re.sub(r"។\s*ល\s*។" if a == "។ល។" else re.escape(a), b, text)
    units: list[dict[str, str]] = []
    paras = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
    for pi, para in enumerate(paras):
        lines = [ln for ln in para.split("\n") if ln.strip()]
        for li, line in enumerate(lines):
            # Latin sentence boundary too: ". " before a capital / opening quote (English text).
            # Decimal points (3.14) and URLs are safe — they have no space after the dot.
            sents = [x for x in re.split(r"(?<=[។៕?!])\s*|(?<=\.)\s+(?=[A-Z\u00C0-\u017F\u1780-\u17FF\u0E00-\u0E7F\u4E00-\u9FFF\u3040-\u30FF\uAC00-\uD7AF\u0400-\u04FF\u0600-\u06FF\u0590-\u05FF\u201C\u2018\"'(])", line) if x.strip()]
            for si, sent in enumerate(sents):
                pieces = _split_long(sent, max_chars)
                for k, piece in enumerate(pieces):
                    last_s = k == len(pieces) - 1
                    brk = "phrase"
                    if last_s:
                        brk = "sentence"
                        if si == len(sents) - 1 and li == len(lines) - 1:
                            brk = "para"
                    units.append({"text": piece, "brk": brk})
    if units:
        units[-1]["brk"] = "end"
    back = {v: k for k, v in keep.items()}
    for u in units:
        for a, b in back.items():
            u["text"] = u["text"].replace(a, b)
        u["text"] = u["text"].strip()
    # glue a very short piece (a one-word sentence such as "បាទ។") to the next one in the same paragraph
    out: list[dict[str, str]] = []
    for u in units:
        if out and len(out[-1]["text"]) < 8 and out[-1]["brk"] == "sentence" and len(out[-1]["text"]) + len(u["text"]) < max_chars:
            out[-1] = {"text": f"{out[-1]['text']} {u['text']}", "brk": u["brk"]}
        else:
            out.append(u)
    return out


def pause_after(brk: str, pause_ms: int) -> int:
    return {"phrase": max(60, int(pause_ms * 0.4)), "sentence": pause_ms, "para": int(pause_ms * 1.9)}.get(brk, 0)


# ------------------------------------------------------------------ take check
def syllables(spoken: str) -> float:
    """Rough number of spoken syllables (Khmer consonant clusters + Latin vowel groups)."""
    kh = len(re.findall(r"(?<!្)[ក-ឳ]", spoken)) - 0.6 * len(re.findall(r"[់-៍]|្[ក-អ](?![ា-ៅ])", spoken))
    lat = len(re.findall(r"[aeiouyAEIOUY]+", spoken))
    return max(1.0, kh * 0.62 + lat)


def check_take(wav: np.ndarray, sr: int, spoken: str) -> dict[str, Any]:
    """Speaking rate and gaps of one generated take. ok=False for takes that skipped or dragged words."""
    if wav.size == 0:
        return {"ok": False, "why": "empty", "rate": 0.0, "gap": 0.0}
    hop = int(sr * 0.02)
    frames = wav[: len(wav) // hop * hop].reshape(-1, hop)
    rms = np.sqrt((frames ** 2).mean(axis=1) + 1e-12)
    voiced = rms > max(0.01, float(np.percentile(rms, 95)) * 0.08)
    speech = voiced.sum() * 0.02
    gap, run = 0, 0
    for v in voiced:
        run = 0 if v else run + 1
        gap = max(gap, run)
    gap_s = gap * 0.02
    syl = syllables(spoken)
    rate = syl / max(0.2, speech)
    why = ""
    if rate > 7.5:
        why = "fast"      # words skipped / swallowed
    elif rate < 1.6 and syl >= 4:
        why = "slow"      # dragging, babbling, long noises
    elif gap_s > 1.3:
        why = "gap"       # a long silence inside the take
    return {"ok": not why, "why": why, "rate": round(rate, 2), "gap": round(gap_s, 2), "speech": round(speech, 2)}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    samples = [
        "អត្តាហិ អត្តនោនាថោ។ ខ្លួនជាទីពឹងនៃខ្លួន។",
        "តើអ្នកសុខសប្បាយទេ",
        "ក្មេងៗលេងនៅទីលានផ្សេងៗ។ គាត់ដើរយឺតៗ។",
        "ប្រជុំនៅថ្ងៃ ១០/១២/២០២៦ ម៉ោង ៧:៣០ តម្លៃ $15 ឬ ៦០០០០៛ (រួមទាំងពន្ធ) ។ល។ 🎉 https://x.com",
        "ក្នុង ព.ស. ២៥៦៩ ត្រូវនឹង គ.ស. ២០២៥",
        "ប្រាសាទអង្គរវត្តត្រូវបានសាងសង់ឡើងនៅដើមសតវត្សរ៍ទីដប់ពីរ ក្នុងរជ្ជកាលព្រះបាទសូរ្យវរ្ម័នទីពីរ ដើម្បីឧទ្ទិសដល់ព្រះវិស្ណុ ហើយក្រោយមកត្រូវបានប្រែក្លាយជាវត្តព្រះពុទ្ធសាសនា ដែលនៅតែមានព្រះសង្ឃគង់នៅរហូតដល់សព្វថ្ងៃ។",
        "ការអប់រំគឺជាគ្រឹះនៃការអភិវឌ្ឍប្រទេសជាតិដោយសារតែវាផ្តល់ចំណេះដឹងនិងជំនាញដល់យុវជនដើម្បីចូលរួមកសាងសង្គមឱ្យរីកចម្រើនប្រកបដោយចីរភាព។",
        "សួស្តី។\n\nថ្ងៃនេះយើងនឹងរៀនពីរបៀបធ្វើម្ហូបខ្មែរ។",
    ]
    for s in samples:
        print("•", s)
        for u in plan(s, 90):
            print(f"   [{u['brk']:8}] {u['text']}  →  {speakable(u['text'], u['brk'])}")
