"""Search in Khmer everywhere: a Khmer query becomes English search words for libraries whose files are described
in English (Wikimedia Commons music, sound effects and photos; English template names).

1. longest-match over a built-in Khmer -> English dictionary (moods, sounds, everyday subjects, Cambodian places),
2. the rest is cut into words (khmer-nltk) and small words (សម្រាប់, នៃ, និង ...) are dropped,
3. words still unknown go through the translator (NLLB), only when allowed (it needs the GPU model).
"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

KM = re.compile("[ក-៿]")

KM_EN: dict[str, str] = {
    # music moods / genres
    "ភ្លេង": "music", "បទ": "song", "ចម្រៀង": "song", "សប្បាយ": "happy", "រីករាយ": "happy", "សើចសប្បាយ": "funny",
    "កំប្លែង": "funny", "ស្វាហាប់": "energetic", "រំភើប": "exciting", "ស្ងប់": "calm", "ស្ងប់ស្ងាត់": "calm",
    "សម្រាក": "relaxing", "សោកសៅ": "sad", "ក្រៀមក្រំ": "sad", "សោក": "sad", "យំ": "sad", "ស្នេហា": "love romantic",
    "មនោសញ្ចេតនា": "romantic", "អស្ចារ្យ": "epic", "វីរភាព": "heroic epic", "តានតឹង": "suspense tension",
    "ភ័យ": "scary horror", "ខ្មោច": "horror", "អាថ៌កំបាំង": "mystery", "ធុរកិច្ច": "corporate business",
    "ពាណិជ្ជកម្ម": "commercial advertising", "បទបង្ហាញ": "presentation", "ប្រពៃណី": "traditional",
    "បុរាណ": "classical ancient", "ព្យាណូ": "piano", "ហ្គីតា": "guitar", "ស្គរ": "drums", "ខ្លុយ": "flute",
    "វីយូឡុង": "violin", "ទ្រ": "fiddle", "រ៉ក": "rock", "ដាន់": "dance", "រាំ": "dance", "ណាំ": "rap",
    "ភ្លេងខ្មែរ": "cambodian music", "ពិណពាទ្យ": "pinpeat cambodian music", "មហោរី": "mahori cambodian music",
    "ភ្លេងការ": "wedding music", "ភ្លេងសុរិយោទ័យ": "orchestra", "វង់ភ្លេង": "orchestra",
    # sound effects
    "សំឡេង": "sound", "សម្លេង": "sound", "ទះដៃ": "applause", "សើច": "laugh", "កណ្ដឹង": "bell", "កណ្តឹង": "bell",
    "ជួង": "gong", "ផ្ទុះ": "explosion", "គ្រាប់បែក": "explosion", "កាំភ្លើង": "gunshot", "ខ្យល់": "wind",
    "ភ្លៀង": "rain", "រន្ទះ": "thunder", "ផ្គរ": "thunder", "ទឹកហូរ": "stream water", "រលក": "waves",
    "សត្វស្លាប": "birds", "បក្សី": "birds", "មាន់": "chicken rooster", "ឆ្កែ": "dog", "ឆ្មា": "cat",
    "គោ": "cow", "ក្របី": "buffalo", "ដំរី": "elephant", "កង្កែប": "frog", "ចុច": "click", "វាយ": "hit",
    "ទ្វារ": "door", "ជើង": "footsteps", "ដើរ": "walking footsteps", "រត់": "running", "ឡាន": "car",
    "ម៉ូតូ": "motorcycle", "ស្នែង": "horn", "ទូរស័ព្ទ": "phone", "រោទិ៍": "ringing alarm", "នាឡិកា": "clock",
    "ខុស": "error wrong", "ត្រូវ": "correct success", "ឈ្នះ": "win success", "បាត់": "lose fail",
    "ហ្វូង": "crowd", "ហ្វូងមនុស្ស": "crowd", "កូនក្មេង": "children", "ភ្លើងឆេះ": "fire",
    # people
    "មនុស្ស": "people", "កុមារ": "children", "ក្មេង": "child", "សិស្ស": "student", "និស្សិត": "university student",
    "គ្រូ": "teacher", "គ្រូពេទ្យ": "doctor", "វេជ្ជបណ្ឌិត": "doctor", "គិលានុបដ្ឋាក": "nurse", "កសិករ": "farmer",
    "អ្នកលក់": "vendor seller", "ចុងភៅ": "chef cook", "ព្រះសង្ឃ": "buddhist monk", "ទាហាន": "soldier",
    "គ្រួសារ": "family", "ម្ដាយ": "mother", "ម្តាយ": "mother", "ឪពុក": "father", "ទារក": "baby",
    "ចាស់ទុំ": "elderly", "យាយ": "grandmother", "តា": "grandfather", "មិត្តភក្តិ": "friends", "គូស្នេហ៍": "couple",
    "ស្ត្រី": "woman", "នារី": "woman", "បុរស": "man", "ក្រុម": "team group",
    # places / nature
    "ប្រាសាទ": "temple", "វត្ត": "pagoda buddhist temple", "ផ្ទះ": "house", "សាលា": "school", "សាលារៀន": "school",
    "សាកលវិទ្យាល័យ": "university", "បណ្ណាល័យ": "library", "មន្ទីរពេទ្យ": "hospital", "ផ្សារ": "market",
    "ហាង": "shop store", "ភោជនីយដ្ឋាន": "restaurant", "ហាងកាហ្វេ": "cafe", "ការិយាល័យ": "office",
    "រោងចក្រ": "factory", "ទីក្រុង": "city", "ភូមិ": "village", "ជនបទ": "countryside", "ស្រែ": "rice field",
    "ចម្ការ": "farm plantation", "ភ្នំ": "mountain", "ព្រៃ": "forest", "ទន្លេ": "river", "បឹង": "lake",
    "សមុទ្រ": "sea", "ឆ្នេរ": "beach", "ឆ្នេរសមុទ្រ": "beach", "កោះ": "island", "ទឹកធ្លាក់": "waterfall",
    "មេឃ": "sky", "ពពក": "clouds", "ព្រះអាទិត្យ": "sun", "ព្រះច័ន្ទ": "moon", "ផ្កាយ": "stars", "ផ្កា": "flowers",
    "ដើមឈើ": "tree", "ឈើ": "wood tree", "ស្លឹកឈើ": "leaves", "ថ្ងៃរះ": "sunrise", "ថ្ងៃលិច": "sunset",
    "ព្រះអាទិត្យលិច": "sunset", "ព្រះអាទិត្យរះ": "sunrise", "វាលស្រែ": "rice field", "វាល": "field",
    "ផ្កាឈូក": "lotus flower", "ឈូក": "lotus", "ផ្កាម្លិះ": "jasmine flower", "ត្នោត": "palm tree",
    "ដើមត្នោត": "sugar palm tree", "ទន្លេមេគង្គ": "mekong river", "ទន្លេសាប": "tonle sap",
    "ព្រះបរមរាជវាំង": "royal palace phnom penh", "វិមានឯករាជ្យ": "independence monument phnom penh",
    "បាយ័ន": "bayon temple", "តាព្រហ្ម": "ta prohm temple", "ព្រះវិហារ": "preah vihear temple",
    "កំពត": "kampot", "កែប": "kep", "សៀមរាប": "siem reap", "បាត់ដំបង": "battambang", "មណ្ឌលគិរី": "mondulkiri",
    "រតនគិរី": "ratanakiri", "ក្រចេះ": "kratie", "ផ្សព្វផ្សាយ": "advertising", "ទូកង": "dragon boat",
    "ពេលព្រឹក": "morning", "ពេលល្ងាច": "evening", "យប់": "night", "ថ្ងៃ": "day", "រដូវវស្សា": "rainy season",
    "ផ្លូវ": "road street", "ស្ពាន": "bridge", "អាកាសយានដ្ឋាន": "airport",
    # things / food
    "ទឹក": "water", "ម្ហូប": "food", "អាហារ": "food meal", "បាយ": "rice", "អង្ករ": "rice", "បន្លែ": "vegetables",
    "ផ្លែឈើ": "fruit", "ត្រី": "fish", "សាច់": "meat", "នំ": "cake", "កាហ្វេ": "coffee", "តែ": "tea",
    "ស្រា": "wine", "ទូក": "boat", "កប៉ាល់": "ship", "យន្តហោះ": "airplane", "រថភ្លើង": "train", "កង់": "bicycle",
    "តុកតុក": "tuk tuk", "កុំព្យូទ័រ": "computer", "សៀវភៅ": "book", "ប៊ិច": "pen", "លុយ": "money", "ប្រាក់": "money",
    "កាក់": "coins", "កាដូ": "gift", "អំណោយ": "gift", "ផលិតផល": "product", "សម្លៀកបំពាក់": "clothes",
    "ឡានក្រុង": "bus", "ពិធីបុណ្យ": "festival", "បុណ្យ": "festival", "មង្គលការ": "wedding", "ខួបកំណើត": "birthday",
    "បញ្ចប់ការសិក្សា": "graduation", "កីឡា": "sport", "បាល់ទាត់": "football", "បាល់ទះ": "volleyball",
    "ហាត់ប្រាណ": "exercise fitness", "យូហ្គា": "yoga", "ប្រដាល់": "boxing", "ហែលទឹក": "swimming",
    "សុខភាព": "health", "ថ្នាំ": "medicine", "បច្ចេកវិទ្យា": "technology", "ធម្មជាតិ": "nature",
    "ការសិក្សា": "studying", "រៀន": "studying", "ធ្វើការ": "working", "ធ្វើម្ហូប": "cooking", "ចម្អិន": "cooking",
    "ញ៉ាំ": "eating", "ផឹក": "drinking", "គេង": "sleeping", "ធ្វើដំណើរ": "travel", "ទេសចរណ៍": "tourism travel",
    "ទេសភាព": "landscape scenery", "កាំជ្រួច": "fireworks", "ទៀន": "candle", "ទង់ជាតិ": "flag",
    # Cambodia
    "កម្ពុជា": "cambodia", "ខ្មែរ": "khmer", "អង្គរវត្ត": "angkor wat", "អង្គរធំ": "angkor thom", "បាយ័ន": "bayon",
    "តាព្រហ្ម": "ta prohm", "បន្ទាយស្រី": "banteay srei", "ភ្នំពេញ": "phnom penh", "សៀមរាប": "siem reap",
    "បាត់ដំបង": "battambang", "កំពត": "kampot", "កែប": "kep", "ក្រុងព្រះសីហនុ": "sihanoukville", "មេគង្គ": "mekong",
    "ទន្លេសាប": "tonle sap", "ទន្លេមេគង្គ": "mekong river", "មណ្ឌលគិរី": "mondulkiri", "រតនគិរី": "ratanakiri",
    "កោះកុង": "koh kong", "ព្រះវិហារ": "preah vihear", "អប្សរា": "apsara", "រាំអប្សរា": "apsara dance",
    "ចូលឆ្នាំ": "new year", "ចូលឆ្នាំខ្មែរ": "khmer new year", "ភ្ជុំបិណ្ឌ": "pchum ben", "អុំទូក": "boat race",
    "បុណ្យអុំទូក": "water festival boat race", "អាម៉ុក": "amok", "នំបញ្ចុក": "num banh chok", "គុយទាវ": "noodle soup",
    "លេង": "playing", "ព្រុស": "barking", "យំ": "crying", "ច្រៀង": "singing", "និយាយ": "talking",
    "អាន": "reading", "សរសេរ": "writing", "លក់": "selling", "ទិញ": "shopping", "ដាំ": "planting", "បើកបរ": "driving",
    "ស្ករត្នោត": "palm sugar", "ដើមត្នោត": "sugar palm tree", "ក្រមា": "krama scarf", "សំពត់": "sarong",
}
# little words that add nothing to a search
STOP_KM = {"ធ្វើ", "សម្រាប់", "និង", "នៃ", "របស់", "ដែល", "ជា", "មួយ", "នៅ", "ក្នុង", "ពី", "ទៅ", "ដល់", "ពេល", "ៗ", "ដ៏",
           "ការ", "ខ្ញុំ", "យើង", "គេ", "នេះ", "នោះ", "ទាំង", "ច្រើន", "ណាស់", "បាន", "មាន", "ឬ", "ក៏", "ដោយ", "លើ"}
_KEYS = sorted(KM_EN, key=len, reverse=True)


def has_khmer(text: str) -> bool:
    return bool(KM.search(text or ""))


def _tokens(text: str) -> list[str]:
    try:
        from khmernltk import word_tokenize
        return [t for t in word_tokenize(text) if t.strip()]
    except Exception:
        return [text]


@lru_cache(maxsize=512)
def _translate(q: str, allow_mt: bool) -> tuple[str, tuple[str, ...], str]:
    words: list[str] = []
    unknown: list[str] = []
    for part in re.split(r"\s+", q.strip()):
        if not part:
            continue
        if not KM.search(part):
            words.append(part.lower())
            continue
        i, rest = 0, ""
        while i < len(part):  # longest dictionary match at each position
            hit = next((k for k in _KEYS if part.startswith(k, i)), None)
            if hit:
                if rest:
                    unknown += [t for t in _tokens(rest) if t not in STOP_KM and KM.search(t)]
                    rest = ""
                words.append(KM_EN[hit])
                i += len(hit)
            else:
                rest += part[i]
                i += 1
        if rest:
            unknown += [t for t in _tokens(rest) if t not in STOP_KM and KM.search(t)]
    via = "dict"
    if unknown and allow_mt:
        try:
            import translate as TR
            en, _, _ = TR.khmer_to_english(" ".join(unknown))
            words.append(re.sub(r"[^\w\s'-]", "", en).lower())
            via = "dict+mt"
            unknown = []
        except Exception:
            pass
    out = " ".join(dict.fromkeys(" ".join(words).split()))
    return out, tuple(unknown), via


def to_english(query: str, allow_mt: bool = True) -> dict[str, Any]:
    """-> {"q": original, "en": English search words, "unknown": [Khmer words not understood], "via": ...}."""
    q = re.sub(r"\s+", " ", query or "").strip()
    if not has_khmer(q):
        return {"q": q, "en": q, "unknown": [], "via": "none"}
    en, unknown, via = _translate(q, allow_mt)
    return {"q": q, "en": en, "unknown": list(unknown), "via": via}
