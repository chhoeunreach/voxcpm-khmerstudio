"""Turn recorded browser steps into tutorial scenes.

Pure Python, no models, no network.
"""

from __future__ import annotations

import re
from typing import Any

Step = dict[str, Any]
Scene = dict[str, Any]

_KHMER_DIGITS = str.maketrans("0123456789", "០១២៣៤៥៦៧៨៩")

_GLOSSARY = {
    "save": "រក្សាទុក",
    "cancel": "បោះបង់",
    "add": "បន្ថែម",
    "new": "ថ្មី",
    "create": "បង្កើត",
    "edit": "កែសម្រួល",
    "delete": "លុប",
    "search": "ស្វែងរក",
    "submit": "ដាក់ស្នើ",
    "login": "ចូល",
    "print": "បោះពុម្ព",
    "export": "នាំចេញ",
    "import": "នាំចូល",
    "customer": "អតិថិជន",
    "customers": "អតិថិជន",
    "product": "ផលិតផល",
    "products": "ផលិតផល",
    "sale": "ការលក់",
    "sales": "ការលក់",
    "purchase": "ការទិញ",
    "purchases": "ការទិញ",
    "report": "របាយការណ៍",
    "reports": "របាយការណ៍",
    "settings": "ការកំណត់",
    "phone": "ទូរស័ព្ទ",
    "name": "ឈ្មោះ",
    "address": "អាសយដ្ឋាន",
    "price": "តម្លៃ",
    "quantity": "បរិមាណ",
    "date": "កាលបរិច្ឆេទ",
    "total": "សរុប",
    "payment": "ការទូទាត់",
}

# Canonical base form for "once" tracking (plural -> singular key where listed as (s)).
_GLOSSARY_BASE = {
    "save": "save",
    "cancel": "cancel",
    "add": "add",
    "new": "new",
    "create": "create",
    "edit": "edit",
    "delete": "delete",
    "search": "search",
    "submit": "submit",
    "login": "login",
    "print": "print",
    "export": "export",
    "import": "import",
    "customer": "customer",
    "customers": "customer",
    "product": "product",
    "products": "product",
    "sale": "sale",
    "sales": "sale",
    "purchase": "purchase",
    "purchases": "purchase",
    "report": "report",
    "reports": "report",
    "settings": "settings",
    "phone": "phone",
    "name": "name",
    "address": "address",
    "price": "price",
    "quantity": "quantity",
    "date": "date",
    "total": "total",
    "payment": "payment",
}

# Final connector used when there is more than one action scene.
_FINAL_CONNECTOR_KM = "ចុងក្រោយ"
_FINAL_CONNECTOR_EN = "Finally"

_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
# Guillemets, quotes, and similar quote-like characters.
_QUOTES_RE = re.compile(r"[«»\"'`“”‘’‚‛‹›]")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_WS_RE = re.compile(r"\s+")


def _clean_label(label: Any) -> str:
    """Sanitize an untrusted page label."""
    if not isinstance(label, str):
        return ""
    text = label
    text = _CONTROL_RE.sub(" ", text)
    text = _URL_RE.sub(" ", text)
    text = _EMAIL_RE.sub(" ", text)
    text = _QUOTES_RE.sub(" ", text)
    text = _WS_RE.sub(" ", text).strip()
    if len(text) > 60:
        text = _cut_word_end(text, 60)
    return text.strip()


def _cut_word_end(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit]
    # Backtrack to a word boundary (space) if possible.
    space = cut.rfind(" ")
    if space > 0:
        cut = cut[:space]
    return cut.rstrip()


def _gloss_base(label: str) -> str | None:
    """Return the canonical glossary base key if label is a known UI word."""
    if not label:
        return None
    key = label.strip().lower()
    return _GLOSSARY_BASE.get(key)


_VERBS = {"save", "cancel", "add", "create", "edit", "delete", "search", "print", "export", "import"}


def _gloss_khmer(label: str) -> str | None:
    words = (label or "").strip().lower().split()
    if len(words) == 2 and words[0] in _VERBS and words[1] in _GLOSSARY and words[1] not in _VERBS:
        return _GLOSSARY[words[0]] + _GLOSSARY[words[1]]  # Add Customer
    return _GLOSSARY.get(" ".join(words))


def _format_label_km(label: str, seen: set[str]) -> str:
    """Format a label for Khmer text, adding glossary meaning once."""
    if not label:
        return ""
    meaning = _gloss_khmer(label)
    base = _gloss_base(label) or label.lower()
    if base and meaning and base not in seen:
        seen.add(base)
        return f"«{label}» ({meaning})"
    return f"«{label}»"


def _format_label_en(label: str) -> str:
    if not label:
        return ""
    return f'"{label}"'


def _join_labels_km(labels: list[str], seen: set[str]) -> str:
    formatted = [_format_label_km(l, seen) for l in labels]
    return _join_formatted(formatted, " និង ")


def _join_labels_en(labels: list[str]) -> str:
    formatted = [_format_label_en(l) for l in labels]
    return _join_formatted(formatted, " and ")


def _join_formatted(items: list[str], last_sep: str) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return items[0] + last_sep + items[1]
    return ", ".join(items[:-1]) + last_sep + items[-1]


def _khmer_digits(n: int) -> str:
    return str(n).translate(_KHMER_DIGITS)


def _title_text(index: int, label: str, lang: str) -> str:
    # index is 1-based action number
    label = (label or "").strip()
    if lang == "km":
        prefix = f"ជំហានទី {_khmer_digits(index)}៖ "
    else:
        prefix = f"Step {index}: "
    # Max 70 chars total, no newline.
    available = 70 - len(prefix)
    if available < 0:
        available = 0
    if len(label) > available:
        trimmed = _cut_word_end(label, available).strip()
        label = trimmed if trimmed else label[:available].rstrip()
    title = (prefix + label).strip()
    title = title.replace("\n", " ").replace("\r", " ")
    title = _WS_RE.sub(" ", title).strip()
    if len(title) > 70:
        title = _cut_word_end(title, 70)
    return title


def _scene_title_intro(lang: str) -> str:
    return "សេចក្តីណែនាំ" if lang == "km" else "Introduction"


def _scene_title_closing(lang: str) -> str:
    return "បញ្ចប់" if lang == "km" else "Conclusion"


def _connectors(n: int, lang: str) -> list[str]:
    """First, then two that take turns, and the last one."""
    first, turns, last = (("ដំបូង", ["បន្ទាប់មក", "រួច"], _FINAL_CONNECTOR_KM) if lang == "km"
                          else ("First", ["Next", "Then"], _FINAL_CONNECTOR_EN))
    if n < 2:
        return [first][:n]
    return [first, *(turns[i % 2] for i in range(n - 2)), last]


def _apply_connector(sentence: str, connector: str, lang: str) -> str:
    """Prefix a connector to a sentence naturally."""
    sentence = (sentence or "").strip()
    if not sentence:
        return sentence
    if not connector:
        return sentence
    if lang == "km":
        return f"{connector}, {sentence}"
    lower = sentence[0].lower() + sentence[1:] if sentence else sentence
    return f"{connector}, {lower}"


def _normalize_kind(step: Step) -> str:
    return str(step.get("kind") or "").strip().lower()


def _step_url(step: Step) -> str:
    return str(step.get("url") or "").strip()


def _step_label(step: Step) -> str:
    return _clean_label(step.get("label"))


def _step_title(step: Step) -> str:
    return _clean_label(step.get("title"))


def _step_id(step: Step) -> str:
    raw = step.get("id")
    return str(raw) if raw is not None else ""


def _is_form_kind(kind: str) -> bool:
    return kind in {"input", "select", "check"}


def _intro_text(title: str, lang: str) -> str:
    if lang == "km":
        gap = " " if title[:1].isascii() else ""
        return f"សូមស្វាគមន៍! វីដេអូនេះបង្ហាញពី{gap}{title}។"
    return f"Welcome! This video shows {title}."


def _closing_text(lang: str) -> str:
    if lang == "km":
        return "ជំហានទាំងអស់ត្រូវបានបញ្ចប់។"
    return "All the steps are finished."


def _page_text(title: str, lang: str) -> str:
    if title:
        if lang == "km":
            return f"បើកទំព័រ {title}។"
        return f"Open the {title} page."
    if lang == "km":
        return "បើកទំព័រថ្មី។"
    return "Open a new page."


def _visual_for_page(title: str, is_intro: bool, is_closing: bool) -> str:
    if is_intro:
        return f"Welcome screen: {title}" if title else "Welcome screen"
    if is_closing:
        return "Closing screen"
    if title:
        return f"Open page: {title}"
    return "Open page"


def _visual_for_action(kind: str, role: str, labels: list[str]) -> str:
    kind = (kind or "").lower()
    role = (role or "").lower()
    label = labels[0] if labels else ""
    joined = ", ".join(labels) if labels else ""
    if kind == "click":
        if _is_menu_role(role):
            return f"Open menu: {label}" if label else "Open menu item"
        if _is_button_role(role):
            return f"Click button: {label}" if label else "Click button"
        if _is_tab_role(role):
            return f"Open tab: {label}" if label else "Open tab"
        return f"Click: {label}" if label else "Click element"
    if kind == "input":
        return f"Fill fields: {joined}" if joined else "Fill field"
    if kind == "select":
        return f"Select: {joined}" if joined else "Select option"
    if kind == "check":
        return f"Check: {joined}" if joined else "Check option"
    if kind == "key":
        return f"Press key: {label}" if label else "Press key"
    return f"Action: {label}" if label else "Action"


def _group_kind(kinds: list[str]) -> str:
    """Pick a representative kind for a merged form group."""
    unique = list(dict.fromkeys(kinds))
    if len(unique) == 1:
        return unique[0]
    # Mixed form kinds: use 'input' as the general "fill in" verb.
    return "input"


def to_scenes(steps: list[Step], *, lang: str = "km", title: str = "") -> list[Scene]:
    """Turn recorded steps into tutorial scenes.

    lang is "km" or "en". title is the project/task title.
    """
    if lang not in ("km", "en"):
        lang = "km"
    raw_steps = list(steps or [])
    steps = [s for s in raw_steps if isinstance(s, dict)]
    title = _clean_label(title)

    # Find first and last page step indices.
    page_indices = [i for i, s in enumerate(steps) if _normalize_kind(s) == "page"]
    first_page = page_indices[0] if page_indices else None
    last_page = page_indices[-1] if len(page_indices) > 1 else None

    # Build units: (kind_tag, steps_in_unit)
    # kind_tag: "page" | "action"
    units: list[dict[str, Any]] = []
    i = 0
    while i < len(steps):
        step = steps[i]
        kind = _normalize_kind(step)
        if kind == "page":
            is_intro = i == first_page
            is_closing = i == last_page
            units.append({
                "type": "page",
                "steps": [step],
                "is_intro": is_intro,
                "is_closing": is_closing,
            })
            i += 1
            continue
        if _is_form_kind(kind):
            # Merge consecutive input/select/check of same url, max 4.
            group = [step]
            j = i + 1
            while j < len(steps):
                nxt = steps[j]
                nk = _normalize_kind(nxt)
                if not _is_form_kind(nk):
                    break
                if _step_url(nxt) != _step_url(step):
                    break
                if len(group) >= 4:
                    break
                group.append(nxt)
                j += 1
            units.append({
                "type": "action",
                "steps": group,
                "merged": len(group) > 1,
            })
            i = j
            continue
        # click, key, or unknown -> single action
        units.append({
            "type": "action",
            "steps": [step],
            "merged": False,
        })
        i += 1

    # Count action units for connectors.
    action_units = [u for u in units if u["type"] == "action"]
    connectors_km = _connectors(len(action_units), "km")
    connectors_en = _connectors(len(action_units), "en")

    scenes: list[Scene] = []
    action_no = 0
    action_idx = 0
    seen_gloss: set[str] = set()

    for unit in units:
        if unit["type"] == "page":
            step = unit["steps"][0]
            page_title = title if (unit["is_intro"] and title) else (_step_title(step) or title)
            is_intro = bool(unit["is_intro"])
            is_closing = bool(unit["is_closing"])
            if is_intro:
                text_km = _intro_text(page_title, "km")
                text_en = _intro_text(page_title, "en")
                visual = _visual_for_page(page_title, True, False)
                scene_title_km = _scene_title_intro("km")
                scene_title_en = _scene_title_intro("en")
            elif is_closing:
                text_km = _closing_text("km")
                text_en = _closing_text("en")
                visual = _visual_for_page(page_title, False, True)
                scene_title_km = _scene_title_closing("km")
                scene_title_en = _scene_title_closing("en")
            else:
                text_km = _page_text(_step_title(step), "km")
                text_en = _page_text(_step_title(step), "en")
                visual = _visual_for_page(_step_title(step), False, False)
                scene_title_km = _step_title(step) or ("ទំព័រ" if lang == "km" else "Page")
                scene_title_en = _step_title(step) or "Page"
            scenes.append({
                "title": scene_title_km if lang == "km" else scene_title_en,
                "text": text_km if lang == "km" else text_en,
                "en": text_en,
                "visual": visual,
                "step_ids": [_step_id(step)],
                "step": _step_id(step),
            })
            continue

        # Action unit
        action_no += 1
        action_idx_cur = action_idx
        action_idx += 1
        group = unit["steps"]
        kinds = [_normalize_kind(s) for s in group]
        kind = _group_kind(kinds)
        # For merged form groups, role is not meaningful; use first.
        role = str(group[0].get("role") or "")
        labels = []
        for s in group:
            lab = _step_label(s)
            if lab:
                labels.append(lab)
            else:
                # keep placeholder? no, empty labels handled by phrase builder
                labels.append("")
        # For single non-form actions, keep as single-element list (may be empty).
        # For merged, drop empties but if all empty keep empty.
        if len(group) > 1:
            labels_clean = [l for l in labels if l]
            labels_use = labels_clean
        else:
            labels_use = [labels[0]] if labels else [""]

        phrase_km = _action_phrases_km(kind, role, labels_use, seen_gloss)
        phrase_en = _action_phrases_en(kind, role, labels_use)

        conn_km = connectors_km[action_idx_cur] if action_idx_cur < len(connectors_km) else ""
        conn_en = connectors_en[action_idx_cur] if action_idx_cur < len(connectors_en) else ""
        text_km = _apply_connector(phrase_km, conn_km, "km")
        text_en = _apply_connector(phrase_en, conn_en, "en")

        # Title uses the first meaningful label or kind.
        title_label = labels_use[0] if labels_use else ""
        if not title_label:
            # fallback to kind name
            title_label = kind.capitalize() if kind else "Action"
        scene_title = _title_text(action_no, title_label, lang)

        visual = _visual_for_action(kind, role, labels_use)
        last = group[-1]
        scenes.append({
            "title": scene_title,
            "text": text_km if lang == "km" else text_en,
            "en": text_en,
            "visual": visual,
            "step_ids": [_step_id(s) for s in group],
            "step": _step_id(last),
        })

    # Ensure no blank lines in any text field and Khmer ends with ។.
    for scene in scenes:
        for key in ("title", "text", "en", "visual"):
            val = scene.get(key)
            if isinstance(val, str):
                val = val.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
                val = _WS_RE.sub(" ", val).strip()
                if key == "title" and len(val) > 70:
                    val = _cut_word_end(val, 70)
                scene[key] = val
        # Khmer text must end with ។
        if lang == "km":
            t = scene.get("text", "")
            if t and not t.endswith("។"):
                t = t.rstrip(".!?:;") + "។"
                scene["text"] = t
        else:
            # English text should end with punctuation
            t = scene.get("text", "")
            if t and t[-1] not in ".!?":
                scene["text"] = t + "."
        # en always ends with punctuation
        en = scene.get("en", "")
        if en and en[-1] not in ".!?":
            scene["en"] = en + "."

    return scenes


def _is_menu_role(role: str) -> bool:
    r = (role or "").strip().lower()
    return r in {"link", "menu", "menuitem", "menu item"}


def _is_button_role(role: str) -> bool:
    r = (role or "").strip().lower()
    return r in {"button", "btn"}


def _is_tab_role(role: str) -> bool:
    r = (role or "").strip().lower()
    return r == "tab"


def _action_phrases_km(kind: str, role: str, labels: list[str], seen: set[str]) -> str:
    kind = (kind or "").lower()
    role = (role or "").lower()
    labels = [l for l in labels if l]
    if kind == "click":
        if labels:
            label = _format_label_km(labels[0], seen)
            if _is_menu_role(role):
                return f"ចូលទៅម៉ឺនុយ {label}។"
            if _is_button_role(role):
                return f"ចុចប៊ូតុង {label}។"
            if _is_tab_role(role):
                return f"បើកផ្ទាំង {label}។"
            return f"ចុចលើ {label}។"
        if _is_menu_role(role):
            return "ចូលទៅម៉ឺនុយដែលបានគូសប្រអប់ក្រហម។"
        if _is_button_role(role):
            return "ចុចលើប៊ូតុងដែលបានគូសប្រអប់ក្រហម។"
        if _is_tab_role(role):
            return "បើកផ្ទាំងដែលបានគូសប្រអប់ក្រហម។"
        return "ចុចលើធាតុដែលបានគូសប្រអប់ក្រហម។"
    if kind == "input":
        if labels:
            return f"បំពេញ {_join_labels_km(labels, seen)}។"
        return "បំពេញវាលដែលបានគូសប្រអប់ក្រហម។"
    if kind == "select":
        if labels:
            return f"ជ្រើសរើស {_join_labels_km(labels, seen)}។"
        return "ជ្រើសរើសជម្រើសនៅក្នុងវាលដែលបានគូសប្រអប់ក្រហម។"
    if kind == "check":
        if labels:
            return f"ធីក {_join_labels_km(labels, seen)}។"
        return "ធីកប្រអប់ដែលបានគូសប្រអប់ក្រហម។"
    if kind == "key":
        if labels:
            # Key names are shown plainly (e.g. Enter), not as quoted UI labels.
            return f"ចុចគ្រាប់ចុច {labels[0]}។"
        return "ចុចគ្រាប់ចុចដែលបានបង្ហាញ។"
    # Fallback for unknown kinds
    if labels:
        return f"ធ្វើជាមួយ {_join_labels_km(labels, seen)}។"
    return "ធ្វើតាមជំហានដែលបានបង្ហាញ។"


def _action_phrases_en(kind: str, role: str, labels: list[str]) -> str:
    kind = (kind or "").lower()
    role = (role or "").lower()
    labels = [l for l in labels if l]
    if kind == "click":
        if labels:
            label = _format_label_en(labels[0])
            if _is_menu_role(role):
                return f"Open the {label} menu."
            if _is_button_role(role):
                return f"Click the {label} button."
            if _is_tab_role(role):
                return f"Open the {label} tab."
            return f"Click {label}."
        if _is_menu_role(role):
            return "Open the menu item outlined in red."
        if _is_button_role(role):
            return "Click the button outlined in red."
        if _is_tab_role(role):
            return "Open the tab outlined in red."
        return "Click the element outlined in red."
    if kind == "input":
        if labels:
            return f"Fill in {_join_labels_en(labels)}."
        return "Fill in the outlined field."
    if kind == "select":
        if labels:
            return f"Select {_join_labels_en(labels)}."
        return "Choose an option in the outlined field."
    if kind == "check":
        if labels:
            return f"Check {_join_labels_en(labels)}."
        return "Tick the outlined checkbox."
    if kind == "key":
        if labels:
            return f"Press {labels[0]}."
        return "Press the indicated key."
    if labels:
        return f"Act on {_join_labels_en(labels)}."
    return "Follow the highlighted step."
