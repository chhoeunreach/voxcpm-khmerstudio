"""Video translation helpers: language list, spoken-language detection, sentence grouping,
offline machine translation (Meta NLLB-200) and voice / background separation (HDemucs).

Everything runs locally on the GPU; models are downloaded once from Hugging Face / PyTorch.
"""
from __future__ import annotations

import re
import subprocess
import threading
from pathlib import Path
from typing import Any

import numpy as np

from jobprogress import progress_span, report as _report

# code -> Khmer label, NLLB-200 code. Codes are Whisper's language codes.
LANGS: dict[str, dict[str, str]] = {
    "km": {"label": "ខ្មែរ", "nllb": "khm_Khmr"},
    "en": {"label": "អង់គ្លេស (English)", "nllb": "eng_Latn"},
    "zh": {"label": "ចិន (中文)", "nllb": "zho_Hans"},
    "th": {"label": "ថៃ (ไทย)", "nllb": "tha_Thai"},
    "vi": {"label": "វៀតណាម (Tiếng Việt)", "nllb": "vie_Latn"},
    "ko": {"label": "កូរ៉េ (한국어)", "nllb": "kor_Hang"},
    "ja": {"label": "ជប៉ុន (日本語)", "nllb": "jpn_Jpan"},
    "lo": {"label": "ឡាវ (ລາວ)", "nllb": "lao_Laoo"},
    "my": {"label": "មីយ៉ាន់ម៉ា (မြန်မာ)", "nllb": "mya_Mymr"},
    "id": {"label": "ឥណ្ឌូនេស៊ី (Indonesia)", "nllb": "ind_Latn"},
    "ms": {"label": "ម៉ាឡេស៊ី (Melayu)", "nllb": "zsm_Latn"},
    "tl": {"label": "ហ្វីលីពីន (Tagalog)", "nllb": "tgl_Latn"},
    "hi": {"label": "ឥណ្ឌា (हिन्दी)", "nllb": "hin_Deva"},
    "fr": {"label": "បារាំង (Français)", "nllb": "fra_Latn"},
    "es": {"label": "អេស្ប៉ាញ (Español)", "nllb": "spa_Latn"},
    "de": {"label": "អាល្លឺម៉ង់ (Deutsch)", "nllb": "deu_Latn"},
    "pt": {"label": "ព័រទុយហ្គាល់ (Português)", "nllb": "por_Latn"},
    "it": {"label": "អ៊ីតាលី (Italiano)", "nllb": "ita_Latn"},
    "ru": {"label": "រុស្ស៊ី (Русский)", "nllb": "rus_Cyrl"},
    "ar": {"label": "អារ៉ាប់ (العربية)", "nllb": "arb_Arab"},
}
NLLB_MODELS = {"600M": "facebook/nllb-200-distilled-600M", "1.3B": "facebook/nllb-200-distilled-1.3B",
               "3.3B": "facebook/nllb-200-3.3B"}  # 3.3B: best quality, ~17 GB download on first use
_mt: dict[str, Any] = {}
_mt_lock = threading.Lock()
_END = re.compile(r"[.!?។៕…?!。！？]['\")\]]*$")
_CJK = re.compile(r"[぀-ヿ㐀-鿿가-힯]")


# ------------------------------------------------------------------ language detection
def detect_language(asr: Any, audio: np.ndarray, sr: int = 16000) -> str | None:
    """Spoken language of the first ~30 s of speech, using Whisper's own detector."""
    model = getattr(asr, "model", None)
    if model is None or not hasattr(model, "detect_language"):
        return None
    import torch
    clip = audio[: sr * 30]
    feats = asr.feature_extractor(clip, sampling_rate=sr, return_tensors="pt").input_features
    feats = feats.to(model.device, dtype=model.dtype)
    with torch.no_grad():
        ids = model.detect_language(feats)
    tok = asr.tokenizer.decode(ids[0]) if hasattr(ids, "__len__") else ""
    m = re.search(r"<\|([a-z]{2,3})\|>", tok)
    return m.group(1) if m else None


def guess_language(texts: list[str]) -> str:
    """Script-based guess for subtitle text (used when translating an existing track)."""
    s = " ".join(texts)[:4000]
    counts = {
        "km": len(re.findall(r"[ក-៿]", s)), "th": len(re.findall(r"[฀-๿]", s)),
        "lo": len(re.findall(r"[຀-໿]", s)), "ko": len(re.findall(r"[가-힯]", s)),
        "ja": len(re.findall(r"[぀-ヿ]", s)) * 3, "zh": len(re.findall(r"[一-鿿]", s)),
        "ru": len(re.findall(r"[Ѐ-ӿ]", s)), "ar": len(re.findall(r"[؀-ۿ]", s)),
        "my": len(re.findall(r"[က-႟]", s)), "hi": len(re.findall(r"[ऀ-ॿ]", s)),
        "vi": len(re.findall(r"[ạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹđ]", s.lower())) * 4,
    }
    best = max(counts, key=counts.get)
    return best if counts[best] > 3 else "en"


# ------------------------------------------------------------------ sentences
def group_sentences(regions: list[tuple[float, float]], texts: list[str], max_len: float = 16.0,
                    max_gap: float = 1.2, speakers: list[int] | None = None) -> list[dict[str, Any]]:
    """Join speech regions that continue one sentence (no final punctuation, short pause, same speaker).

    Translating whole sentences reads much better than translating 3-second fragments.
    """
    rows: list[dict[str, Any]] = []
    for i, ((a, b), t) in enumerate(zip(regions, texts)):
        spk = speakers[i] if speakers else None
        t = re.sub(r"\s+", " ", (t or "").strip())
        t = re.sub(r"(.)\1{5,}", r"\1", t)  # Whisper runaway repeats
        if not t:
            continue
        last = rows[-1] if rows else None
        if (last and not _END.search(last["text"]) and a - last["end"] <= max_gap
                and b - last["start"] <= max_len and last.get("speaker") == spk):
            sep = "" if _CJK.search(last["text"][-1:] + t[:1]) else " "
            last["text"] = f"{last['text']}{sep}{t}"
            last["end"] = round(b, 3)
        else:
            rows.append({"start": round(a, 3), "end": round(b, 3), "text": t})
            if spk is not None:
                rows[-1]["speaker"] = spk
    return rows


# ------------------------------------------------------------------ translation (NLLB-200)
def _load_mt(size: str):
    name = NLLB_MODELS.get(size, NLLB_MODELS["1.3B"])
    if name not in _mt:
        import torch
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
        _mt.clear()
        dev = "cuda" if torch.cuda.is_available() else "cpu"
        tok = AutoTokenizer.from_pretrained(name)
        model = AutoModelForSeq2SeqLM.from_pretrained(
            name, dtype=torch.float16 if dev == "cuda" else torch.float32).to(dev).eval()
        _mt[name] = (tok, model, dev)
    return _mt[name]


_KH = re.compile(r"[ក-៿]")
_SENT = re.compile(r"(?<=[.!?។៕])\s+|(?<=[。！？])")


def _tidy(text: str, tgt: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if tgt == "km":
        # NLLB puts Latin-style spaces before Khmer punctuation
        text = re.sub(r"\s+([។៕៖,!?])", r"\1", text)
        # ...and sometimes a space between every word; written Khmer only spaces between phrases
        toks = text.split(" ")
        kh = [t for t in toks if _KH.search(t)]
        if len(kh) >= 4 and sum(len(t) for t in kh) / len(kh) < 6:
            text = re.sub(r"(?<=[ក-៿]) (?=[ក-៿])", "", text)
    elif tgt in ("zh", "ja"):
        # full-width punctuation (not inside numbers such as 3.5 or 1,000)
        text = re.sub(r"(?<!\d)\s*,\s*|\s*,\s*(?!\d)", "，", text)
        text = re.sub(r"(?<!\d)\.(?!\d)\s*", "。", text)
        text = text.replace("?", "？").replace("!", "！")
        text = re.sub(r"(?<=[　-鿿＀-￯]) (?=[　-鿿＀-￯])", "", text)
    return text


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT.split(text.strip()) if s and s.strip()]


def translate(texts: list[str], src: str, tgt: str, size: str = "1.3B", job: dict[str, Any] | None = None,
              batch: int = 12) -> list[str]:
    """Translate a list of sentences; empty entries stay empty. src/tgt are LANGS codes."""
    if src == tgt:
        return list(texts)
    if src not in LANGS or tgt not in LANGS:
        raise ValueError(f"Unsupported language: {src} -> {tgt}")
    import torch
    # NLLB is trained on single sentences: translate each sentence, then join them back per row
    flat: list[str] = []
    owner: list[int] = []
    for i, t in enumerate(texts):
        for s in sentences(t or ""):
            flat.append(s)
            owner.append(i)
    done = _translate_flat(flat, src, tgt, size, job, batch)
    glue = "" if tgt in ("zh", "ja") else " "
    out = [""] * len(texts)
    for i, s in zip(owner, done):
        out[i] = f"{out[i]}{glue}{s}" if out[i] else s
    return out


def _translate_flat(texts: list[str], src: str, tgt: str, size: str, job: dict[str, Any] | None,
                    batch: int) -> list[str]:
    import torch
    out = [""] * len(texts)
    todo = [(i, t.strip()) for i, t in enumerate(texts) if t and t.strip()]
    with _mt_lock:
        tok, model, dev = _load_mt(size)
        tok.src_lang = LANGS[src]["nllb"]
        bos = tok.convert_tokens_to_ids(LANGS[tgt]["nllb"])
        # longest first: fewer padding tokens per batch
        todo.sort(key=lambda x: -len(x[1]))
        for k in range(0, len(todo), batch):
            if job is not None and job.get("cancel"):
                break
            part = todo[k:k + batch]
            enc = tok([t for _, t in part], return_tensors="pt", padding=True, truncation=True, max_length=400).to(dev)
            with torch.no_grad():
                gen = model.generate(**enc, forced_bos_token_id=bos, num_beams=4,
                                     max_new_tokens=int(enc["input_ids"].shape[1] * 2.2) + 16)
            for (i, _), t in zip(part, tok.batch_decode(gen, skip_special_tokens=True)):
                out[i] = _tidy(t, tgt)
            if job is not None:
                job["mt_done"] = job.get("mt_done", 0) + len(part)
            done = min(len(todo), k + len(part))
            _report(done / len(todo), f"{done}/{len(todo)} sentences")
    return out


_STOP = set("a an the of to in on at for and or but is are was were be been it its this that these those with as by "
             "from your you we they he she i my our their his her them us will can do does did not no so if then "
             "than there here into about up out very just also more most".split())


def _content_words(text: str) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if w in _STOP:
            continue
        for suf in ("ing", "ed", "es", "s", "ly"):
            if len(w) > len(suf) + 3 and w.endswith(suf):
                w = w[: -len(suf)]
                break
        out.append(w)
    return out


def similarity(a: str, b: str) -> float:
    """Content-word F1 between two English sentences (0..1)."""
    wa, wb = _content_words(a), _content_words(b)
    if not wa or not wb:
        return 1.0 if not wa and not wb else 0.0
    from collections import Counter
    ca, cb = Counter(wa), Counter(wb)
    same = sum((ca & cb).values())
    if not same:
        return 0.0
    p, r = same / len(wb), same / len(wa)
    return 2 * p * r / (p + r)


def _looping(t: str) -> bool:
    return bool(re.search(r"(.{2,12}?)\1{3,}", t))


def best_sentences(sents: list[str], tgt: str = "km", size: str = "1.3B", n: int = 4,
                   job: dict[str, Any] | None = None, batch: int = 6, split: bool = True) -> list[tuple[str, float]]:
    """English sentences -> [(translation, score 0..1)]. Among several translations of each sentence, keeps the one
    whose translation back into English is closest to the source (NLLB-1.3B sometimes answers an unrelated
    sentence, loops, or writes "[Picture on page 12]")."""
    import torch
    cands: list[list[str]] = [[] for _ in sents]
    todo = [(i, t.strip()) for i, t in enumerate(sents) if t and t.strip()]
    with _mt_lock:
        tok, model, dev = _load_mt(size)
        tok.src_lang = LANGS["en"]["nllb"]
        bos = tok.convert_tokens_to_ids(LANGS[tgt]["nllb"])
        bad = [[i] for t, i in tok.get_vocab().items() if "[" in t or "]" in t]
        todo.sort(key=lambda x: -len(x[1]))
        for k in range(0, len(todo), batch):
            if job is not None and job.get("cancel"):
                break
            part = todo[k:k + batch]
            enc = tok([t for _, t in part], return_tensors="pt", padding=True).to(dev)
            mx = int(enc["input_ids"].shape[1] * 2.2) + 16
            with torch.no_grad():
                g1 = model.generate(**enc, forced_bos_token_id=bos, num_beams=n, num_return_sequences=n,
                                    repetition_penalty=1.2, bad_words_ids=bad, max_new_tokens=mx)
                g2 = model.generate(**enc, forced_bos_token_id=bos, num_beams=4, max_new_tokens=mx)
            d1, d2 = tok.batch_decode(g1, skip_special_tokens=True), tok.batch_decode(g2, skip_special_tokens=True)
            for j, (i, _) in enumerate(part):
                seen: list[str] = []
                for t in d1[j * n:(j + 1) * n] + [d2[j]]:
                    t = _tidy(t, tgt)
                    if t and t not in seen and not _looping(t) and "[" not in t:
                        seen.append(t)
                cands[i] = seen or [_tidy(d2[j], tgt)]
            if job is not None:
                job["mt_done"] = job.get("mt_done", 0) + len(part)
            done = min(len(todo), k + len(part))
            _report(0.7 * done / len(todo), f"{done}/{len(todo)} sentences")
    flat = [c for cs in cands for c in cs]
    with progress_span(None, 0.7, 1.0, "checking"):  # each translation back into English, to pick the best
        back = _translate_flat(flat, tgt, "en", size, job, 16)
    out, pos = [], 0
    for snt, cs in zip(sents, cands):
        if not cs:
            out.append(("", 1.0))
            continue
        sims = [similarity(snt, back[pos + j]) for j in range(len(cs))]
        pos += len(cs)
        j = max(range(len(cs)), key=lambda x: (sims[x], -x))
        out.append((cs[j], sims[j]))
    # still wrong: a long sentence often goes through clause by clause
    if split:
        weak = [i for i, (_, sc) in enumerate(out) if sc < 0.4 and len(_clauses(sents[i])) > 1]
        if weak:
            parts = [_clauses(sents[i]) for i in weak]
            done = best_sentences([c for ps in parts for c in ps], tgt, size, n, job, batch, split=False)
            joined, pos = [], 0
            for ps in parts:
                joined.append(" ".join(t for t, _ in done[pos:pos + len(ps)] if t))
                pos += len(ps)
            back = _translate_flat(joined, tgt, "en", size, job, 16)
            for i, jt, b in zip(weak, joined, back):
                sc = similarity(sents[i], b)
                if sc > out[i][1]:
                    out[i] = (jt, sc)
    return out


def _clauses(sent: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"(?<=[,;:])\s+|\s+(?=(?:and|but|while|which|because|so that)\s)", sent)
             if p and p.strip()]
    merged: list[str] = []
    for p in parts:  # keep very short pieces with their neighbour
        if merged and (len(p.split()) < 3 or len(merged[-1].split()) < 3):
            merged[-1] = f"{merged[-1]} {p}"
        else:
            merged.append(p)
    return merged


def _km_grams(t: str) -> list[str]:
    t = re.sub(r"[^ក-៿]", "", t)
    return [t[i:i + 3] for i in range(len(t) - 2)] or ([t] if t else [])


def _f1(ga: list[str], gb: list[str]) -> float:
    from collections import Counter
    ca, cb = Counter(ga), Counter(gb)
    same = sum((ca & cb).values())
    if not same:
        return 0.0
    p, r = same / sum(cb.values()), same / sum(ca.values())
    return 2 * p * r / (p + r)


def _skeleton(t: str) -> list[str]:
    """Consonant bigrams: names spelled differently (អង្គរវត្ត / អង់គូរ វាត) still match."""
    c = re.sub(r"[^ក-ឳ]", "", t)
    return [c[i:i + 2] for i in range(len(c) - 1)] or ([c] if c else [])


def km_similarity(a: str, b: str) -> float:
    """How close two Khmer texts are (0..1): character trigrams, or (a little less) consonant skeletons."""
    return max(_f1(_km_grams(a), _km_grams(b)), 0.85 * _f1(_skeleton(a), _skeleton(b)))


def khmer_to_english(text: str, size: str = "1.3B", extra: list[str] | None = None) -> tuple[str, float, list[str]]:
    """A short Khmer text (a topic, a title) -> (English, score, candidates). NLLB reads short phrases badly
    ("ប្រាសាទអង្គរវត្ត" -> "The priests were seated"): several readings (with and without a full stop, plus
    `extra` ones such as the LLM's) are translated back to Khmer, and the closest one wins."""
    import torch
    text = text.strip()
    cands: list[str] = list(extra or [])
    with _mt_lock:
        tok, model, dev = _load_mt(size)
        tok.src_lang = LANGS["km"]["nllb"]
        bos = tok.convert_tokens_to_ids(LANGS["en"]["nllb"])
        for src in {text, text.rstrip("។") + "។"}:
            enc = tok([src], return_tensors="pt").to(dev)
            with torch.no_grad():
                g = model.generate(**enc, forced_bos_token_id=bos, num_beams=4, num_return_sequences=3,
                                   max_new_tokens=int(enc["input_ids"].shape[1] * 2.5) + 16)
            cands += tok.batch_decode(g, skip_special_tokens=True)
    seen: list[str] = []
    for c in cands:
        c = re.sub(r"\s+", " ", c).strip()
        if c and c.lower().rstrip(".") not in [x.lower().rstrip(".") for x in seen]:
            seen.append(c)
    if not seen:
        return text, 0.0, []
    back = _translate_flat(seen, "en", "km", size, None, 16)
    sims = [km_similarity(text, b) for b in back]
    j = max(range(len(seen)), key=lambda x: (sims[x], -x))
    return seen[j], sims[j], seen


def translate_checked(texts: list[str], tgt: str = "km", size: str = "1.3B", n: int = 4,
                      job: dict[str, Any] | None = None) -> tuple[list[str], list[float]]:
    """Rows of English -> (rows in tgt, worst sentence score per row)."""
    flat, owner = [], []
    for i, t in enumerate(texts):
        for snt in sentences(t or ""):
            flat.append(snt)
            owner.append(i)
    res = best_sentences(flat, tgt, size, n, job)
    out, worst = [""] * len(texts), [1.0] * len(texts)
    for i, (t, sc) in zip(owner, res):
        out[i] = f"{out[i]} {t}" if out[i] else t
        worst[i] = min(worst[i], sc)
    return out, worst


# ------------------------------------------------------------------ voice / background separation
_sep: dict[str, Any] = {}


def separate(src: Path, vocals_out: Path, bg_out: Path, job: dict[str, Any] | None = None) -> None:
    """Split a soundtrack into voice and background (music + effects) with HDemucs (MUSDB-HQ+)."""
    import soundfile as sf
    import torch
    from torchaudio.pipelines import HDEMUCS_HIGH_MUSDB_PLUS as bundle
    from torchaudio.transforms import Fade

    sr = bundle.sample_rate
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-vn", "-ac", "2", "-ar", str(sr), "-f", "f32le", "-"],
                         capture_output=True).stdout
    wav = np.frombuffer(raw, np.float32).reshape(-1, 2).T.copy()
    if wav.shape[1] < sr:
        raise RuntimeError("No audio found")
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    if "m" not in _sep:
        _sep["m"] = bundle.get_model().to(dev).eval()
    model = _sep["m"]
    mix = torch.from_numpy(wav)
    ref = mix.mean(0)
    mean, std = float(ref.mean()), float(ref.std()) or 1.0
    mix = ((mix - mean) / std)[None]
    length = mix.shape[-1]
    segment, overlap = 10.0, 0.1
    chunk = int(sr * segment * (1 + overlap))
    ov = int(overlap * sr)
    fade = Fade(fade_in_len=0, fade_out_len=ov, fade_shape="linear")
    out = torch.zeros(1, len(model.sources), 2, length)
    start, end = 0, chunk
    while start < length - ov:
        if job is not None and job.get("cancel"):
            raise RuntimeError("cancelled")
        with torch.no_grad():
            piece = model(mix[:, :, start:end].to(dev)).cpu()
        piece = fade(piece)
        out[:, :, :, start:start + piece.shape[-1]] += piece
        if start == 0:
            fade.fade_in_len = ov
            start += chunk - ov
        else:
            start += chunk
        end += chunk
        if end >= length:
            fade.fade_out_len = 0
        if job is not None:
            job["progress"] = min(0.99, start / length)
    out = out[0] * std + mean
    names = list(model.sources)
    voc = out[names.index("vocals")]
    bg = sum(out[i] for i, n in enumerate(names) if n != "vocals")
    sf.write(str(vocals_out), voc.T.numpy(), sr)
    sf.write(str(bg_out), bg.T.numpy(), sr)


# ------------------------------------------------------------------ speakers (diarization)
SV_MODEL = "microsoft/wavlm-base-plus-sv"
_sv: dict[str, Any] = {}


def speaker_embeddings(audio: np.ndarray, regions: list[tuple[float, float]], sr: int = 16000) -> np.ndarray:
    """One L2-normalised voice fingerprint (x-vector) per speech region."""
    import torch
    from transformers import AutoFeatureExtractor, AutoModelForAudioXVector
    if "m" not in _sv:
        dev = "cuda" if torch.cuda.is_available() else "cpu"
        _sv["fe"] = AutoFeatureExtractor.from_pretrained(SV_MODEL)
        _sv["m"] = AutoModelForAudioXVector.from_pretrained(SV_MODEL).to(dev).eval()
        _sv["dev"] = dev
    fe, model, dev = _sv["fe"], _sv["m"], _sv["dev"]
    out = []
    for a, b in regions:
        x = audio[int(a * sr):int(b * sr)]
        if x.size < sr // 2:  # very short: pad by repeating, the model needs ~0.5 s
            x = np.tile(x, int(np.ceil(sr / 2 / max(1, x.size))) + 1)[: sr // 2] if x.size else np.zeros(sr // 2, np.float32)
        x = x[: sr * 12]
        inp = fe(x, sampling_rate=sr, return_tensors="pt", padding=True).to(dev)
        with torch.no_grad():
            e = model(**inp).embeddings[0].float().cpu().numpy()
        out.append(e / (np.linalg.norm(e) + 1e-9))
    return np.stack(out) if out else np.zeros((0, 512), np.float32)


def cluster_speakers(emb: np.ndarray, durs: list[float], n_speakers: int | None = None,
                     threshold: float = 0.3) -> list[int]:
    """Group regions by voice. n_speakers=None: as many as the voices differ (cosine distance threshold).

    Regions under 1 s give weak fingerprints: they are clustered without, then join the nearest speaker.
    """
    n = len(emb)
    if n == 0:
        return []
    if n == 1 or n_speakers == 1:
        return [0] * n
    from sklearn.cluster import AgglomerativeClustering
    durs_a = np.asarray(durs)
    strong = np.nonzero(durs_a >= 1.0)[0]
    if len(strong) < 2:
        strong = np.arange(n)
    k = min(n_speakers, len(strong)) if n_speakers else None
    if k == 1:
        return [0] * n
    cl = AgglomerativeClustering(n_clusters=k, distance_threshold=None if k else threshold,
                                 metric="cosine", linkage="average")
    lab_s = cl.fit_predict(emb[strong])
    cents = np.stack([emb[strong][lab_s == c].mean(0) for c in range(lab_s.max() + 1)])
    cents /= np.linalg.norm(cents, axis=1, keepdims=True) + 1e-9
    labels = np.argmax(emb @ cents.T, axis=1)
    labels[strong] = lab_s
    # number speakers in order of first appearance
    order: dict[int, int] = {}
    for lab in labels:
        order.setdefault(int(lab), len(order))
    return [order[int(lab)] for lab in labels]


def speaker_pitch(audio: np.ndarray, turns: list[tuple[float, float, int]], sr: int = 16000) -> dict[int, float]:
    """Median voice pitch (Hz) per speaker from up to ~20 s of their speech (clearly voiced frames only,
    from 75 Hz up, so background bass does not count)."""
    import librosa
    out: dict[int, float] = {}
    for s in sorted({t[2] for t in turns}):
        parts, total = [], 0.0
        for a, b, lab in turns:
            if lab == s and total < 20:
                parts.append(audio[int(a * sr):int(b * sr)])
                total += b - a
        if not parts:
            continue
        f0, voiced, prob = librosa.pyin(np.concatenate(parts)[: sr * 20], fmin=65, fmax=400, sr=sr, frame_length=2048)
        good = voiced & (prob > 0.5)
        if good.sum() < 10:
            good = voiced
        out[s] = float(np.nanmedian(f0[good])) if good.any() else 0.0
    return out


def guess_gender(f0: float) -> str | None:
    if not f0:
        return None
    return "female" if f0 >= 165 else "male"


def diarize(audio: np.ndarray, regions: list[tuple[float, float]], n_speakers: int | None = None,
            threshold: float = 0.4, win: float = 1.5, hop: float = 0.75,
            sr: int = 16000) -> list[tuple[float, float, int]]:
    """Who speaks when: speech regions -> speaker turns (start, end, speaker index).

    Voice fingerprints of short sliding windows are clustered, smoothed, and every region is cut
    where the speaker changes, so each turn holds one voice (also gives Whisper cleaner chunks).
    """
    wins: list[tuple[float, float, int]] = []  # (start, end, region index)
    for ri, (a, b) in enumerate(regions):
        t = a
        while True:
            e = min(b, t + win)
            wins.append((t, e, ri))
            if e >= b - 1e-6:
                break
            t += hop
            if b - t < hop * 0.6:
                wins[-1] = (wins[-1][0], b, ri)
                break
    if not wins:
        return []
    emb = speaker_embeddings(audio, [(w[0], w[1]) for w in wins], sr)
    labels = cluster_speakers(emb, [w[1] - w[0] for w in wins], n_speakers, threshold)
    # smoothing: a lone window that differs from both neighbours in the same region is noise
    lab = list(labels)
    for i in range(1, len(wins) - 1):
        if wins[i - 1][2] == wins[i][2] == wins[i + 1][2] and lab[i - 1] == lab[i + 1] != lab[i]:
            lab[i] = lab[i - 1]
    turns: list[list[float]] = []
    for (a, b, ri), l in zip(wins, lab):
        if turns and turns[-1][3] == ri and turns[-1][2] == l:
            turns[-1][1] = b
        else:
            if turns and turns[-1][3] == ri:
                cut = (turns[-1][1] + a) / 2 if turns[-1][1] > a else a  # middle of the overlap
                turns[-1][1] = cut
                a = cut
            turns.append([a, b, l, ri])
    # very short turns (< 0.6 s) join the neighbour in the same region
    merged: list[list[float]] = []
    for t in turns:
        if merged and merged[-1][3] == t[3] and (t[1] - t[0] < 0.6 or merged[-1][1] - merged[-1][0] < 0.6):
            keep = merged[-1] if merged[-1][1] - merged[-1][0] >= t[1] - t[0] else t
            merged[-1] = [merged[-1][0], t[1], keep[2], t[3]]
        else:
            merged.append(list(t))
    merged = [t for t in merged if t[1] - t[0] >= 0.3]  # slivers make Whisper invent words
    # second pass: a whole turn gives a steadier fingerprint than a 1.5 s window -> re-group the turns
    if len(merged) > 1 and n_speakers != 1:
        temb = speaker_embeddings(audio, [(t[0], t[1]) for t in merged], sr)
        tl = cluster_speakers(temb, [max(1.0, t[1] - t[0]) if t[1] - t[0] >= 0.8 else 0.5 for t in merged],
                              n_speakers, threshold)
        for t, l in zip(merged, tl):
            t[2] = l
    order: dict[int, int] = {}
    for t in merged:
        order.setdefault(int(t[2]), len(order))
    return [(round(t[0], 3), round(t[1], 3), order[int(t[2])]) for t in merged]
