"""Better dubbing: keep the feeling of the original voice, and make the new sentence fit its time.

* emotions(): every original sentence -> calm / neutral / happy / excited / angry / sad, from a model that
  measures how aroused (energetic) and how positive the voice sounds.
  The label becomes a VoxCPM2 style phrase ("cheerful, smiling tone", ...).
* The fitting itself happens in server.run_dub: when the AI voice is longer than the time available,
  a shorter translation is chosen among the translator's alternatives (translate.alternatives) and/or
  the voice is asked to speak a little faster - instead of squeezing the audio to 1.6x.
"""
from __future__ import annotations

from typing import Any

import numpy as np

# arousal / dominance / valence from real (podcast) speech; works across languages because it listens to the
# voice, not the words. Rules below were tuned on RAVDESS: angry 82 %, happy 64 %, calm/neutral 96 %, sad weak.
EMO_MODEL = "audeering/wav2vec2-large-robust-12-ft-emotion-msp-dim"
_emo: dict[str, Any] = {}

EMO_STYLE = {
    "happy": "cheerful, smiling, warm and upbeat tone",
    "excited": "excited, energetic, lively and enthusiastic tone",
    "angry": "angry, tense, forceful and sharp tone",
    "sad": "sad, soft, low and slower tone",
    "calm": "calm, relaxed, gentle and steady tone",
    "neutral": "",
}
EMO_KM = {"happy": "😊 សប្បាយ", "excited": "🤩 រំភើប", "angry": "😠 ខឹង", "sad": "😢 ក្រៀមក្រំ",
          "calm": "😌 ស្ងប់", "neutral": "😐 ធម្មតា"}
FAST_STYLE = "speaking a little faster than usual, brisk pace, short pauses"


def _model():
    if "m" not in _emo:
        import torch
        import torch.nn as nn
        from transformers import Wav2Vec2Processor
        from transformers.models.wav2vec2.modeling_wav2vec2 import Wav2Vec2Model, Wav2Vec2PreTrainedModel

        class Head(nn.Module):
            def __init__(self, c):
                super().__init__()
                self.dense = nn.Linear(c.hidden_size, c.hidden_size)
                self.dropout = nn.Dropout(c.final_dropout)
                self.out_proj = nn.Linear(c.hidden_size, c.num_labels)

            def forward(self, x):
                return self.out_proj(torch.tanh(self.dense(self.dropout(x))))

        class EmotionModel(Wav2Vec2PreTrainedModel):
            def __init__(self, c):
                super().__init__(c)
                self.wav2vec2 = Wav2Vec2Model(c)
                self.classifier = Head(c)
                self.post_init()

            def forward(self, x):
                return self.classifier(self.wav2vec2(x)[0].mean(1))

        dev = "cuda" if torch.cuda.is_available() else "cpu"
        _emo["p"] = Wav2Vec2Processor.from_pretrained(EMO_MODEL)
        _emo["m"] = EmotionModel.from_pretrained(EMO_MODEL).to(dev).eval()
        _emo["dev"] = dev
    return _emo["p"], _emo["m"], _emo["dev"]


def label(arousal: float, valence: float) -> str:
    if valence < 0.29 and arousal > 0.6:
        return "angry"
    if arousal > 0.7:
        return "excited"
    if arousal > 0.52:
        return "happy"
    if arousal < 0.36:
        return "calm"
    if valence < 0.3:
        return "sad"
    return "neutral"


def emotions(audio: np.ndarray, spans: list[tuple[float, float]], sr: int = 16000) -> list[dict[str, Any]]:
    """Feeling of each span (seconds) of 16 kHz mono audio -> [{emotion, arousal, valence}]."""
    import torch
    proc, model, dev = _model()
    out = []
    for a, b in spans:
        x = audio[int(a * sr):int(b * sr)]
        if x.size < sr // 2:
            x = np.pad(x, (0, sr // 2 - x.size))
        x = x[: sr * 15]
        v = proc(x, sampling_rate=sr, return_tensors="pt").input_values.to(dev)
        with torch.no_grad():
            ar, _dom, va = model(v)[0].float().cpu().numpy()
        out.append({"emotion": label(float(ar), float(va)), "arousal": round(float(ar), 3), "valence": round(float(va), 3)})
    return out


def style_for(base: str, emotion: str | None, fast: bool = False) -> str:
    """Preset style + feeling (+ faster pace) as one VoxCPM2 instruction."""
    parts = [s for s in (base, EMO_STYLE.get(emotion or "", ""), FAST_STYLE if fast else "") if s]
    return ", ".join(parts)


# ------------------------------------------------------------------ shorter lines (source language)
LLM_MODEL = "Qwen/Qwen2.5-3B-Instruct"  # Apache-2.0; ~6 GB, downloaded on first use
NO_LLM = {"km", "lo", "my"}  # the small LLM writes these poorly: such lines are only spoken faster
_llm: dict[str, Any] = {}
_CONDENSE = ("You are a dubbing script editor. Rewrite the line so it is shorter and can be spoken faster, keeping a "
             "natural, grammatical sentence in the same language. Keep all key information, names, numbers and the "
             "speaker's tone. Remove only fillers, repetitions and unnecessary words. Reply with the rewritten line only.")


def llm():
    """The shared small language model (loaded once): (tokenizer, model)."""
    import threading
    import torch
    _llm.setdefault("lock", threading.Lock())
    with _llm["lock"]:
        if "m" not in _llm:
            from transformers import AutoModelForCausalLM, AutoTokenizer
            dev = "cuda" if torch.cuda.is_available() else "cpu"
            _llm["tok"] = AutoTokenizer.from_pretrained(LLM_MODEL)
            _llm["m"] = AutoModelForCausalLM.from_pretrained(
                LLM_MODEL, dtype=torch.bfloat16 if dev == "cuda" else torch.float32).to(dev).eval()
            _llm["dev"] = dev
    return _llm["tok"], _llm["m"]


_LANG_EN = {"en": "English", "zh": "Chinese", "ja": "Japanese", "ko": "Korean", "th": "Thai", "vi": "Vietnamese",
            "fr": "French", "de": "German", "es": "Spanish", "pt": "Portuguese", "it": "Italian", "ru": "Russian",
            "id": "Indonesian", "ms": "Malay", "tl": "Tagalog", "hi": "Hindi", "ar": "Arabic"}
_SCRIPTS = {"han": r"[\u3400-\u9fff]", "kana": r"[\u3040-\u30ff]", "hangul": r"[\uac00-\ud7af]",
            "thai": r"[\u0e00-\u0e7f]", "cyr": r"[\u0400-\u04ff]", "arab": r"[\u0600-\u06ff]",
            "deva": r"[\u0900-\u097f]", "latin": r"[A-Za-z]"}


def _scripts(s: str) -> set[str]:
    import re
    return {k for k, rx in _SCRIPTS.items() if re.search(rx, s)}


def condense(text: str, ratio: float, lang: str) -> str | None:
    """The original line, shortened to about `ratio` of its length (it is translated again afterwards).

    Shortening before translating keeps the translation natural; squeezing the audio does not.
    """
    import re
    import threading
    import torch
    text = (text or "").strip()
    if not text or lang in NO_LLM:
        return None
    tok, model = llm()
    with _llm["lock"]:
        cjk = lang in ("zh", "ja")
        n = len(text) if cjk else len(text.split())
        goal = max(2 if not cjk else 4, round(n * max(0.4, min(0.95, ratio))))
        unit = "characters" if cjk else "words"
        msg = [{"role": "system", "content": _CONDENSE},
               {"role": "user", "content": f"Line ({n} {unit}): {text}\nRewrite in about {goal} {unit}, "
                                            f"in {_LANG_EN.get(lang, 'the same language as the line')} only."}]
        inp = tok.apply_chat_template(msg, add_generation_prompt=True, return_tensors="pt", return_dict=True).to(_llm["dev"])
        with torch.no_grad():
            out = model.generate(**inp, max_new_tokens=160, do_sample=False)
        r = tok.decode(out[0][inp["input_ids"].shape[1]:], skip_special_tokens=True).strip()
    r = re.sub(r"^(line|rewritten line|rewrite|answer)\s*(\(.*?\))?\s*:\s*", "", r, flags=re.I).strip().strip('"“”«»')
    r = r.split("\n")[0].strip()
    if not r or len(r) >= len(text) * 0.97 or len(r) < len(text) * 0.3:
        return None
    # the small model sometimes drifts into another language (e.g. Chinese inside an English line)
    if _scripts(r) - _scripts(text) - ({"kana"} if lang == "ja" else set()):
        return None
    return r


def chat(system: str, user: str, max_new_tokens: int = 200, temperature: float = 0.0) -> str:
    """One answer from the shared small language model (greedy, or sampled when temperature > 0)."""
    import torch
    tok, model = llm()
    msg = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    with _llm["lock"]:
        inp = tok.apply_chat_template(msg, add_generation_prompt=True, return_tensors="pt", return_dict=True).to(_llm["dev"])
        with torch.no_grad():
            sample = {"do_sample": True, "temperature": temperature, "top_p": 0.9} if temperature > 0 else {"do_sample": False}
            out = model.generate(**inp, max_new_tokens=max_new_tokens, **sample)
        return tok.decode(out[0][inp["input_ids"].shape[1]:], skip_special_tokens=True).strip()
