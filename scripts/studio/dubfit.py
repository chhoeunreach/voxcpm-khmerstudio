"""Better dubbing: keep the feeling of the original voice, and make the new sentence fit its time.

* emotions(): every original sentence -> calm / neutral / happy / excited / angry / sad, from a model that
  measures how aroused (energetic) and how positive the voice sounds.
  The label becomes a VoxCPM2 style phrase ("cheerful, smiling tone", ...).
* The fitting itself happens in server.run_dub: when the AI voice is longer than the time available,
  a shorter translation is chosen among the translator's alternatives (translate.alternatives) and/or
  the voice is asked to speak a little faster - instead of squeezing the audio to 1.6x.
"""
from __future__ import annotations

from typing import Any, Callable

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


_REG: dict[str, Any] = {}


# ---------------------------------------------------------------- real progress for AI calls
import time as _time

from jobprogress import current as _progress_now, progress_span  # noqa: F401 - progress_span is used by callers


class _Meter:
    """Turns token counts into a progress fraction: thinking fills the first 15 %, writing the rest
    (measured against the expected answer length, held below 100 % until the answer is complete)."""

    def __init__(self, report: Callable[..., None], expect: int):
        self.report, self.expect, self.t0 = report, max(20, expect), _time.time()
        self.first = 0.0  # when the first token came: speed is measured from there, not from the wait before
        self.think = self.write = 0
        self.last = 0.0
        report(0.0, "📥 the AI is reading the request…")

    def __call__(self, kind: str, n: int) -> None:
        if kind == "think":
            self.think = n
        else:
            self.write = n
        now = _time.time()
        self.first = self.first or now
        if now - self.last < 0.4:  # a few updates a second is plenty
            return
        self.last = now
        rate = (self.think + self.write) / max(0.5, now - self.first)
        if self.write:
            frac = 0.15 + 0.85 * min(0.97, self.write / self.expect)
            self.report(frac, f"✍ writing · {self.write} tokens · {rate:.0f} tok/s")
        else:
            frac = 0.15 * self.think / (self.think + 400)
            self.report(frac, f"🧠 thinking · {self.think} tokens · {rate:.0f} tok/s")

    def finish(self) -> None:
        self.report(1.0, f"✓ {self.write} tokens in {_time.time() - self.t0:.0f}s", finished=True)


def _remote_chat(system: str, user: str, max_new_tokens: int, temperature: float) -> str | None:
    """The default LLM provider of AI Studio (e.g. Bionic / LM Studio on this PC), when it is not the
    built-in local Qwen and it answers. None -> use the local model."""
    try:
        if "reg" not in _REG:
            from pathlib import Path
            from aistudio.providers import ProviderRegistry
            _REG["reg"] = ProviderRegistry(Path(__file__).resolve().parents[2] / "studio_data")
        reg = _REG["reg"]
        pid = reg.default_for("llm")
        if not pid or pid == "local-qwen":
            return None
        # reasoning models (Qwen4) spend tokens thinking before the answer: leave room for it
        report = _progress_now()
        meter = _Meter(report, int(max_new_tokens * 0.6)) if report else None
        out = reg.chat(pid, system, user, max_tokens=max_new_tokens + 1024, temperature=temperature, on_token=meter)
        if out and meter is not None:  # an empty answer falls back to the local model, which has its own meter
            meter.finish()
        return out or None
    except Exception as exc:  # server down, model unloaded, ... -> local model
        if str(exc) == "cancelled":
            raise
        print(f"[llm] remote provider failed, using local Qwen: {exc}")
        return None


def chat(system: str, user: str, max_new_tokens: int = 200, temperature: float = 0.0) -> str:
    """One answer from the default LLM: AI Studio's default provider (Bionic) when it answers,
    else the shared small local model (greedy, or sampled when temperature > 0)."""
    remote = _remote_chat(system, user, max_new_tokens, temperature)
    if remote is not None:
        return remote
    import torch
    tok, model = llm()
    msg = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    with _llm["lock"]:
        inp = tok.apply_chat_template(msg, add_generation_prompt=True, return_tensors="pt", return_dict=True).to(_llm["dev"])
        with torch.no_grad():
            sample = {"do_sample": True, "temperature": temperature, "top_p": 0.9} if temperature > 0 else {"do_sample": False}
            extra = {}
            report = _progress_now()
            if report:  # count the tokens the local model writes, for the same live progress
                from transformers import StoppingCriteria, StoppingCriteriaList
                meter, start = _Meter(report, int(max_new_tokens * 0.6)), inp["input_ids"].shape[1]

                class _Count(StoppingCriteria):
                    def __call__(self, ids, scores, **kw):  # noqa: ANN001
                        meter("write", int(ids.shape[1] - start))
                        return torch.zeros(ids.shape[0], dtype=torch.bool, device=ids.device)

                extra["stopping_criteria"] = StoppingCriteriaList([_Count()])
            out = model.generate(**inp, max_new_tokens=max_new_tokens, **sample, **extra)
            if report:
                meter.finish()
        return tok.decode(out[0][inp["input_ids"].shape[1]:], skip_special_tokens=True).strip()
