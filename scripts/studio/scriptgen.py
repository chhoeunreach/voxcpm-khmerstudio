"""Text -> video: the AI writes a narrated video script from a topic.

The small language model (Qwen2.5-3B, dubfit.chat) writes the script in English (it writes Khmer poorly);
a Khmer topic is read through NLLB and a Khmer script is translated back sentence by sentence.
The result uses the plain-text scene format of docvideo.txt_scenes (short title line, narration, blank line),
so the existing document -> video pipeline turns it into a project.
"""

from __future__ import annotations

import json
import re
from typing import Any

TONES = {
    "educational": ("clear, friendly teacher explaining step by step, with one concrete example", ["corporate", "calm"]),
    "news": ("neutral news report: facts first, short sentences, no opinions", ["corporate", "dramatic"]),
    "story": ("storytelling: a small story with a beginning, a turning point and an ending", ["calm", "dramatic"]),
    "promo": ("exciting product or business promotion: benefits, then a clear call to action", ["energetic", "happy"]),
    "motivation": ("inspiring and motivational, speaks directly to the viewer", ["epic", "energetic"]),
    "funny": ("light and funny, playful jokes, still informative", ["funny", "happy"]),
    "tips": ("a numbered list of practical tips, one tip per scene", ["happy", "corporate"]),
}
SYSTEM = (
    "You write scripts for short narrated videos (TikTok, YouTube, Facebook). Style: {tone}. "
    "Scene 1 is a hook that makes people keep watching; the last scene is a short conclusion or call to action. "
    "Each scene has an on-screen title: 2-6 words that say what this scene is about (a real key phrase, never "
    "'Hook', 'Intro', 'Scene 1', 'Conclusion' or 'Tip 1'), and the narration the voice reads. "
    "The script will be machine-translated and read by a computer voice, so write literal, simple sentences: "
    "no idioms, slang, wordplay, emojis, hashtags, stage directions or speaker names. Give real facts and details. "
    "Every scene must be about the topic itself; name it. "
    "Write in {lang}. Reply with JSON only: "
    "{{\"title\": video title, \"scenes\": [{{\"title\": ..., \"text\": narration of about {per} words, "
    "\"visual\": 2-4 English keywords for a real photo that shows this scene (concrete things, e.g. "
    "'glass of water', 'students library', 'Angkor Wat sunrise')}}]}}"
)
EXPAND = (
    "You make video narration longer. Rewrite the narration of every scene so that it has about {per} words: "
    "add concrete facts, examples or explanations; keep the same meaning, order and titles; literal, simple "
    "sentences, no idioms. Reply with the same JSON only."
)
GENERIC_TITLE = re.compile(r"^(hook|intro(duction)?|scene\s*\d*|part\s*\d*|conclusion|outro|summary|final(\s+\w+)?|"
                           r"tip\s*\d*|step\s*\d*|start(\s+here)?|the\s+end|call\s+to\s+action|cta)$", re.I)
# Cambodian names and words the translator gets wrong ("Angkor Wat" -> "English Wat", "coconut milk" -> cow's milk):
# written into the English sentence in Khmer, which the translator copies as is.
GLOSSARY = {
    "Angkor Wat": "អង្គរវត្ត", "Angkor Thom": "អង្គរធំ", "Angkor": "អង្គរ", "Bayon": "បាយ័ន", "Ta Prohm": "តាព្រហ្ម",
    "Banteay Srei": "បន្ទាយស្រី", "Preah Vihear": "ព្រះវិហារ", "Koh Ker": "កោះកេរ្តិ៍", "Phnom Kulen": "ភ្នំគូលែន",
    "Phnom Penh": "ភ្នំពេញ", "Siem Reap": "សៀមរាប", "Battambang": "បាត់ដំបង", "Kampot": "កំពត", "Kep": "កែប",
    "Sihanoukville": "ក្រុងព្រះសីហនុ", "Kampong Cham": "កំពង់ចាម", "Mondulkiri": "មណ្ឌលគិរី", "Ratanakiri": "រតនគិរី",
    "Koh Kong": "កោះកុង", "Takeo": "តាកែវ", "Kratie": "ក្រចេះ", "Mekong River": "ទន្លេមេគង្គ", "Mekong": "មេគង្គ",
    "Tonle Sap": "ទន្លេសាប", "Khmer Empire": "អាណាចក្រខ្មែរ", "Khmer Rouge": "ខ្មែរក្រហម",
    "Khmer New Year": "ចូលឆ្នាំខ្មែរ", "Pchum Ben": "ភ្ជុំបិណ្ឌ", "Water Festival": "បុណ្យអុំទូក",
    "Jayavarman": "ជ័យវរ្ម័ន", "Suryavarman": "សូរ្យវរ្ម័ន", "Vishnu": "ព្រះវិស្ណុ", "Shiva": "ព្រះឥសូរ",
    "Fish Amok": "អាម៉ុកត្រី", "Amok": "អាម៉ុក", "Lok Lak": "ឡុកឡាក់", "Num Banh Chok": "នំបញ្ចុក",
    "Prahok": "ប្រហុក", "Kroeung": "គ្រឿង", "Samlor Korko": "សម្លកកូរ", "Bai Sach Chrouk": "បាយសាច់ជ្រូក",
    "Kuy Teav": "គុយទាវ", "Nom Krok": "នំគ្រក់", "Riel": "រៀល", "riels": "រៀល", "Apsara": "អប្សរា",
    "coconut milk": "ខ្ទិះដូង", "lemongrass": "ស្លឹកគ្រៃ", "galangal": "រំដេង", "kaffir lime leaves": "ស្លឹកក្រូចសើច",
    "kaffir lime": "ក្រូចសើច", "banana leaf": "ស្លឹកចេក", "banana leaves": "ស្លឹកចេក", "palm sugar": "ស្ករត្នោត",
    "fish sauce": "ទឹកត្រី", "sticky rice": "បាយដំណើប", "jasmine rice": "អង្ករម្លិះ", "turmeric": "រមៀត",
    "tuk-tuk": "តុកតុក", "tuk tuk": "តុកតុក", "smoothies": "ទឹកក្រឡុក", "smoothie": "ទឹកក្រឡុក",
}
_GLOSS_RE = re.compile(r"\b(" + "|".join(re.escape(k) for k in sorted(GLOSSARY, key=len, reverse=True)) + r")\b", re.I)
_GLOSS_LOWER = {k.lower(): v for k, v in GLOSSARY.items()}


def gloss(text: str, extra: dict[str, str] | None = None) -> str:
    if extra:
        for en, km in sorted(extra.items(), key=lambda x: -len(x[0])):
            text = re.sub(rf"\b{re.escape(en)}\b", km, text, flags=re.I)
    return _GLOSS_RE.sub(lambda m: _GLOSS_LOWER[m.group(0).lower()], text)


WORDS_PER_SEC = 2.3  # English narration
KM_WORDS_PER_SEC = 1.75  # English words per second once translated and read in Khmer (test: 30 s asked -> 40 s at 2.3)


def _lang_of(text: str) -> str:
    letters = [ch for ch in text if ch.isalpha()]
    km = sum(1 for ch in letters if "ក" <= ch <= "៿")
    return "km" if letters and km / len(letters) > 0.3 else "en"


_FIELD_RE = re.compile(
    r"""(?ix) [\s"',\[\]{}]* \b(title|text|narration|visual|image)\b [\s"']* : [\s"']* """
)
_SCENES_RE = re.compile(r"""(?ix) [\s"',\[\]{}]* \bscenes\b [\s"']* : [\s"']* """)
_TITLE_RE = re.compile(r"""(?ix) [\s"',\[\]{}]* \btitle\b [\s"']* : [\s"']* """)
_EDGE_RE = re.compile(r"""^[\s"',\[\]{}]+|[\s"',\[\]{}]+$""")


def _clean_val(value: Any) -> str:
    return _EDGE_RE.sub("", str(value or "")).strip()


def _scene_from_fields(group: dict[str, str]) -> dict[str, str] | None:
    text = re.sub(r"\s+", " ", _clean_val(group.get("text"))).strip()
    if not text:
        return None
    title = re.sub(r"\s+", " ", _clean_val(group.get("title"))).strip().rstrip(".:;!?").strip()
    visual = re.sub(r"\s+", " ", _clean_val(group.get("visual")))[:60]
    return {"title": title[:60], "text": text, "visual": visual}


def _parse_labelled(raw: str) -> dict[str, Any] | None:
    """Read the loose ``title: … text: … visual: …`` form small models often emit.

    The local model frequently starts like JSON then drops the braces and quoting and writes the
    fields inline.  Parsing that hybrid shape keeps a real multi-scene script instead of collapsing
    everything into one giant scene after translation.
    """
    m = _SCENES_RE.search(raw)
    head, body = (raw[:m.start()], raw[m.end():]) if m else ("", raw)
    parts = _FIELD_RE.split(body)
    fields: list[tuple[str, str]] = []
    for i in range(1, len(parts) - 1, 2):
        key = parts[i].lower()
        key = "text" if key == "narration" else "visual" if key == "image" else key
        fields.append((key, _clean_val(parts[i + 1])))
    if not fields:
        return None
    groups: list[dict[str, str]] = []
    cur: dict[str, str] = {}
    for key, val in fields:
        if key == "title" and cur:
            groups.append(cur)
            cur = {}
        cur[key] = val
    if cur:
        groups.append(cur)
    scenes = [s for s in (_scene_from_fields(g) for g in groups) if s]
    if not scenes:
        return None
    tm = _TITLE_RE.search(head)
    title = _clean_val(head[tm.end():]) if tm else ""
    if not m and not title and groups and not groups[0].get("text"):
        # no explicit "scenes:" marker: the leading title-only group is the video title
        title = _clean_val(groups[0].get("title"))
    return {"title": title, "scenes": scenes}


def _parse(raw: str) -> dict[str, Any]:
    m = re.search(r"\{.*\}", raw, re.S)
    d: dict[str, Any] = {}
    txt = raw
    if m:
        txt = m.group(0)
        for attempt in (txt, re.sub(r",\s*([\]}])", r"\1", txt)):  # trailing commas
            try:
                d = json.loads(attempt)
                break
            except Exception:
                continue
    scenes = []
    for s in d.get("scenes") or []:
        if not isinstance(s, dict):
            continue
        title = re.sub(r"\s+", " ", str(s.get("title") or "")).strip().strip('"').rstrip(".:;!?")
        text = re.sub(r"\s+", " ", str(s.get("text") or s.get("narration") or "")).strip()
        if text:
            visual = re.sub(r"\s+", " ", str(s.get("visual") or s.get("image") or "")).strip().strip('"')[:60]
            scenes.append({"title": title[:60], "text": text, "visual": visual})
    title = str(d.get("title") or "").strip().strip('"')
    if not scenes:  # not strict JSON: try the loose labelled form the small model writes
        labelled = _parse_labelled(raw)
        if labelled:
            scenes = labelled["scenes"]
            title = title or labelled["title"]
    if not scenes:  # last resort: one scene per paragraph
        for para in re.split(r"\n\s*\n", raw):
            para = re.sub(r"[{}\[\]\"]", "", para).strip()
            if len(para) > 20:
                scenes.append({"title": "", "text": re.sub(r"\s+", " ", para)})
    return {"title": title, "scenes": scenes}


def _clean_km_title(t: str) -> str:
    return re.sub(r"[។៕.!?:;\s]+$", "", t or "").strip()


SIMPLER = ("Rewrite each numbered sentence for a machine translator: 2 different versions, each with simple, common, "
           "literal words, the same meaning, and no idioms; split a long sentence into two short ones. "
           "Reply with JSON only: {\"1\": [\"...\", \"...\"], \"2\": [...]}")


def _simpler(sents: list[str]) -> list[list[str]]:
    import dubfit as DF
    out: list[list[str]] = [[] for _ in sents]
    for k in range(0, len(sents), 8):
        part = sents[k:k + 8]
        raw = DF.chat(SIMPLER, "\n".join(f"{j + 1}. {t}" for j, t in enumerate(part)), max_new_tokens=90 * len(part) + 60)
        m = re.search(r"\{.*\}", raw, re.S)
        try:
            d = json.loads(m.group(0)) if m else {}
        except Exception:
            d = {}
        for j in range(len(part)):
            v = d.get(str(j + 1)) or []
            if isinstance(v, str):
                v = [v]
            out[k + j] = [re.sub(r"\s+", " ", str(x)).strip() for x in v if str(x).strip()][:3]
    return out


def as_text(scenes: list[dict[str, Any]]) -> str:
    """docvideo .txt format: title line, narration, blank line between scenes."""
    out = []
    for s in scenes:
        lines = [s["title"]] if s.get("title") else []
        lines.append(s["text"])
        out.append("\n".join(lines))
    return "\n\n".join(out) + "\n"


def write(topic: str, lang: str = "km", seconds: float = 60, tone: str = "educational", mt_model: str = "1.3B",
          variety: float = 0.0, topic_en: str = "", job: dict[str, Any] | None = None) -> dict[str, Any]:
    """-> {title, scenes:[{title,text}], text, moods, lang, words}."""
    import dubfit as DF
    import translate as TR

    def stage(s: str, p: float) -> None:
        if job is not None:
            if job.get("cancel"):
                raise RuntimeError("cancelled")
            job.update(stage=s, progress=max(p, float(job.get("progress") or 0)))

    topic = re.sub(r"\s+", " ", topic or "").strip()
    if not topic:
        raise ValueError("សូមវាយប្រធានបទ")
    seconds = max(15.0, min(600.0, float(seconds)))
    tone_txt, moods = TONES.get(tone, TONES["educational"])
    read, topic_score = topic, 1.0
    if topic_en and topic_en.strip():  # the user corrected how the AI understood the topic
        read = topic_en.strip()
    elif _lang_of(topic) == "km":
        stage("translate", 0.05)
        with DF.progress_span(job, 0.05, 0.12, "🌐 Reading the topic"):
            llm_read = DF.chat("Translate the Khmer text to English. Reply with the English translation only.", topic,
                               max_new_tokens=60)
        read, topic_score, _ = TR.khmer_to_english(topic, mt_model, [llm_read.strip().strip('"')])
    n_scenes = max(3, min(14, round(seconds / 9)))
    words = round(seconds * (WORDS_PER_SEC if lang != "km" else KM_WORDS_PER_SEC))
    stage("ai", 0.15)
    user = (f"Topic: {read}\nLength: about {round(seconds)} seconds, about {words} words of narration in total, "
            f"in {n_scenes} scenes (about {max(8, words // n_scenes)} words each).")
    per = max(8, words // n_scenes)
    budget = min(3000, int(words * 2.6) + 300)
    with DF.progress_span(job, 0.15, 0.45, "🤖 Writing the script"):
        raw = DF.chat(SYSTEM.format(tone=tone_txt, lang="English", per=per), user, max_new_tokens=budget, temperature=variety)
    info = _parse(raw)
    if not info["scenes"]:
        raise RuntimeError("AI មិនបានសរសេរ Script ត្រឹមត្រូវ — សូមសាកម្តងទៀត ឬសរសេរប្រធានបទឱ្យច្បាស់ជាងនេះ")

    def count(sc: list[dict[str, Any]]) -> int:
        return sum(len(x["text"].split()) for x in sc)

    # the small model writes too little: ask it once to lengthen every scene
    if count(info["scenes"]) < words * 0.75:
        stage("ai", 0.45)
        per2 = max(per, round(words / len(info["scenes"])))
        draft = json.dumps({"title": info["title"], "scenes": info["scenes"]}, ensure_ascii=False)
        with DF.progress_span(job, 0.45, 0.58, "🤖 Making the scenes longer"):
            longer = _parse(DF.chat(EXPAND.format(per=per2), f"Topic: {read}\n{draft}", max_new_tokens=budget))
        if len(longer["scenes"]) >= len(info["scenes"]) * 0.8 and count(longer["scenes"]) > count(info["scenes"]):
            for a, b in zip(longer["scenes"], info["scenes"]):
                a["title"] = a["title"] or b["title"]
                a["visual"] = a.get("visual") or b.get("visual", "")
            longer["title"] = longer["title"] or info["title"]
            info = longer
    for x in info["scenes"]:
        if GENERIC_TITLE.match(x["title"]):
            x["title"] = ""
    title = info["title"] or read[:70]
    scenes = info["scenes"]
    if lang == "km":
        stage("translate", 0.6)
        from publish import sentence_case
        src_text = f"{read} " + " ".join(x["text"] for x in scenes)
        heads = [sentence_case(x["title"], src_text) if x["title"] else "" for x in scenes]
        sents = [TR.sentences(x["text"]) for x in scenes]
        flat = [sentence_case(title, src_text)] + heads + [t for ss in sents for t in ss]
        extra = {}
        if _lang_of(topic) == "km" and 0 < len(read.split()) <= 4 and topic_score >= 0.4:
            extra[read.strip().rstrip(".")] = _clean_km_title(topic)  # the topic's own Khmer name
        with DF.progress_span(job, 0.6, 0.8, "🌐 Translating to Khmer"):
            res = TR.best_sentences([gloss(t, extra) for t in flat], "km", mt_model, job=job)
        if job is not None and job.get("cancel"):  # the translator stops early on cancel: don't use half a result
            raise RuntimeError("cancelled")
        # sentences the translator got wrong: the AI rewrites them in simpler words, the best try wins
        k = len(scenes)
        weak = [i for i, (_, sc) in enumerate(res) if flat[i] and sc < 0.45]
        if weak:
            stage("fix", 0.8)
            with DF.progress_span(job, 0.8, 0.9, "🛠 Simpler wording", calls=(len(weak) + 7) // 8):
                alts = _simpler([flat[i] for i in weak])
            tries = [(i, a) for i, al in zip(weak, alts) for a in al if i > k or len(a.split()) <= 8]
            if tries:
                with DF.progress_span(job, 0.9, 0.98, "🌐 Translating again"):
                    again = TR.best_sentences([gloss(a, extra) for _, a in tries], "km", mt_model, job=job)
                for (i, a), (km, sc) in zip(tries, again):
                    if sc > res[i][1] + 0.1:
                        res[i] = (km, sc)
                        flat[i] = a
        title = _clean_km_title(res[0][0]) or title
        if _lang_of(topic) == "km" and len(topic) <= 80:  # the user's own Khmer words beat a round-trip
            title = _clean_km_title(topic)
        out, pos = [], 1 + k
        for i, x in enumerate(scenes):
            n = len(sents[i])
            body = res[pos:pos + n]
            en = " ".join(flat[pos:pos + n])
            pos += n
            worst = min([sc for _, sc in body] + [1.0])
            out.append({"title": _clean_km_title(res[1 + i][0]) if x["title"] else "",
                        "text": " ".join(t for t, _ in body if t) or x["text"], "en": en,
                        "check": round(worst, 2), "warn": worst < 0.35, "visual": x.get("visual", "")})
        scenes = out
    stage("done", 1.0)
    return {"topic_en": read, "topic_check": round(topic_score, 2), "title": title, "scenes": scenes, "text": as_text(scenes), "moods": list(moods), "lang": lang,
            "words": sum(len(s.get("en", s["text"]).split()) for s in scenes)}
