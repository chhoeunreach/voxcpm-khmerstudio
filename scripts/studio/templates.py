"""Video template library for Khmer Video Studio.

A template is a versioned JSON editing recipe (schema below). Generating from a template
produces ordinary, fully editable timeline clips for the existing renderer: nothing here
renders video itself.

  analyze_file()      real media analysis (motion / loudness / cuts via FFmpeg, beats via librosa)
  match()             assigns footage windows to the template's placeholders (+ a reason per choice)
  generate()          builds clips: V1 footage, V2 overlays, T2 text, A2 music (beat-synced), A3 SFX
  quality_check()     warnings before applying (missing media, fonts, music, durations ...)
  recommend()         relevance score + reasons from the analysed footage (never auto-applies)
  timeline_to_template()  "save current timeline as template" (no absolute paths stored)

Generated helper assets (SFX, flash/confetti/light-leak overlays, title cards, freeze frames)
are created procedurally inside the project folder; no footage is ever invented: a scene
without suitable media is skipped and reported.
"""

from __future__ import annotations

import copy
import datetime
import json
import math
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any, Callable

import numpy as np

from docvideo import audio_clip, make_card_background, snap, text_clip, visual_clip

SCHEMA = 1
STEP = 0.5  # analysis bin (s)
ASPECTS = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080), "4:5": (1080, 1350)}
TRANSITIONS = ("none", "dissolve", "dip", "zoom", "slideleft", "slideright", "slideup", "slidedown")
OVERLAP_TRANS = {"dissolve", "zoom", "slideleft", "slideright", "slideup", "slidedown"}
MOTIONS = ("none", "zoomin", "zoomout", "panleft", "panright", "punch", "shake", "bounce", "drift",
           "kenburns", "slam", "productzoom")
EASED = {"punch", "bounce", "slam", "productzoom"}
SFX_KINDS = ("whoosh", "pop", "boom", "riser", "ding", "click")
OVERLAYS = ("flash", "confetti", "leak")
PREFERS = ("any", "first", "last", "energy", "calm", "loud", "long", "photo", "logo")
FX_DEFAULT = {"brightness": 1, "contrast": 1, "saturate": 1, "grayscale": 0, "sepia": 0, "hue": 0, "blur": 0, "vignette": 0}
# mirror of LOOKS in static/core.js
LOOKS = {
    "Normal": {}, "Vivid": {"saturate": 1.45, "contrast": 1.12},
    "Cinematic": {"contrast": 1.18, "saturate": 0.85, "brightness": 0.95, "vignette": 0.45},
    "B&W": {"grayscale": 1, "contrast": 1.15}, "Sepia": {"sepia": 0.85},
    "Vintage": {"sepia": 0.35, "contrast": 1.1, "saturate": 0.8, "vignette": 0.5},
    "Warm": {"sepia": 0.2, "saturate": 1.2, "brightness": 1.03}, "Cool": {"hue": 12, "saturate": 0.9, "brightness": 1.02},
    "Faded": {"contrast": 0.82, "brightness": 1.06, "saturate": 0.8},
    "Dramatic": {"contrast": 1.35, "saturate": 0.7, "vignette": 0.6}, "Bright": {"brightness": 1.15, "contrast": 1.05},
}
KHMER_FONTS = ("Kantumruy Pro", "Khmer OS Battambang", "Khmer OS Siemreap", "Khmer OS Content", "Khmer OS Muol Light",
               "Khmer OS Muol", "Khmer OS Muol Pali", "Khmer OS Bokor", "Khmer OS Fasthand", "Khmer OS Freehand",
               "Khmer OS Metal Chrieng", "Khmer OS", "Leelawadee UI")

PLACEHOLDERS: dict[str, dict[str, Any]] = {
    "INTRO_VIDEO": {"kind": "visual", "prefer": "first", "label": "ឈុតបើក"},
    "BEST_MOMENT": {"kind": "visual", "prefer": "energy", "label": "ពេលល្អបំផុត"},
    "FUNNY_MOMENT": {"kind": "visual", "prefer": "loud", "label": "ពេលកំប្លែង"},
    "REACTION_CLIP": {"kind": "visual", "prefer": "loud", "label": "ប្រតិកម្ម"},
    "ACTION_CLIP": {"kind": "visual", "prefer": "energy", "label": "សកម្មភាព"},
    "GROUP_SCENE": {"kind": "visual", "prefer": "long", "label": "ឈុតក្រុម"},
    "HIGHLIGHT_CLIP": {"kind": "visual", "prefer": "any", "label": "Highlight"},
    "PHOTO": {"kind": "visual", "prefer": "photo", "label": "រូបថត"},
    "ENDING_SCENE": {"kind": "visual", "prefer": "last", "label": "ឈុតបញ្ចប់"},
    "LOGO": {"kind": "image", "prefer": "logo", "label": "Logo"},
    "BACKGROUND_MUSIC": {"kind": "audio", "label": "ភ្លេងផ្ទៃក្រោយ"},
    "TITLE": {"kind": "text", "label": "ចំណងជើង"},
    "SUBTITLE": {"kind": "text", "label": "ចំណងជើងរង"},
    "DATE": {"kind": "text", "label": "កាលបរិច្ឆេទ"},
    "LOCATION": {"kind": "text", "label": "ទីកន្លែង"},
    "CTA": {"kind": "text", "label": "Call to action"},
    "ENDING": {"kind": "text", "label": "អក្សរបញ្ចប់"},
}

# text looks; sizes are fractions of the short frame edge, y of the frame height
TEXT_STYLES: dict[str, dict[str, Any]] = {
    "title": {"size": 0.105, "bold": True, "outline": 0.05, "shadow": True, "y": 0.5, "enter": "pop", "fadeOut": 0.3},
    "meme": {"size": 0.085, "bold": True, "outline": 0.09, "y": 0.13, "enter": "pop", "font": "Impact"},
    "lower": {"size": 0.055, "bold": True, "box": True, "boxColor": "#1f5fd6", "boxOpacity": 0.92, "y": 0.82, "enter": "slide"},
    "elegant": {"size": 0.085, "bold": False, "shadow": True, "color": "#fff3dc", "y": 0.5, "enter": "fade",
                "font": "Khmer OS Muol Light", "fadeOut": 0.8},
    "cta": {"size": 0.07, "bold": True, "box": True, "boxColor": "#e5302f", "boxOpacity": 1, "y": 0.74, "enter": "zoom"},
    "kinetic": {"size": 0.095, "bold": True, "outline": 0.05, "shadow": True, "color": "#ffffff", "y": 0.5,
                "enter": "pop", "capAnim": "revealhl", "hlColor": "#ffd60a"},
    "caption": {"size": 0.06, "bold": True, "outline": 0.08, "shadow": True, "y": 0.8, "enter": "pop"},
}

# ------------------------------------------------------------------ built-in library
CATEGORIES: dict[str, dict[str, Any]] = {
    "comedy": {
        "label": "កំប្លែង · Comedy", "icon": "😂", "color": ["#ff9f1c", "#ff4f79"], "theme": "purple",
        "style": {"cut": 1.5, "transition": "none", "trans_dur": 0.25, "look": "Vivid", "motion": 1.0, "fit": "fill",
                  "orig_audio": 1.0, "music_volume": 0.16, "sfx_cut": "pop", "sfx_hit": "boom", "sfx_volume": 0.8,
                  "overlay_hit": "flash", "overlay_celebrate": None, "overlay_memory": None, "text_style": "meme",
                  "slowmo": 0.5, "fast": 2.0, "beat_sync": False, "order": "smart", "aspect": "9:16", "energy": 0.75,
                  "music_label": "Quirky / Comedy", "effects_label": "Punch zoom · Freeze · Shake · SFX"},
        "variations": [
            {"id": "a", "name": "Meme Comedy", "style": {"text_style": "meme", "sfx_cut": "pop"}},
            {"id": "b", "name": "Reaction Zoom", "style": {"motion": 1.5, "sfx_hit": "boom", "text_style": "caption"}},
            {"id": "c", "name": "Dramatic Comedy", "style": {"look": "Dramatic", "slowmo": 0.4, "sfx_hit": "riser",
                                                             "transition": "dip", "trans_dur": 0.3}},
        ],
    },
    "fun": {
        "label": "កម្សាន្ត · Entertainment", "icon": "🎉", "color": ["#00c6ff", "#7b3fe4"], "theme": "navy",
        "style": {"cut": 1.2, "transition": "slideleft", "trans_dur": 0.3, "look": "Vivid", "motion": 1.0, "fit": "fill",
                  "orig_audio": 0.3, "music_volume": 0.6, "sfx_cut": "whoosh", "sfx_hit": "pop", "sfx_volume": 0.6,
                  "overlay_hit": None, "overlay_celebrate": "confetti", "overlay_memory": None, "text_style": "kinetic",
                  "slowmo": 0.5, "fast": 2.0, "beat_sync": True, "order": "smart", "aspect": "9:16", "energy": 0.7,
                  "music_label": "Upbeat Pop", "effects_label": "Beat sync · Slide · Kinetic text"},
        "variations": [
            {"id": "a", "name": "Upbeat Pop", "style": {}},
            {"id": "b", "name": "Smooth Vlog", "style": {"transition": "dissolve", "trans_dur": 0.5, "cut": 1.7,
                                                         "beat_sync": False, "motion": 0.7}},
            {"id": "c", "name": "Beat Blast", "style": {"cut": 0.85, "transition": "zoom", "overlay_hit": "flash", "motion": 1.3}},
        ],
    },
    "memories": {
        "label": "អនុស្សាវរីយ៍ · Memories", "icon": "📷", "color": ["#f6d365", "#c0617d"], "theme": "red",
        "style": {"cut": 2.6, "transition": "dissolve", "trans_dur": 0.8, "look": "Warm", "motion": 0.7, "fit": "blur",
                  "orig_audio": 0.15, "music_volume": 0.7, "sfx_cut": None, "sfx_hit": "ding", "sfx_volume": 0.4,
                  "overlay_hit": None, "overlay_celebrate": "leak", "overlay_memory": "leak", "text_style": "elegant",
                  "slowmo": 0.5, "fast": 1.5, "beat_sync": False, "order": "chrono", "aspect": "16:9", "energy": 0.25,
                  "music_label": "Emotional / Piano", "effects_label": "Slow motion · Light leak · Warm grade"},
        "variations": [
            {"id": "a", "name": "Emotional Film", "style": {"look": "Faded", "trans_dur": 1.0}},
            {"id": "b", "name": "Warm Nostalgia", "style": {"look": "Vintage", "overlay_memory": "leak"}},
            {"id": "c", "name": "Modern Cinematic", "style": {"look": "Cinematic", "transition": "dip", "fit": "fill",
                                                              "overlay_memory": None}},
        ],
    },
    "happy": {
        "label": "សប្បាយ · Celebration", "icon": "🎂", "color": ["#f7971e", "#ffd200"], "theme": "purple",
        "style": {"cut": 1.3, "transition": "zoom", "trans_dur": 0.4, "look": "Bright", "motion": 1.0, "fit": "fill",
                  "orig_audio": 0.3, "music_volume": 0.65, "sfx_cut": "whoosh", "sfx_hit": "pop", "sfx_volume": 0.6,
                  "overlay_hit": "flash", "overlay_celebrate": "confetti", "overlay_memory": None, "text_style": "kinetic",
                  "slowmo": 0.5, "fast": 2.0, "beat_sync": True, "order": "smart", "aspect": "9:16", "energy": 0.65,
                  "music_label": "Happy / Energetic", "effects_label": "Confetti · Flash · Beat sync"},
        "variations": [
            {"id": "a", "name": "Party Pop", "style": {}},
            {"id": "b", "name": "Elegant Celebration", "style": {"transition": "dissolve", "trans_dur": 0.7, "cut": 1.9,
                                                                 "text_style": "elegant", "overlay_hit": None, "look": "Warm"}},
            {"id": "c", "name": "Confetti Blast", "style": {"overlay_hit": "confetti", "cut": 1.0, "motion": 1.3}},
        ],
    },
    "action": {
        "label": "សកម្មភាព · Action & Cinematic", "icon": "🔥", "color": ["#232526", "#d31027"], "theme": "red",
        "style": {"cut": 1.0, "transition": "zoom", "trans_dur": 0.25, "look": "Dramatic", "motion": 1.2, "fit": "fill",
                  "orig_audio": 0.4, "music_volume": 0.7, "sfx_cut": "whoosh", "sfx_hit": "boom", "sfx_volume": 0.8,
                  "overlay_hit": "flash", "overlay_celebrate": None, "overlay_memory": None, "text_style": "title",
                  "slowmo": 0.4, "fast": 2.0, "beat_sync": True, "order": "smart", "aspect": "16:9", "energy": 0.9,
                  "music_label": "Epic / Trailer", "effects_label": "Speed ramp · Shake · Flash · Impact SFX"},
        "variations": [
            {"id": "a", "name": "Fast & Intense", "style": {"cut": 0.8, "transition": "none"}},
            {"id": "b", "name": "Cinematic Slow Motion", "style": {"slowmo": 0.35, "cut": 1.4, "transition": "dissolve",
                                                                   "trans_dur": 0.5, "look": "Cinematic"}},
            {"id": "c", "name": "Epic Trailer", "style": {"transition": "dip", "trans_dur": 0.4, "sfx_cut": "riser"}},
        ],
    },
    "business": {
        "label": "អាជីវកម្ម · Business", "icon": "💼", "color": ["#1f5fd6", "#11998e"], "theme": "navy",
        "style": {"cut": 2.2, "transition": "dissolve", "trans_dur": 0.5, "look": "Bright", "motion": 0.8, "fit": "blur",
                  "orig_audio": 0.0, "music_volume": 0.5, "sfx_cut": "whoosh", "sfx_hit": "ding", "sfx_volume": 0.5,
                  "overlay_hit": None, "overlay_celebrate": None, "overlay_memory": None, "text_style": "lower",
                  "slowmo": 0.6, "fast": 1.5, "beat_sync": False, "order": "smart", "aspect": "16:9", "energy": 0.45,
                  "music_label": "Corporate / Clean", "effects_label": "Product zoom · Logo · Call-to-action"},
        "variations": [
            {"id": "a", "name": "Clean Corporate", "style": {}},
            {"id": "b", "name": "Bold Promo", "style": {"look": "Vivid", "transition": "slideleft", "trans_dur": 0.35,
                                                        "cut": 1.6, "motion": 1.1, "fit": "fill"}},
            {"id": "c", "name": "Minimal Elegant", "style": {"look": "Faded", "trans_dur": 0.9, "cut": 2.8, "motion": 0.5}},
        ],
    },
}

CATEGORIES["trend"] = {
    "label": "Trending · Social", "icon": "🔥", "color": ["#ff0050", "#00f2ea"], "theme": "purple",
    "style": {**CATEGORIES["fun"]["style"], "cut": 1.1, "transition": "zoom", "trans_dur": 0.25, "motion": 1.1,
              "text_style": "kinetic", "aspect": "9:16", "energy": 0.7, "music_label": "Upbeat Pop",
              "effects_label": "Hook text · Beat sync · Zoom cuts"},
    "variations": [
        {"id": "a", "name": "Viral Fast", "style": {}},
        {"id": "b", "name": "Clean Aesthetic", "style": {"transition": "dissolve", "trans_dur": 0.4, "cut": 1.5, "motion": 0.7,
                                                         "look": "Bright", "sfx_cut": None}},
        {"id": "c", "name": "Hype Beat", "style": {"cut": 0.8, "overlay_hit": "flash", "motion": 1.4, "sfx_hit": "boom"}},
    ],
}
CATEGORIES["season"] = {
    "label": "ពិធីបុណ្យ & រដូវកាល · Seasonal", "icon": "🗓", "color": ["#f7b733", "#fc4a1a"], "theme": "red",
    "style": {**CATEGORIES["happy"]["style"], "aspect": "9:16", "music_label": "Happy / Energetic"},
    "variations": [
        {"id": "a", "name": "Festive Pop", "style": {}},
        {"id": "b", "name": "Elegant Wishes", "style": {"transition": "dissolve", "trans_dur": 0.7, "cut": 1.9, "text_style": "elegant",
                                                        "overlay_hit": None, "look": "Warm", "beat_sync": False}},
        {"id": "c", "name": "Sale Blast", "style": {"look": "Vivid", "cut": 1.0, "sfx_hit": "boom", "text_style": "cta"}},
    ],
}


# reusable scene kinds: dur is a multiple of the style's cut length; "$cut"/"$hit" SFX and
# "$hit"/"$celebrate"/"$memory" overlays are resolved from the (variation) style when generating
KINDS: dict[str, dict[str, Any]] = {
    "intro": {"purpose": "បើក (Intro)", "placeholder": "INTRO_VIDEO", "dur": 1.6, "motion": "zoomin",
              "texts": [{"text": "{{TITLE}}", "style": "$text", "t": 0.15}], "sfx": [{"kind": "$cut", "t": 0}]},
    "moment": {"purpose": "Highlight", "placeholder": "HIGHLIGHT_CLIP", "dur": 1.0, "motion": "kenburns",
               "sfx": [{"kind": "$cut", "t": 0}]},
    "best": {"purpose": "ពេលល្អបំផុត", "placeholder": "BEST_MOMENT", "dur": 1.3, "motion": "zoomin",
             "sfx": [{"kind": "$hit", "t": 0}], "overlays": [{"kind": "$hit", "t": 0}]},
    "funny": {"purpose": "ពេលកំប្លែង", "placeholder": "FUNNY_MOMENT", "dur": 1.2, "motion": "punch",
              "sfx": [{"kind": "$cut", "t": 0}]},
    "reaction": {"purpose": "ប្រតិកម្ម", "placeholder": "REACTION_CLIP", "dur": 1.0, "motion": "shake",
                 "sfx": [{"kind": "$hit", "t": 0}], "overlays": [{"kind": "$hit", "t": 0}]},
    "freeze": {"purpose": "Freeze frame", "special": "freeze", "dur": 1.1, "motion": "punch",
               "texts": [{"text": "ចាំមើល...", "style": "caption", "t": 0.05}], "sfx": [{"kind": "ding", "t": 0}],
               "overlays": [{"kind": "flash", "t": 0}]},
    "slam": {"purpose": "Impact", "placeholder": "BEST_MOMENT", "dur": 1.0, "motion": "slam",
             "sfx": [{"kind": "boom", "t": 0}], "overlays": [{"kind": "flash", "t": 0}]},
    "action": {"purpose": "សកម្មភាព", "placeholder": "ACTION_CLIP", "dur": 0.8, "motion": "shake",
               "sfx": [{"kind": "$cut", "t": 0}]},
    "fast": {"purpose": "Fast motion", "placeholder": "ACTION_CLIP", "dur": 1.0, "speed": "$fast", "motion": "zoomin",
             "sfx": [{"kind": "whoosh", "t": 0}]},
    "slowmo": {"purpose": "Slow motion", "placeholder": "BEST_MOMENT", "dur": 1.7, "speed": "$slowmo", "motion": "zoomin",
               "sfx": [{"kind": "riser", "t": 0}], "overlays": [{"kind": "$memory", "t": 0}]},
    "group": {"purpose": "ឈុតក្រុម", "placeholder": "GROUP_SCENE", "dur": 1.3, "motion": "panright",
              "sfx": [{"kind": "$cut", "t": 0}]},
    "calm": {"purpose": "ឈុតស្ងប់", "placeholder": "HIGHLIGHT_CLIP", "prefer": "calm", "dur": 1.6, "motion": "drift",
             "overlays": [{"kind": "$memory", "t": 0}]},
    "photo": {"purpose": "រូបថត", "placeholder": "PHOTO", "dur": 1.5, "motion": "kenburns",
              "overlays": [{"kind": "$memory", "t": 0}]},
    "montage": {"purpose": "Montage", "placeholder": "HIGHLIGHT_CLIP", "prefer": "energy", "dur": 0.5, "count": 4,
                "motion": "zoomin", "sfx": [{"kind": "$cut", "t": 0}]},
    "celebrate": {"purpose": "អបអរ", "placeholder": "BEST_MOMENT", "dur": 1.5, "motion": "bounce",
                  "sfx": [{"kind": "pop", "t": 0}], "overlays": [{"kind": "$celebrate", "t": 0}]},
    "titlecard": {"purpose": "ផ្ទាំងអក្សរ", "special": "card", "dur": 1.5,
                  "texts": [{"text": "{{SUBTITLE}}", "style": "$text", "t": 0.1}], "sfx": [{"kind": "$cut", "t": 0}]},
    "logo": {"purpose": "Logo", "placeholder": "LOGO", "dur": 1.5, "motion": "bounce", "fit": "fit",
             "sfx": [{"kind": "pop", "t": 0.05}]},
    "product": {"purpose": "បង្ហាញផលិតផល", "placeholder": "BEST_MOMENT", "prefer": "photo", "dur": 1.5,
                "motion": "productzoom", "texts": [{"text": "{{SUBTITLE}}", "style": "lower", "t": 0.3}],
                "sfx": [{"kind": "$cut", "t": 0}]},
    "quote": {"purpose": "សម្តីអតិថិជន", "placeholder": "HIGHLIGHT_CLIP", "prefer": "loud", "dur": 2.4,
              "motion": "drift", "volume": 1.0, "texts": [{"text": "{{SUBTITLE}}", "style": "lower", "t": 0.3}]},
    "cta": {"purpose": "Call to action", "special": "card", "dur": 1.8,
            "texts": [{"text": "{{CTA}}", "style": "cta", "t": 0.1}], "sfx": [{"kind": "ding", "t": 0.1}]},
    "ending": {"purpose": "បញ្ចប់", "placeholder": "ENDING_SCENE", "dur": 1.8, "motion": "zoomout",
               "texts": [{"text": "{{ENDING}}", "style": "$text", "t": 0.4}]},
}

# (id, English name, Khmer name, description, plan, style overrides, text defaults, featured)
_LIB: dict[str, list[tuple]] = {
    "comedy": [
        ("funny_moments", "Funny Moments", "ពេលវេលាកំប្លែង", "កាត់លឿន Zoom ប្រតិកម្ម Freeze និង SFX កំប្លែង",
         ["intro", "funny", "reaction", "moment", "freeze", "funny", "reaction", "ending"], {}, {"TITLE": "ពេលវេលាកំប្លែង 😂"}, True),
        ("epic_reactions", "Epic Funny Reactions", "ប្រតិកម្មកំប្លែង", "ផ្តោតលើទឹកមុខ/ប្រតិកម្ម ជាមួយ Zoom ខ្លាំង",
         ["intro", "reaction", "freeze", "reaction", "slam", "reaction", "ending"], {"motion": 1.3}, {"TITLE": "ប្រតិកម្មអស្ចារ្យ"}, False),
        ("meme_video", "Meme Video", "វីដេអូ Meme", "អក្សរ Meme ខាងលើ Freeze frame និងសំឡេង Pop",
         ["intro", "funny", "freeze", "funny", "freeze", "ending"], {"text_style": "meme"}, {"TITLE": "ពេលអ្នក..."}, False),
        ("funny_zoom", "Funny Zoom Reaction", "Zoom ប្រតិកម្ម", "Zoom ចូលភ្លាមៗលើប្រតិកម្មនីមួយៗ",
         ["moment", "reaction", "moment", "reaction", "moment", "reaction", "ending"], {"motion": 1.5}, {"TITLE": "មើលទឹកមុខ!"}, False),
        ("unexpected", "Unexpected Moments", "រឿងមិននឹកស្មាន", "ចាប់ផ្តើមស្ងប់ រួច Freeze ហើយផ្ទុះ",
         ["calm", "calm", "freeze", "slam", "reaction", "ending"], {}, {"TITLE": "រង់ចាំមើលចុងក្រោយ..."}, False),
        ("comedy_compilation", "Comedy Compilation", "បណ្តុំរឿងកំប្លែង", "Montage ឈុតកំប្លែងច្រើន",
         ["intro", "montage", "funny", "montage", "reaction", "ending"], {}, {"TITLE": "រឿងកំប្លែងប្រចាំសប្តាហ៍"}, False),
        ("funny_friends", "Funny Friends", "មិត្តភក្តិកំប្លែង", "ឈុតក្រុមមិត្តភក្តិ និងប្រតិកម្ម",
         ["intro", "group", "funny", "group", "reaction", "ending"], {}, {"TITLE": "មិត្តភក្តិឆ្កួតៗ"}, False),
        ("fail_moments", "Fail Moments", "ពេលបរាជ័យ", "សកម្មភាព → Freeze → ផ្ទុះ Impact",
         ["intro", "action", "freeze", "slam", "reaction", "ending"], {}, {"TITLE": "Fail ប្រចាំថ្ងៃ"}, False),
        ("dramatic_funny", "Dramatic Funny Scene", "កំប្លែងបែបល្ខោន", "Slow motion ដ៏ធ្ងន់ធ្ងរ សម្រាប់រឿងតូចតាច",
         ["intro", "slowmo", "freeze", "slam", "reaction", "ending"], {"look": "Dramatic"}, {"TITLE": "រឿងធំ... (មិនមែនទេ)"}, False),
        ("cartoon_reaction", "Cartoon Reaction", "ប្រតិកម្មតុក្កតា", "ចលនាលោត Bounce និងសំឡេង Pop",
         ["intro", ("funny", {"motion": "bounce"}), ("reaction", {"motion": "bounce"}), "freeze", "funny", "ending"],
         {"sfx_hit": "pop"}, {"TITLE": "បូម! 💥"}, False),
    ],
    "fun": [
        ("daily_vlog", "Daily Fun Vlog", "Vlog ប្រចាំថ្ងៃ", "Vlog រីករាយ ជាមួយកាលបរិច្ឆេទ និងទីកន្លែង",
         ["intro", ("titlecard", {"texts": [{"text": "{{DATE}} · {{LOCATION}}", "style": "lower", "t": 0.1}]}),
          "moment", "moment", "group", "moment", "ending"], {}, {"TITLE": "មួយថ្ងៃរបស់ខ្ញុំ"}, True),
        ("friends_adventure", "Friends Adventure", "ដំណើរផ្សងព្រេងមិត្តភក្តិ", "ក្រុម + សកម្មភាព + Montage",
         ["intro", "group", "action", "montage", "group", "ending"], {}, {"TITLE": "ដំណើរផ្សងព្រេង"}, False),
        ("travel_highlights", "Travel Highlights", "ដំណើរកម្សាន្ត", "ទេសភាព Montage និងទីកន្លែង",
         ["intro", ("titlecard", {"texts": [{"text": "{{LOCATION}}", "style": "$text", "t": 0.1}]}),
          "calm", "moment", "montage", "calm", "ending"], {"aspect": "16:9"}, {"TITLE": "ដំណើរកម្សាន្ត"}, True),
        ("weekend_activities", "Weekend Activities", "ចុងសប្តាហ៍", "សកម្មភាពចុងសប្តាហ៍រហ័សៗ",
         ["intro", "moment", "montage", "group", "moment", "ending"], {}, {"TITLE": "ចុងសប្តាហ៍នេះ"}, False),
        ("party_moments", "Party Moments", "ពិធីជប់លៀង", "Confetti និង Montage តាមចង្វាក់",
         ["intro", "celebrate", "montage", "group", "celebrate", "ending"], {}, {"TITLE": "ពេលជប់លៀង 🎉"}, False),
        ("lifestyle_montage", "Lifestyle Montage", "Lifestyle", "ចលនារលូន ស្ទីល Lifestyle",
         ["intro", "calm", "moment", "montage", "calm", "ending"], {"motion": 0.8}, {"TITLE": "Lifestyle"}, False),
        ("social_reel", "Social Media Reel", "Reel បណ្តាញសង្គម", "Reel ខ្លី កាត់តាមចង្វាក់ភ្លេង",
         ["intro", "montage", "best", "montage", "ending"], {"cut": 0.9}, {"TITLE": "មើលរហូតដល់ចប់!"}, True),
        ("fun_challenge", "Fun Challenge", "ការប្រកួតកម្សាន្ត", "Challenge: ចាប់ផ្តើម → សកម្មភាព → លទ្ធផល",
         ["intro", ("titlecard", {"texts": [{"text": "ការប្រកួត!", "style": "$text", "t": 0.1}]}),
          "action", "reaction", "best", "ending"], {}, {"TITLE": "Challenge ថ្ងៃនេះ"}, False),
        ("group_activities", "Group Activities", "សកម្មភាពក្រុម", "ផ្តោតលើឈុតក្រុម",
         ["intro", "group", "montage", "group", "best", "ending"], {}, {"TITLE": "ក្រុមយើង"}, False),
        ("energetic_montage", "Energetic Montage", "Montage ស្វាហាប់", "Montage លឿនបំផុត តាមចង្វាក់",
         ["intro", "montage", "montage", "best", "montage", "ending"], {"cut": 0.8}, {"TITLE": "ថាមពលពេញ!"}, False),
    ],
    "memories": [
        ("beautiful_memories", "Beautiful Memories", "អនុស្សាវរីយ៍ដ៏ស្រស់ស្អាត", "រូបថត និងវីដេអូ ជាមួយ Light leak ទន់ភ្លន់",
         ["intro", "photo", "photo", "calm", "photo", "slowmo", "ending"], {}, {"TITLE": "អនុស្សាវរីយ៍ដ៏ស្រស់ស្អាត"}, True),
        ("family_memories", "Family Memories", "អនុស្សាវរីយ៍គ្រួសារ", "ឈុតគ្រួសារ តាមលំដាប់ពេលវេលា",
         ["intro", "group", "photo", "photo", "calm", "group", "ending"], {}, {"TITLE": "គ្រួសារជាទីស្រឡាញ់"}, False),
        ("friends_forever", "Friends Forever", "មិត្តភាពជារៀងរហូត", "មិត្តភក្តិ ជាមួយ Slow motion",
         ["intro", "group", "photo", "moment", "group", "slowmo", "ending"], {}, {"TITLE": "មិត្តភាពជារៀងរហូត"}, False),
        ("childhood_memories", "Childhood Memories", "កុមារភាព", "ពណ៌ Vintage ដូចរូបថតចាស់",
         ["intro", "photo", "photo", "photo", "calm", "ending"], {"look": "Vintage"}, {"TITLE": "កាលពីក្មេង"}, False),
        ("special_moments", "Special Moments", "ពេលវេលាពិសេស", "ពេលល្អបំផុត និង Slow motion",
         ["intro", "best", "slowmo", "photo", "calm", "ending"], {}, {"TITLE": "ពេលវេលាពិសេស"}, False),
        ("travel_memories", "Travel Memories", "អនុស្សាវរីយ៍ដំណើរ", "ដំណើរកម្សាន្ត ជាមួយទីកន្លែង",
         ["intro", ("titlecard", {"texts": [{"text": "{{LOCATION}}", "style": "$text", "t": 0.1}]}),
          "calm", "photo", "moment", "ending"], {}, {"TITLE": "ដំណើរដែលមិនអាចបំភ្លេច"}, False),
        ("anniversary", "Anniversary Memories", "ខួបអាពាហ៍ពិពាហ៍", "កាលបរិច្ឆេទ រូបថត និង Slow motion",
         ["intro", ("titlecard", {"texts": [{"text": "{{DATE}}", "style": "$text", "t": 0.1}]}),
          "photo", "photo", "slowmo", "ending"], {}, {"TITLE": "ខួបនៃក្តីស្រឡាញ់"}, False),
        ("birthday_memories", "Birthday Memories", "អនុស្សាវរីយ៍ខួបកំណើត", "ខួបកំណើត ទន់ភ្លន់",
         ["intro", "photo", "celebrate", "photo", "slowmo", "ending"], {}, {"TITLE": "សួស្តីខួបកំណើត"}, False),
        ("emotional_story", "Emotional Story", "រឿងរ៉ាវរំជួលចិត្ត", "ល្បឿនយឺត Faded និងអក្សរស្រទន់",
         ["intro", "calm", "photo", "calm", "slowmo", "ending"], {"look": "Faded"}, {"TITLE": "រឿងរបស់យើង"}, False),
        ("cinematic_memory", "Cinematic Memory Film", "ខ្សែភាពយន្តអនុស្សាវរីយ៍", "ស្ទីល Film ពណ៌ Cinematic",
         ["intro", "calm", "slowmo", "calm", "best", "ending"], {"look": "Cinematic"}, {"TITLE": "អនុស្សាវរីយ៍"}, True),
    ],
    "happy": [
        ("happy_moments", "Happy Moments", "ពេលវេលារីករាយ", "Confetti Montage តាមចង្វាក់",
         ["intro", "celebrate", "moment", "montage", "best", "ending"], {}, {"TITLE": "ពេលវេលារីករាយ"}, True),
        ("birthday_celebration", "Birthday Celebration", "ពិធីខួបកំណើត", "ខួបកំណើត ជាមួយ Confetti",
         ["intro", ("titlecard", {"texts": [{"text": "សួស្តីខួបកំណើត!", "style": "$text", "t": 0.1}]}),
          "celebrate", "group", "slowmo", "celebrate", "ending"], {}, {"TITLE": "ខួបកំណើតរីករាយ 🎂"}, True),
        ("wedding", "Wedding Celebration", "ពិធីមង្គលការ", "ទន់ភ្លន់ ពណ៌កក់ក្តៅ និង Slow motion",
         ["intro", ("titlecard", {"texts": [{"text": "{{DATE}}", "style": "elegant", "t": 0.1}]}),
          "slowmo", "group", "calm", "best", "ending"], {"transition": "dissolve", "trans_dur": 0.7, "look": "Warm",
                                                         "text_style": "elegant", "cut": 1.8}, {"TITLE": "ពិធីមង្គលការ"}, False),
        ("family_gathering", "Family Gathering", "ជួបជុំគ្រួសារ", "ឈុតក្រុមគ្រួសារ",
         ["intro", "group", "moment", "group", "celebrate", "ending"], {}, {"TITLE": "ជួបជុំគ្រួសារ"}, False),
        ("graduation", "Graduation Day", "ថ្ងៃបញ្ចប់ការសិក្សា", "អបអរសាទរ ការបញ្ចប់ការសិក្សា",
         ["intro", ("titlecard", {"texts": [{"text": "សូមអបអរសាទរ!", "style": "$text", "t": 0.1}]}),
          "best", "group", "celebrate", "ending"], {}, {"TITLE": "ថ្ងៃបញ្ចប់ការសិក្សា 🎓"}, False),
        ("party_highlights", "Party Highlights", "Highlight ពិធីជប់លៀង", "Montage + Confetti",
         ["intro", "montage", "celebrate", "montage", "best", "ending"], {}, {"TITLE": "ពិធីជប់លៀង"}, False),
        ("festival", "Festival Memories", "ពិធីបុណ្យ", "ពិធីបុណ្យ ជាមួយទីកន្លែង",
         ["intro", ("titlecard", {"texts": [{"text": "{{LOCATION}}", "style": "$text", "t": 0.1}]}),
          "montage", "celebrate", "group", "ending"], {}, {"TITLE": "ពិធីបុណ្យ"}, False),
        ("joyful_friends", "Joyful Friends", "មិត្តភក្តិរីករាយ", "មិត្តភក្តិ + Confetti",
         ["intro", "group", "celebrate", "montage", "group", "ending"], {}, {"TITLE": "មិត្តភក្តិរីករាយ"}, False),
        ("celebration_recap", "Celebration Recap", "សង្ខេបពិធីអបអរ", "សង្ខេបលឿនៗ",
         ["intro", "montage", "best", "celebrate", "montage", "ending"], {}, {"TITLE": "សង្ខេបថ្ងៃនេះ"}, False),
        ("best_day_ever", "Best Day Ever", "ថ្ងៃល្អបំផុត", "ពេលល្អបំផុត Slow motion និង Confetti",
         ["intro", "best", "montage", "slowmo", "celebrate", "ending"], {}, {"TITLE": "ថ្ងៃល្អបំផុត!"}, False),
    ],
    "action": [
        ("epic_action", "Epic Action", "សកម្មភាពអស្ចារ្យ", "Slam Shake Flash និង Speed ramp",
         [("intro", {"motion": "slam"}), "action", "action", "slowmo", "action", "slam", "ending"], {}, {"TITLE": "EPIC"}, True),
        ("action_trailer", "Action Trailer", "Trailer សកម្មភាព", "ស្ទីល Trailer ភាពយន្ត",
         [("titlecard", {"texts": [{"text": "ឆាប់ៗនេះ...", "style": "title", "t": 0.1}]}), "action", "slam", "montage",
          "slowmo", ("titlecard", {"texts": [{"text": "{{TITLE}}", "style": "title", "t": 0.1}]}), "ending"],
         {"transition": "dip", "trans_dur": 0.3}, {"TITLE": "ភាគទី ១"}, True),
        ("fast_motion", "Fast Motion", "ល្បឿនលឿន", "វីដេអូលឿន ២ ដង តាមចង្វាក់",
         ["intro", "fast", "montage", "fast", "ending"], {}, {"TITLE": "លឿនបំផុត"}, False),
        ("dramatic_intro", "Dramatic Intro", "Intro បែបល្ខោន", "Slow motion រួច Impact ជាមួយចំណងជើង",
         ["calm", "slowmo", ("slam", {"texts": [{"text": "{{TITLE}}", "style": "title", "t": 0.05}]}), "ending"],
         {}, {"TITLE": "ចាប់ផ្តើម"}, False),
        ("fight_sequence", "Cinematic Fight Sequence", "ឈុតប្រយុទ្ធ", "Shake + Impact + Slow motion",
         ["intro", "action", "slam", "action", "slowmo", "slam", "ending"], {"motion": 1.4}, {"TITLE": "ការប្រយុទ្ធ"}, False),
        ("adventure_montage", "Adventure Montage", "ដំណើរផ្សងព្រេង", "ទេសភាព → សកម្មភាព → Montage",
         ["intro", "calm", "action", "montage", "best", "ending"], {}, {"TITLE": "ដំណើរផ្សងព្រេង"}, False),
        ("hero_intro", "Hero Introduction", "ណែនាំវីរបុរស", "Slow motion និងឈ្មោះលេចឡើងជាមួយ Impact",
         ["slowmo", "calm", ("slam", {"texts": [{"text": "{{TITLE}}", "style": "title", "t": 0.05}]}), "best", "ending"],
         {}, {"TITLE": "ឈ្មោះវីរបុរស"}, False),
        ("transformation", "Epic Transformation", "ការផ្លាស់ប្តូរ", "មុន → Freeze → ក្រោយ",
         ["intro", ("freeze", {"texts": [{"text": "មុន", "style": "caption", "t": 0.05}]}), "slam",
          ("best", {"texts": [{"text": "ក្រោយ", "style": "caption", "t": 0.1}]}), "ending"], {}, {"TITLE": "ការផ្លាស់ប្តូរ"}, False),
        ("intense_highlight", "Intense Highlight", "Highlight ខ្លាំង", "Montage + Slam ជាប់ៗគ្នា",
         ["montage", "slam", "action", "montage", "slowmo", "ending"], {"cut": 0.8}, {"TITLE": "Highlight"}, False),
        ("cinematic_ending", "Cinematic Ending", "ចុងបញ្ចប់ Cinematic", "បញ្ចប់យឺតៗ ពណ៌ Cinematic",
         ["calm", "slowmo", "calm", ("ending", {"dur": 2.6})], {"look": "Cinematic", "transition": "dissolve",
                                                               "trans_dur": 0.8, "cut": 1.6}, {"ENDING": "ចប់"}, False),
    ],
    "business": [
        ("product_ad", "Product Advertisement", "ពាណិជ្ជកម្មផលិតផល", "Logo → ផលិតផល Zoom → Call-to-action",
         ["logo", "product", "product", "best", "cta"], {}, {"TITLE": "ផលិតផលថ្មី", "SUBTITLE": "គុណភាពខ្ពស់"}, True),
        ("business_intro", "Business Introduction", "ណែនាំអាជីវកម្ម", "ណែនាំក្រុមហ៊ុន និងក្រុមការងារ",
         ["logo", "intro", "moment", "group", "calm", "cta"], {}, {"TITLE": "ក្រុមហ៊ុនរបស់យើង"}, False),
        ("promo_reel", "Promotional Reel", "Reel ផ្សព្វផ្សាយ", "Reel បញ្ឈរ សម្រាប់ Facebook/TikTok",
         ["intro", "montage", "product", "cta"], {"aspect": "9:16", "cut": 1.5, "fit": "fill"}, {"TITLE": "ការផ្តល់ជូនពិសេស"}, True),
        ("brand_story", "Brand Story", "រឿងរ៉ាវម៉ាក", "រឿងរ៉ាវម៉ាក ទន់ភ្លន់",
         ["logo", "calm", ("titlecard", {"texts": [{"text": "{{SUBTITLE}}", "style": "elegant", "t": 0.1}]}),
          "moment", "group", "cta"], {"text_style": "elegant"}, {"TITLE": "រឿងរ៉ាវរបស់យើង"}, False),
        ("product_showcase", "Product Showcase", "បង្ហាញផលិតផល", "ផលិតផល ៣ ឈុត ជាមួយ Product zoom",
         ["intro", "product", "product", "product", "cta"], {}, {"TITLE": "ផលិតផលរបស់យើង"}, False),
        ("sale_announcement", "Sale Announcement", "ប្រកាសបញ្ចុះតម្លៃ", "បញ្ចុះតម្លៃ Impact ខ្លាំង",
         [("titlecard", {"texts": [{"text": "បញ្ចុះតម្លៃ ៥០%", "style": "cta", "t": 0.1}]}), "product", "slam", "product", "cta"],
         {"look": "Vivid", "sfx_hit": "boom"}, {"TITLE": "បញ្ចុះតម្លៃធំ", "CTA": "ទិញឥឡូវនេះ!"}, False),
        ("store_intro", "Store Introduction", "ណែនាំហាង", "ហាង ទីតាំង និង Call-to-action",
         ["logo", "intro", "group", "moment", ("titlecard", {"texts": [{"text": "📍 {{LOCATION}}", "style": "lower", "t": 0.1}]}),
          "cta"], {}, {"TITLE": "ហាងរបស់យើង"}, False),
        ("service_promo", "Service Promotion", "ផ្សព្វផ្សាយសេវាកម្ម", "សេវាកម្ម + ចំណុចលេចធ្លោ",
         ["intro", "moment", "product", "moment", "cta"], {}, {"TITLE": "សេវាកម្មរបស់យើង"}, False),
        ("testimonial", "Customer Testimonial", "សម្តីអតិថិជន", "រក្សាសំឡេងដើម សម្តីអតិថិជន",
         ["logo", "quote", "quote", "cta"], {"orig_audio": 1.0, "music_volume": 0.2},
         {"TITLE": "អតិថិជនរបស់យើងនិយាយថា", "SUBTITLE": "ឈ្មោះអតិថិជន"}, False),
        ("presentation", "Professional Presentation", "បទបង្ហាញវិជ្ជាជីវៈ", "ផ្ទាំងចំណងជើង + ឈុតស្ងប់",
         [("titlecard", {"texts": [{"text": "{{TITLE}}", "style": "title", "t": 0.1}]}), "moment", "calm", "moment", "cta"],
         {"motion": 0.5}, {"TITLE": "បទបង្ហាញ"}, False),
    ],
}


def _say(text: str, style: str = "caption", t: float = 0.05) -> dict[str, Any]:
    return {"texts": [{"text": text, "style": style, "t": t}]}


def _card(text: str, style: str = "$text") -> tuple:
    return ("titlecard", _say(text, style, 0.1))


# popular short-video formats (generic formats, not any creator's videos), all vertical
_LIB["trend"] = [
    ("pov", "POV", "POV (ទស្សនៈ)", "ប្រយោគ “POV: …” ធំៗខាងលើ → ឈុតសកម្មភាព → ប្រតិកម្ម",
     [("intro", _say("POV: {{TITLE}}", "meme", 0.05)), "moment", "funny", "reaction", "best", "ending"], {},
     {"TITLE": "អ្នកភ្លេចធ្វើកិច្ចការផ្ទះ 😅"}, True),
    ("before_after", "Before / After", "មុន / ក្រោយ", "មុន → Freeze → Impact → ក្រោយ (Transformation)",
     ["intro", ("freeze", _say("មុន 👇")), "slam", ("best", _say("ក្រោយ ✨", "caption", 0.1)), "slowmo", "ending"], {},
     {"TITLE": "មើលការផ្លាស់ប្តូរ!"}, True),
    ("three_tips", "3 Tips", "គន្លឹះ ៣ យ៉ាង", "Hook → គន្លឹះ ១-២-៣ មានលេខធំៗ → Follow",
     [_card("{{TITLE}}"), ("moment", _say("១")), ("moment", _say("២")), ("best", _say("៣")),
      ("cta", _say("{{CTA}}", "cta", 0.1))], {"cut": 1.8},
     {"TITLE": "គន្លឹះ ៣ យ៉ាងដែលអ្នកត្រូវដឹង", "CTA": "Follow ដើម្បីមើលបន្ថែម!"}, True),
    ("top5", "Top 5 Countdown", "Top 5 រាប់ថយក្រោយ", "#5 → #1 ឈុតល្អបំផុតនៅចុងក្រោយ",
     [_card("{{TITLE}}"), ("moment", _say("#5")), ("moment", _say("#4")), ("moment", _say("#3")), ("moment", _say("#2")),
      ("best", _say("#1 🏆")), "ending"], {"cut": 1.6}, {"TITLE": "Top 5 កន្លែងត្រូវទៅ"}, False),
    ("day_in_life", "Day in My Life", "មួយថ្ងៃរបស់ខ្ញុំ", "ព្រឹក → ថ្ងៃ → ល្ងាច ជាមួយកាលបរិច្ឆេទ",
     ["intro", ("moment", _say("ពេលព្រឹក ☀️ {{DATE}}", "lower")), "montage", ("moment", _say("ពេលថ្ងៃ", "lower")), "group",
      ("calm", _say("ពេលល្ងាច 🌙", "lower")), "ending"], {"cut": 1.3}, {"TITLE": "មួយថ្ងៃរបស់ខ្ញុំ"}, True),
    ("photo_dump", "Photo Dump", "Photo Dump", "រូបថតច្រើនកាត់លឿនតាមចង្វាក់ភ្លេង",
     ["intro", ("photo", {"count": 3}), "montage", ("photo", {"count": 3}), "ending"], {"cut": 0.7, "fit": "fill"},
     {"TITLE": "ខែនេះ 📸"}, False),
    ("storytime", "Storytime", "និទានរឿងពិត", "និយាយផ្ទាល់កាមេរ៉ា (រក្សាសំឡេងដើម) + Freeze ពេលសំខាន់",
     [("intro", _say("{{TITLE}}", "kinetic", 0.1)), "quote", "calm", ("freeze", _say("ហើយបន្ទាប់មក...")), "quote", "ending"],
     {"orig_audio": 1.0, "music_volume": 0.15, "cut": 2.0}, {"TITLE": "រឿងពិតដែលខ្ញុំមិនដែលប្រាប់អ្នកណា"}, False),
    ("expect_reality", "Expectation vs Reality", "ការរំពឹងទុក vs ការពិត", "ការរំពឹងទុកស្អាតៗ → ការពិតកំប្លែង",
     [_card("ការរំពឹងទុក ✨"), "calm", "best", _card("ការពិត 😅"), "funny", "reaction", "ending"],
     {"sfx_hit": "boom"}, {"TITLE": "ការរំពឹងទុក vs ការពិត"}, False),
    ("unboxing", "Unboxing", "បើកប្រអប់ (Unboxing)", "បើកប្រអប់ → ផលិតផល Zoom → ប្រតិកម្ម → តំណទិញ",
     [("intro", _say("{{TITLE}}", "kinetic", 0.1)), "moment", "product", "product", "reaction",
      ("cta", _say("{{CTA}}", "cta", 0.1))], {"cut": 1.5}, {"TITLE": "Unboxing ផលិតផលថ្មី 📦", "CTA": "តំណទិញនៅក្នុង Bio"}, True),
    ("quick_recipe", "30s Recipe", "រូបមន្តម្ហូប ៣០ វិនាទី", "គ្រឿងផ្សំ → ជំហាន ១-២-៣ → ម្ហូបរួចរាល់",
     [_card("{{TITLE}}"), ("photo", _say("គ្រឿងផ្សំ", "lower")), ("moment", _say("ជំហាន ១")), ("moment", _say("ជំហាន ២")),
      ("moment", _say("ជំហាន ៣")), ("best", _say("រួចរាល់! 😋")), "ending"], {"cut": 1.4, "look": "Warm"},
     {"TITLE": "ធ្វើម្ហូបក្នុង ៣០ វិនាទី"}, False),
    ("glow_up", "Glow Up", "Glow Up", "រូបចាស់ → Slow motion → ឥឡូវនេះ ✨",
     [("photo", _say("កាលពីមុន")), "freeze", ("slowmo", _say("ឥឡូវនេះ ✨", "caption", 0.3)), "celebrate", "ending"], {},
     {"TITLE": "Glow Up ✨"}, False),
    ("grwm", "Get Ready With Me", "រៀបចំខ្លួនជាមួយខ្ញុំ", "ជំហានរៀបចំខ្លួនលឿនៗ → Look ចុងក្រោយ Slow motion",
     [("intro", _say("{{TITLE}}", "kinetic", 0.1)), "montage", "moment", "montage", "slowmo", "ending"], {"cut": 1.0},
     {"TITLE": "រៀបចំខ្លួនជាមួយខ្ញុំ 💄"}, False),
]

# Khmer and international festivals / shopping days (see EVENTS for when they are suggested)
_LIB["season"] = [
    ("khmer_new_year", "Khmer New Year", "ចូលឆ្នាំខ្មែរ", "ជូនពរឆ្នាំថ្មី · លេងល្បែងប្រជាប្រិយ · គ្រួសារ",
     [_card("សួស្តីឆ្នាំថ្មី", "elegant"), "group", "celebrate", "montage", "group", ("ending", _say("{{ENDING}}", "elegant", 0.2))],
     {"look": "Warm"}, {"TITLE": "រីករាយបុណ្យចូលឆ្នាំខ្មែរ", "ENDING": "សូមជូនពរឱ្យមានសុខភាពល្អ និងសំណាងល្អ"}, True),
    ("pchum_ben", "Pchum Ben", "បុណ្យភ្ជុំបិណ្ឌ", "ទៅវត្ត · ឧទ្ទិសកុសល · ជួបជុំគ្រួសារ (ទន់ភ្លន់)",
     [_card("{{TITLE}}", "elegant"), "calm", "group", "photo", "calm", ("ending", _say("{{ENDING}}", "elegant", 0.2))],
     {"transition": "dissolve", "trans_dur": 0.8, "cut": 2.2, "text_style": "elegant", "overlay_celebrate": "leak",
      "beat_sync": False, "look": "Warm", "music_label": "Emotional / Piano", "sfx_cut": None},
     {"TITLE": "បុណ្យភ្ជុំបិណ្ឌ", "ENDING": "សូមឧទ្ទិសកុសលដល់ដូនតា"}, False),
    ("water_festival", "Water Festival", "បុណ្យអុំទូក", "ប្រណាំងទូក · បណ្តែតប្រទីប · កាំជ្រួច",
     [_card("{{TITLE}}"), "action", "montage", "slam", "celebrate", "ending"], {"look": "Vivid", "sfx_hit": "boom"},
     {"TITLE": "បុណ្យអុំទូក បណ្តែតប្រទីប និងសំពះព្រះខែ"}, False),
    ("valentine", "Valentine's Day", "ថ្ងៃបុណ្យនៃក្តីស្រឡាញ់", "រូបគូស្នេហ៍ · Slow motion · Light leak",
     [_card("{{TITLE}}", "elegant"), "photo", "slowmo", "photo", "calm", ("ending", _say("{{ENDING}}", "elegant", 0.2))],
     {"transition": "dissolve", "trans_dur": 0.7, "cut": 1.9, "text_style": "elegant", "look": "Warm", "beat_sync": False,
      "overlay_memory": "leak", "music_label": "Emotional / Piano"}, {"TITLE": "Happy Valentine's Day 💕", "ENDING": "ស្រឡាញ់អ្នកជានិច្ច"}, False),
    ("mega_sale", "Mega Sale 11.11 / 12.12", "បញ្ចុះតម្លៃធំ 11.11 / 12.12", "Countdown → ផលិតផល → តម្លៃ → ទិញឥឡូវ",
     [_card("{{TITLE}}", "cta"), ("product", _say("{{SUBTITLE}}", "lower", 0.3)), "slam", ("product", {"texts": []}),
      ("product", {"texts": []}),
      ("cta", _say("{{CTA}}", "cta", 0.1))], {"look": "Vivid", "sfx_hit": "boom", "cut": 1.3},
     {"TITLE": "12.12 បញ្ចុះតម្លៃរហូតដល់ ៥០%", "SUBTITLE": "តែថ្ងៃនេះប៉ុណ្ណោះ", "CTA": "ទិញឥឡូវនេះ!"}, True),
    ("christmas", "Christmas", "បុណ្យណូអែល", "ពន្លឺ · អំណោយ · Confetti",
     [_card("{{TITLE}}"), "moment", "celebrate", "photo", "group", "ending"], {"look": "Warm"},
     {"TITLE": "Merry Christmas 🎄"}, False),
    ("new_year", "Happy New Year", "ឆ្នាំសកលថ្មី", "សង្ខេបឆ្នាំចាស់ → Countdown → កាំជ្រួច",
     [_card("{{TITLE}}"), "montage", "photo", "montage", _card("3 · 2 · 1", "title"), "celebrate", "ending"], {},
     {"TITLE": "សួស្តីឆ្នាំថ្មី 🎆"}, True),
    ("chinese_new_year", "Chinese New Year", "ចូលឆ្នាំចិន", "ពណ៌ក្រហម · អាំងប៉ាវ · គ្រួសារ",
     [_card("{{TITLE}}"), "group", "celebrate", "moment", "group", "ending"], {"look": "Vivid"},
     {"TITLE": "សួស្តីឆ្នាំថ្មី 🧧 សុខសប្បាយ ហុកឡាក់"}, False),
    ("womens_day", "Women's Day", "ទិវានារីអន្តរជាតិ", "ផ្តល់កិត្តិយសដល់ស្ត្រី · រូបថត · អក្សរស្រទន់",
     [_card("{{TITLE}}", "elegant"), "photo", "calm", "photo", "slowmo", "ending"],
     {"text_style": "elegant", "transition": "dissolve", "trans_dur": 0.6, "cut": 1.8, "beat_sync": False},
     {"TITLE": "ទិវានារីអន្តរជាតិ ៨ មីនា 🌷"}, False),
    ("children_day", "Children's Day", "ទិវាកុមារអន្តរជាតិ", "កុមារ · ល្បែង · សើច · Confetti",
     [_card("{{TITLE}}"), "funny", "celebrate", "group", "moment", "ending"], {"look": "Bright"},
     {"TITLE": "ទិវាកុមារអន្តរជាតិ ១ មិថុនា 🎈"}, False),
]

DEFAULT_TEXTS = {"TITLE": "ចំណងជើង", "SUBTITLE": "", "DATE": "", "LOCATION": "", "CTA": "ទាក់ទងមកយើងឥឡូវនេះ!",
                 "ENDING": "សូមអរគុណ"}


def _expand_plan(plan: list) -> list[dict[str, Any]]:
    scenes = []
    for item in plan:
        name, over = (item, {}) if isinstance(item, str) else item
        sc = copy.deepcopy(KINDS[name])
        sc["kind"] = name
        sc.update(copy.deepcopy(over))
        scenes.append(sc)
    return scenes


def builtin_templates() -> list[dict[str, Any]]:
    out = []
    for cat, items in _LIB.items():
        meta = CATEGORIES[cat]
        for tid, en, km, desc, plan, style, texts, featured in items:
            st = {**meta["style"], **style}
            t = {
                "schema": SCHEMA, "id": f"{cat}.{tid}", "version": "1.0", "builtin": True, "featured": featured,
                "name": km, "name_en": en, "category": cat, "description": desc,
                "tags": [cat] + (["cinematic"] if cat in ("action", "memories") or st.get("look") == "Cinematic" else []),
                "timing": "relative", "settings": {"aspect": st["aspect"], "fps": 30},
                "style": st, "variations": copy.deepcopy(meta["variations"]),
                "texts": {**DEFAULT_TEXTS, **texts}, "scenes": _expand_plan(plan),
                "audio": {"music": "BACKGROUND_MUSIC"},
            }
            t["settings"]["duration"] = round(natural_duration(t), 1)
            out.append(t)
    return out


# ------------------------------------------------------------------ validation
def validate_template(t: dict[str, Any]) -> list[str]:
    """Return a list of problems (empty = valid)."""
    errs = []
    if t.get("schema") != SCHEMA:
        errs.append(f"schema must be {SCHEMA}")
    for k in ("id", "name", "category", "scenes"):
        if not t.get(k):
            errs.append(f"missing '{k}'")
    if t.get("timing") not in ("relative", "absolute"):
        errs.append("timing must be 'relative' or 'absolute'")
    if (t.get("settings") or {}).get("aspect") not in ASPECTS:
        errs.append("settings.aspect must be one of " + ", ".join(ASPECTS))
    for i, sc in enumerate(t.get("scenes") or []):
        where = f"scene {i + 1}"
        try:
            if float(sc.get("dur", 0)) <= 0:
                errs.append(f"{where}: dur must be > 0")
        except (TypeError, ValueError):
            errs.append(f"{where}: bad dur")
        ph = sc.get("placeholder")
        if ph and ph not in PLACEHOLDERS and not re.fullmatch(r"MEDIA_\d+", ph):
            errs.append(f"{where}: unknown placeholder {ph}")
        if not ph and sc.get("special") not in ("freeze", "card"):
            errs.append(f"{where}: needs a placeholder or special")
        if sc.get("motion") and sc["motion"] not in MOTIONS:
            errs.append(f"{where}: unknown motion {sc['motion']}")
        tr = sc.get("transition")
        if tr and (tr.get("type") not in TRANSITIONS):
            errs.append(f"{where}: unknown transition")
        for s in sc.get("sfx") or []:
            if s.get("kind") not in SFX_KINDS and not str(s.get("kind", "")).startswith("$"):
                errs.append(f"{where}: unknown sfx {s.get('kind')}")
        for o in sc.get("overlays") or []:
            if o.get("kind") not in OVERLAYS and not str(o.get("kind", "")).startswith("$"):
                errs.append(f"{where}: unknown overlay {o.get('kind')}")
    if t.get("style", {}).get("transition", "none") not in TRANSITIONS:
        errs.append("style.transition unknown")
    if len(json.dumps(t)) > 2_000_000:
        errs.append("template too large")
    return errs


# ------------------------------------------------------------------ style + shot plan
def resolve_style(t: dict[str, Any], variation: str | None, opts: dict[str, Any]) -> dict[str, Any]:
    base = CATEGORIES.get(t.get("category"), {}).get("style", {})
    st = {**base, **(t.get("style") or {})}
    for v in t.get("variations") or []:
        if v.get("id") == variation:
            st.update(v.get("style") or {})
    for k in ("transition", "trans_dur", "look", "motion", "font", "music_volume", "orig_audio", "sfx_volume",
              "beat_sync", "fit", "text_style"):
        if opts.get(k) not in (None, ""):
            st[k] = opts[k]
    if opts.get("sfx") is False:
        st["sfx_off"] = True
    if opts.get("overlays") is False:
        st["overlays_off"] = True
    return st


def natural_duration(t: dict[str, Any], st: dict[str, Any] | None = None) -> float:
    st = st or {**CATEGORIES.get(t.get("category"), {}).get("style", {}), **(t.get("style") or {})}
    k = float(st.get("cut", 1.5)) if t.get("timing") == "relative" else 1.0
    return sum(float(s.get("dur", 1)) * k * int(s.get("count", 1)) for s in t["scenes"])


def plan_shots(t: dict[str, Any], st: dict[str, Any], opts: dict[str, Any]) -> list[dict[str, Any]]:
    """Template scenes -> concrete shots (montage expanded, durations in seconds)."""
    k = float(st.get("cut", 1.5)) if t.get("timing") == "relative" else 1.0
    pace = max(0.4, min(2.5, float(opts.get("pace", 1.0) or 1.0)))  # editing speed: >1 = faster cuts
    nat = natural_duration(t, st) / pace
    target = float(opts.get("duration") or 0)
    scale = (target / nat) if target > 1 else 1.0
    shots = []
    for si, sc in enumerate(t["scenes"]):
        for j in range(int(sc.get("count", 1))):
            sh = copy.deepcopy(sc)
            sh.pop("count", None)
            sh["scene"] = si
            sh["dur0"] = float(sc.get("dur", 1)) * k
            sh["dur"] = max(0.35, sh["dur0"] / pace * scale)
            sp = sc.get("speed", 1)
            if isinstance(sp, str) and sp.startswith("$"):
                sp = st.get(sp[1:], 1)
            sh["speed"] = float(sp or 1)
            if j > 0:  # montage: only the first shot carries the scene's text
                sh["texts"] = []
            ph = sh.get("placeholder")
            if ph:
                sh["prefer"] = sh.get("prefer") or PLACEHOLDERS.get(ph, {}).get("prefer", "any")
            shots.append(sh)
    return shots


# ------------------------------------------------------------------ media analysis
def _ff_raw(args: list[str], timeout: int = 900) -> bytes:
    return subprocess.run(["ffmpeg", "-v", "error", *args], capture_output=True, timeout=timeout).stdout


def analyze_file(path: Path, kind: str, duration: float) -> dict[str, Any]:
    """Motion (frame difference), loudness and scene cuts per 0.5 s; brightness; alpha for images."""
    res: dict[str, Any] = {"v": 2, "kind": kind, "duration": float(duration or 0), "step": STEP,
                           "motion": [], "audio": [], "cuts": []}
    if kind == "image":
        from PIL import Image
        with Image.open(path) as im:
            res["width"], res["height"] = im.size
            alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
            if alpha:
                a = np.asarray(im.convert("RGBA"))[..., 3]
                alpha = bool((a < 250).mean() > 0.02)
            res["alpha"] = bool(alpha)
            res["brightness"] = float(np.asarray(im.convert("L").resize((64, 36))).mean() / 255)
        return res
    if kind == "video":
        raw = _ff_raw(["-i", str(path), "-t", "1800", "-vf", "fps=4,scale=64:36,format=gray", "-f", "rawvideo", "-"])
        fr = np.frombuffer(raw, np.uint8)
        n = fr.size // (64 * 36)
        if n > 1:
            fr = fr[: n * 64 * 36].reshape(n, 36, 64).astype(np.float32)
            d = np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2)) / 255
            d = np.concatenate([[d[0]], d])
            bins = int(math.ceil(n / 2))
            res["motion"] = [round(float(d[i * 2:(i + 1) * 2].mean()), 4) for i in range(bins)]
            thr = max(0.12, float(d.mean() + 4 * d.std()))
            res["cuts"] = [round(i / 4, 2) for i in np.nonzero(d > thr)[0].tolist()]
            res["brightness"] = float(fr.mean() / 255)
    raw = _ff_raw(["-i", str(path), "-t", "1800", "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"])
    a = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    if a.size >= 4000:
        n = a.size // 4000
        rms = np.sqrt((a[: n * 4000].reshape(n, 4000) ** 2).mean(axis=1) + 1e-10)
        res["audio"] = [round(float(20 * np.log10(r)), 1) for r in rms]
    return res


def beats(path: Path) -> dict[str, Any]:
    """Beat times + tempo of a music file (librosa)."""
    import librosa
    y, sr = librosa.load(str(path), sr=22050, mono=True, duration=900)
    tempo, frames = librosa.beat.beat_track(y=y, sr=sr)
    times = librosa.frames_to_time(frames, sr=sr).tolist()
    onset = librosa.onset.onset_strength(y=y, sr=sr)
    strength = [float(onset[min(f, onset.size - 1)]) for f in frames] if len(frames) else []
    top = float(np.percentile(strength, 75)) if strength else 0
    return {"tempo": float(np.atleast_1d(tempo)[0]), "beats": [round(x, 3) for x in times],
            "strong": [round(t_, 3) for t_, s in zip(times, strength) if s >= top], "duration": len(y) / sr}


def media_profile(media: dict[str, Any], analyses: dict[str, Any]) -> dict[str, Any]:
    vis = [m for m in media.values() if m.get("kind") in ("video", "image")]
    vids = [m for m in vis if m["kind"] == "video"]
    motion, loud = [], 0
    for m in vids:
        an = analyses.get(m["id"]) or {}
        if an.get("motion"):
            motion.append(float(np.mean(an["motion"])))
        au = an.get("audio") or []
        if au:
            med = float(np.median(au))
            loud += sum(1 for x in au if x > -30 and x > med + 10)
    land = sum(1 for m in vis if (m.get("width") or 1) >= (m.get("height") or 1))
    logos = sum(1 for m in vis if m["kind"] == "image" and
                ((analyses.get(m["id"]) or {}).get("alpha") or "logo" in (m.get("name") or "").lower()))
    music = [m for m in media.values() if m.get("kind") == "audio" and not m.get("gen") and not m.get("tts")]
    tempo = None
    for m in music:
        b = (analyses.get(m["id"]) or {}).get("beats")
        if b:
            tempo = b.get("tempo")
            break
    return {
        "n_visual": len(vis), "n_video": len(vids), "n_photo": len(vis) - len(vids),
        "footage_s": round(sum(float(m.get("duration") or 0) for m in vids), 1),
        "motion": round(min(1.0, float(np.mean(motion)) / 0.06), 3) if motion else 0.0,
        "loud_peaks": loud, "landscape": land, "portrait": len(vis) - land,
        "music": len(music), "tempo": tempo, "logos": logos,
    }


# ------------------------------------------------------------------ matching
def _norm_motion(x: float) -> float:
    return min(1.0, x / 0.06)


def _norm_audio(db: float) -> float:
    return min(1.0, max(0.0, (db + 40) / 34))


def _window_scores(an: dict[str, Any], a: float, b: float) -> tuple[float, float, float, float]:
    """(mean motion, max motion, peak loudness, peak position 0..1) of a window, normalised."""
    i, j = int(a / STEP), max(int(a / STEP) + 1, int(math.ceil(b / STEP)))
    mo = an.get("motion") or []
    au = an.get("audio") or []
    ms = [_norm_motion(x) for x in mo[i:j]] or [0.0]
    as_ = [_norm_audio(x) for x in au[i:j]] or [0.0]
    pk = int(np.argmax(as_))
    return float(np.mean(ms)), float(np.max(ms)), float(as_[pk]), pk / max(1, len(as_) - 1)


REASONS = {
    "energy": "ចលនាខ្លាំង", "calm": "ស្ងប់ / ទេសភាព", "loud": "សំឡេងខ្លាំង (សើច/ប្រតិកម្ម)", "first": "ឈុតដំបូង",
    "last": "ឈុតចុងក្រោយ", "long": "ឈុតវែង/ទូលាយ (ប្រហែលជាក្រុម)", "photo": "រូបថត", "logo": "Logo (PNG ថ្លា / ឈ្មោះ logo)",
    "any": "Highlight",
}
WEAK = {"energy": "\u179b\u17d2\u17a2\u1794\u17c6\u1795\u17bb\u178f\u178a\u17c2\u179b\u1798\u17b6\u1793 (\u1782\u17d2\u1798\u17b6\u1793\u1785\u179b\u1793\u17b6\u1781\u17d2\u179b\u17b6\u17c6\u1784)",
        "loud": "\u179b\u17d2\u17a2\u1794\u17c6\u1795\u17bb\u178f\u178a\u17c2\u179b\u1798\u17b6\u1793 (\u1782\u17d2\u1798\u17b6\u1793\u179f\u17c6\u17a1\u17c1\u1784\u1781\u17d2\u179b\u17b6\u17c6\u1784)",
        "calm": "\u179b\u17d2\u17a2\u1794\u17c6\u1795\u17bb\u178f\u178a\u17c2\u179b\u1798\u17b6\u1793 (\u1798\u17b6\u1793\u1785\u179b\u1793\u17b6)"}


def match(shots: list[dict[str, Any]], media: dict[str, Any], analyses: dict[str, Any], st: dict[str, Any],
          fixed: dict[int, dict[str, Any]] | None = None) -> list[dict[str, Any] | None]:
    """Choose a media window for every shot that needs footage.

    fixed: {shot index: {"media": id, "in": optional}} chosen by the user; others are matched.
    Returns per shot {media, in, score, reason} or None (no footage / no placeholder).
    """
    fixed = fixed or {}
    vis = [m for m in media.values() if m.get("kind") in ("video", "image") and not m.get("gen")]
    order = {m["id"]: i for i, m in enumerate(vis)}
    n_vis = max(1, len(vis))
    maxdur = max([float(m.get("duration") or 0) for m in vis] + [1.0])
    used: dict[str, list[tuple[float, float]]] = {}
    uses: dict[str, int] = {}
    out: list[dict[str, Any] | None] = [None] * len(shots)
    seq = [i for i, s in enumerate(shots) if s.get("placeholder")]
    trans_d = float(st.get("trans_dur", 0)) if st.get("transition") in OVERLAP_TRANS else 0.0

    def place(m: dict[str, Any], need: float, prefer: str, idx: int) -> tuple[float, float, str]:
        """Best window inside one media: (score, in, reason)."""
        an = analyses.get(m["id"]) or {}
        dur = float(m.get("duration") or 0)
        if m["kind"] == "image":
            alpha = bool(an.get("alpha"))
            named = "logo" in (m.get("name") or "").lower()
            base = {"photo": 1.0, "logo": 1.0 if (alpha or named) else -1.0, "calm": 0.6, "any": 0.5, "first": 0.5,
                    "last": 0.5, "long": 0.35, "energy": 0.25, "loud": 0.1}[prefer]
            if prefer != "logo" and (alpha or named):
                base -= 0.6  # do not use a logo as footage
            return base, 0.0, REASONS["photo" if prefer != "logo" else "logo"]
        if prefer == "logo" or dur < 0.3:
            return -1.0, 0.0, ""
        best = (-9.0, 0.0, "")
        med_db = float(np.median(an.get("audio") or [-60.0]))
        span = max(0.0, dur - need)
        steps = max(1, int(span / STEP))
        for k in range(steps + 1):
            a = min(span, k * STEP)
            mo, mx, pk, pos = _window_scores(an, a, a + need)
            rel = a / max(dur, 1e-6)
            if prefer == "energy":
                s = 0.7 * mo + 0.3 * mx
            elif prefer == "calm":
                s = 1 - mo
            elif prefer == "loud":
                s = pk - 0.25 * abs(pos - 0.35)
            elif prefer == "first":
                s = 1 - 0.8 * order[m["id"]] / n_vis - 0.2 * rel
            elif prefer == "last":
                s = 0.8 * order[m["id"]] / n_vis + 0.2 * rel
            elif prefer == "long":
                s = 0.5 * dur / maxdur + 0.25 * ((m.get("width") or 1) >= (m.get("height") or 1)) + 0.25 * (1 - abs(mo - 0.4))
            else:
                s = 0.5 + 0.3 * mo + 0.2 * pk
            # windows that cross a hard cut inside the clip look like a mistake
            if any(a + 0.1 < c < a + need - 0.1 for c in an.get("cuts") or []):
                s -= 0.15
            for (u0, u1) in used.get(m["id"], []):
                ov = max(0.0, min(u1, a + need) - max(u0, a))
                if ov > 0.3 * need:
                    s -= 1.2
            if s > best[0]:
                # say honestly when the footage does not really have what the shot asks for
                weak = (prefer == "energy" and mx < 0.3) or (prefer == "calm" and mo > 0.6) or \
                       (prefer == "loud" and (pk < 0.45 or pk - _norm_audio(med_db) < 0.2))
                best = (s, a, WEAK[prefer] if weak else REASONS.get(prefer, ""))
        return best

    for n, i in enumerate(seq):
        sh = shots[i]
        nxt = shots[i + 1] if i + 1 < len(shots) else None
        need = (sh["dur"] + (trans_d if nxt is not None else 0)) * sh.get("speed", 1)
        prefer = sh.get("prefer", "any")
        if i in fixed and fixed[i].get("media") in media:
            m = media[fixed[i]["media"]]
            s, a, _ = place(m, need, prefer, n)
            if fixed[i].get("in") is not None:
                a = float(fixed[i]["in"])
            choice = {"media": m["id"], "in": a, "score": round(max(s, 0), 2), "reason": "ជ្រើសដោយអ្នក", "manual": True}
        else:
            cands = []
            for m in vis:
                s, a, why = place(m, need, prefer, n)
                if s < -0.5:
                    continue
                s -= 0.18 * uses.get(m["id"], 0)  # variety
                if st.get("order") == "chrono" and len(vis) > 1:
                    expect = n / max(1, len(seq) - 1) * (len(vis) - 1)
                    s += 0.45 * (1 - abs(order[m["id"]] - expect) / len(vis))
                cands.append((s, m, a, why))
            if not cands:
                continue
            s, m, a, why = max(cands, key=lambda x: x[0])
            choice = {"media": m["id"], "in": round(a, 2), "score": round(max(0.0, min(1.0, s)), 2), "reason": why}
        used.setdefault(choice["media"], []).append((choice["in"], choice["in"] + need))
        uses[choice["media"]] = uses.get(choice["media"], 0) + 1
        out[i] = choice
    return out


# ------------------------------------------------------------------ motion presets
def motion_kf(name: str, dur: float, W: int, H: int, k: float, seed: int) -> tuple[dict[str, Any], dict[str, Any]]:
    """(kf, static props) for a motion preset; k = intensity."""
    z = 0.08 * k
    if name == "kenburns":
        name = "zoomin" if seed % 2 == 0 else "zoomout"
    if name == "zoomin":
        return {"scale": [[0, 1.0], [dur, 1 + z]]}, {}
    if name == "zoomout":
        return {"scale": [[0, 1 + z], [dur, 1.0]]}, {}
    if name in ("panleft", "panright"):
        d = W * 0.035 * k * (1 if name == "panright" else -1)
        return {"x": [[0, W / 2 - d], [dur, W / 2 + d]]}, {"scale": 1 + 0.09 * k}
    if name == "drift":
        return {"scale": [[0, 1.02], [dur, 1.02 + 0.05 * k]], "x": [[0, W / 2 - W * 0.012 * k], [dur, W / 2 + W * 0.012 * k]]}, {}
    if name == "punch":
        p = min(0.14, dur * 0.3)
        return {"scale": [[0, 1.0], [p, 1 + 0.28 * k], [dur, 1 + 0.33 * k]]}, {}
    if name == "productzoom":
        return {"scale": [[0, 1.0], [dur, 1 + 0.16 * k]]}, {}
    if name == "bounce":
        return {"scale": [[0, 1 + 0.22 * k], [0.12, 0.97], [0.24, 1 + 0.04 * k], [min(dur, 0.36), 1.0]]}, {}
    if name in ("shake", "slam"):
        rng = np.random.default_rng(seed + 7)
        amp = 16 * k * W / 1920
        n = int(min(dur, 0.6) / 0.05)
        xs, ys = [[0, W / 2]], [[0, H / 2]]
        for i in range(1, n + 1):
            f = (1 - i / (n + 1))
            xs.append([round(i * 0.05, 3), W / 2 + float(rng.uniform(-1, 1)) * amp * f])
            ys.append([round(i * 0.05, 3), H / 2 + float(rng.uniform(-1, 1)) * amp * f])
        xs.append([round((n + 1) * 0.05, 3), W / 2])
        ys.append([round((n + 1) * 0.05, 3), H / 2])
        kf: dict[str, Any] = {"x": xs, "y": ys}
        if name == "slam":
            kf["scale"] = [[0, 1 + 0.55 * k], [min(0.18, dur * 0.4), 1.06], [dur, 1.08]]
            return kf, {}
        return kf, {"scale": 1 + 0.07 * k}
    return {}, {}


# ------------------------------------------------------------------ procedural assets
SR = 48000


def _lib_sfx(kind: str) -> dict[str, Any] | None:
    try:
        import audiolib
        return audiolib.pick_sfx(kind)
    except Exception:
        return None


def _lib_path(x: dict[str, Any]) -> Path:
    import audiolib
    return audiolib.path_of(x)


def make_sfx(kind: str, dst: Path) -> Path:
    """Synthesise a short sound effect (no sample library needed)."""
    import soundfile as sf
    from scipy import signal

    rng = np.random.default_rng(abs(hash(kind)) % 2**32)

    def env(n, attack, release):
        e = np.ones(n, np.float32)
        a = max(1, int(attack * SR))
        e[:a] = np.linspace(0, 1, a)
        r = max(1, int(release * SR))
        e[-r:] *= np.linspace(1, 0, r) ** 2
        return e

    if kind in ("whoosh", "riser"):
        d = 0.55 if kind == "whoosh" else 1.6
        n = int(d * SR)
        noise = rng.standard_normal(n).astype(np.float32)
        out = np.zeros(n, np.float32)
        blocks = 24
        for b in range(blocks):  # band-pass sweeping upwards
            a0, a1 = b * n // blocks, (b + 1) * n // blocks
            f = 300 + (4000 if kind == "riser" else 2600) * (b / blocks) ** 1.5
            sos = signal.butter(2, [f * 0.6, min(f * 1.6, 20000)], btype="band", fs=SR, output="sos")
            out[a0:a1] = signal.sosfilt(sos, noise[max(0, a0 - 2000):a1])[-(a1 - a0):]
        if kind == "whoosh":
            e = np.sin(np.linspace(0, np.pi, n)) ** 1.6
        else:
            e = np.linspace(0.05, 1, n) ** 2
            t = np.arange(n) / SR
            out += 0.35 * np.sin(2 * np.pi * (180 * t + 400 * t * t / d)).astype(np.float32)
        out *= e
    elif kind == "pop":
        n = int(0.14 * SR)
        t = np.arange(n) / SR
        out = np.sin(2 * np.pi * (500 * t + 4000 * t * t)) * np.exp(-t * 38)
    elif kind == "boom":
        n = int(1.3 * SR)
        t = np.arange(n) / SR
        out = np.sin(2 * np.pi * (70 * t - 12 * t * t)) * np.exp(-t * 3.2)
        out += 0.5 * rng.standard_normal(n) * np.exp(-t * 28)
        out = np.tanh(out * 2.2)
    elif kind == "ding":
        n = int(1.1 * SR)
        t = np.arange(n) / SR
        out = (np.sin(2 * np.pi * 1318 * t) + 0.45 * np.sin(2 * np.pi * 2636 * t) + 0.2 * np.sin(2 * np.pi * 3954 * t))
        out *= np.exp(-t * 4.5) * env(n, 0.003, 0.05)
    else:  # click
        n = int(0.03 * SR)
        out = rng.standard_normal(n) * np.exp(-np.arange(n) / SR * 260)
    out = np.asarray(out, np.float32)
    out *= 0.7 / max(1e-6, float(np.abs(out).max()))  # about -3 dBFS
    sf.write(str(dst), out, SR)
    return dst


def make_overlay(kind: str, dst: Path, W: int, H: int) -> Path:
    from PIL import Image, ImageDraw

    if kind == "flash":
        Image.new("RGB", (W, H), (255, 255, 255)).save(dst)
    elif kind == "confetti":
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dr = ImageDraw.Draw(im)
        rng = np.random.default_rng(11)
        cols = [(255, 214, 10), (255, 79, 121), (0, 198, 255), (123, 63, 228), (46, 204, 113), (255, 159, 28)]
        s = min(W, H) / 1080
        for _ in range(170):
            x, y = rng.uniform(0, W), rng.uniform(0, H)
            w, h = rng.uniform(10, 22) * s, rng.uniform(5, 11) * s
            a = rng.uniform(0, math.pi)
            pts = [(x + math.cos(a) * dx - math.sin(a) * dy, y + math.sin(a) * dx + math.cos(a) * dy)
                   for dx, dy in ((-w, -h), (w, -h), (w, h), (-w, h))]
            dr.polygon(pts, fill=cols[int(rng.integers(len(cols)))] + (235,))
        im.save(dst)
    else:  # light leak: warm glow from a corner, transparent elsewhere
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        r = np.sqrt(((xx - W * 0.95) / W) ** 2 + ((yy - H * 0.05) / H) ** 2)
        r2 = np.sqrt(((xx - W * 0.1) / W) ** 2 + ((yy - H * 1.0) / H) ** 2)
        a = np.clip(1.15 - r * 1.6, 0, 1) ** 1.6 * 200 + np.clip(0.8 - r2 * 1.8, 0, 1) ** 2 * 120
        rgba = np.zeros((H, W, 4), np.uint8)
        rgba[..., 0], rgba[..., 1], rgba[..., 2] = 255, 140, 60
        rgba[..., 3] = np.clip(a, 0, 210).astype(np.uint8)
        Image.fromarray(rgba, "RGBA").save(dst)
    return dst


def make_sample_card(dst: Path, label: str, sub: str, color: tuple[int, int, int], W: int, H: int) -> Path:
    """Placeholder footage for 'preview with sample footage': clearly a sample, never passed off as real."""
    from PIL import Image, ImageDraw, ImageFont

    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    q = (xx / W * 0.6 + yy / H * 0.4)[..., None]
    c0 = np.array(color, np.float32)
    img = Image.fromarray((c0 * (1 - q) + c0 * 0.35 * q).astype(np.uint8))
    dr = ImageDraw.Draw(img)
    try:
        f1 = ImageFont.truetype("arialbd.ttf", int(min(W, H) * 0.075))
        f2 = ImageFont.truetype("arial.ttf", int(min(W, H) * 0.04))
    except OSError:
        f1 = f2 = ImageFont.load_default()
    for text, font, y in ((label, f1, 0.42), (sub, f2, 0.55), ("SAMPLE", f2, 0.08)):
        w = dr.textlength(text, font=font)
        dr.text(((W - w) / 2, H * y), text, font=font, fill=(255, 255, 255))
    for i in range(0, W, max(8, W // 24)):  # stripes so motion is visible in the preview
        dr.line([(i, H * 0.9), (i + W // 48, H * 0.97)], fill=(255, 255, 255), width=3)
    img.save(dst)
    return dst


# ------------------------------------------------------------------ generation
def _fill(text: str, values: dict[str, str]) -> str:
    return re.sub(r"\{\{(\w+)\}\}", lambda m: values.get(m.group(1), ""), text).strip(" ·")


def _text_props(style_name: str, st: dict[str, Any], W: int, H: int, fonts: dict[str, Any], text: str) -> dict[str, Any]:
    s = dict(TEXT_STYLES.get(style_name, TEXT_STYLES["title"]))
    base = min(W, H)
    size = round(s.pop("size") * base)
    style_font = s.pop("font", None)
    font = st.get("font") or style_font or "Kantumruy Pro"
    khmer = re.search("[\u1780-\u17FF]", text) is not None
    if font not in fonts or (khmer and font not in KHMER_FONTS):  # Latin-only fonts cannot shape Khmer
        font = next((f for f in KHMER_FONTS if f in fonts), "Kantumruy Pro")
    enter = s.pop("enter", "fade")
    y = s.pop("y", 0.5) * H
    outline = s.pop("outline", 0)
    p: dict[str, Any] = {"font": font, "size": size, "y": y, "outline": round(outline * size, 1) if outline else 0, **s}
    if enter == "pop":
        p.update(kf={"scale": [[0, 0.7], [0.14, 1.08], [0.26, 1]]}, kfEase=True)
    elif enter == "zoom":
        p["trans"] = {"type": "zoom", "dur": 0.4}
    elif enter == "slide":
        p["trans"] = {"type": "slideright", "dur": 0.45}
    p.setdefault("fadeIn", 0.2 if enter == "fade" else 0)
    p.setdefault("fadeOut", 0.2)
    return p


def _no_overlap(clips: list[dict[str, Any]], gap: float = 0.0) -> None:
    by: dict[str, list[dict[str, Any]]] = {}
    for c in clips:
        by.setdefault(c["track"], []).append(c)
    for cs in by.values():
        cs.sort(key=lambda c: c["start"])
        for a, b in zip(cs, cs[1:]):
            if a["start"] + a["dur"] > b["start"] - gap:
                a["dur"] = round(max(0.05, b["start"] - gap - a["start"]), 4)


def generate(
    *, t: dict[str, Any], variation: str | None, opts: dict[str, Any], media: dict[str, Any],
    analyses: dict[str, Any], assignments: list[dict[str, Any] | None] | None, pdir: Path,
    analyze: Callable[[Path, str], dict[str, Any]], fonts: dict[str, Any], fps: float = 30,
) -> dict[str, Any]:
    """Build editable timeline clips from a template. Returns {clips, media, width, height, total, notes}."""
    aspect = opts.get("aspect") or t["settings"]["aspect"]
    W, H = ASPECTS.get(aspect, ASPECTS["16:9"])
    st = resolve_style(t, variation, opts)
    shots = plan_shots(t, st, opts)
    if assignments is None or len(assignments) != len(shots):
        assignments = match(shots, media, analyses, st)
    values = {**DEFAULT_TEXTS, **(t.get("texts") or {}), **{k: v for k, v in (opts.get("texts") or {}).items() if v is not None}}
    if not values.get("DATE"):
        values["DATE"] = datetime.date.today().strftime("%d/%m/%Y")
    gen_dir = pdir / "media"
    new_media: dict[str, Any] = {}
    notes: list[str] = []

    def find_gen(key: str) -> dict[str, Any] | None:
        for m in list(media.values()) + list(new_media.values()):
            if (m.get("gen") or {}).get("key") == key and (pdir / m["file"]).exists():
                return m
        return None

    def gen_media(key: str, make: Callable[[Path], Path], name: str, ext: str) -> dict[str, Any]:
        hit = find_gen(key)
        if hit:
            return hit
        dst = gen_dir / f"{uuid.uuid4().hex[:6]}_{re.sub(r'[^A-Za-z0-9_]+', '_', key)}{ext}"
        make(dst)
        m = analyze(dst, name)
        m["gen"] = {"key": key}
        new_media[m["id"]] = m
        return m

    look = LOOKS.get(st.get("look") or "Normal", {})
    k_motion = float(st.get("motion", 1.0))
    trans = st.get("transition", "none")
    trans_dur = float(st.get("trans_dur", 0.3))
    clips: list[dict[str, Any]] = []
    sfx_on = not st.get("sfx_off")
    ov_on = not st.get("overlays_off")

    # timing (optionally snapped to music beats)
    music_id = opts.get("music")
    music = media.get(music_id) if music_id else None
    durs = [s["dur"] for s in shots]
    skip = [False] * len(shots)
    for i, s in enumerate(shots):
        if s.get("placeholder") and assignments[i] is None:
            skip[i] = True
            ph = s["placeholder"]
            notes.append(f"Scene {s['scene'] + 1} ({PLACEHOLDERS.get(ph, {}).get('label', ph)}) រំលង — គ្មាន Media សមស្រប")
        if s.get("special") == "freeze" and not any(assignments[j] for j in range(i) if not skip[j]):
            skip[i] = True
    starts, t_ = [], 0.0
    for i, d in enumerate(durs):
        starts.append(t_)
        if not skip[i]:
            t_ += d
    total = t_
    if music is not None and st.get("beat_sync"):
        bt = (analyses.get(music["id"]) or {}).get("beats") or {}
        grid = bt.get("beats") or []
        if len(grid) > 4:
            # snap every cut to the nearest beat (shots never shorter than 0.35 s)
            new_starts, cur = [], 0.0
            live = [i for i in range(len(shots)) if not skip[i]]
            for n, i in enumerate(live):
                new_starts.append(cur)
                end = cur + durs[i]
                near = min(grid, key=lambda b: abs(b - end))
                if abs(near - end) < durs[i] * 0.45 and near - cur >= 0.35:
                    end = near
                durs[i] = end - cur
                cur = end
            for n, i in enumerate(live):
                starts[i] = new_starts[n]
            total = cur
            notes.append(f"កាត់តាមចង្វាក់ភ្លេង ({bt.get('tempo', 0):.0f} BPM, {len(grid)} beats)")
        else:
            notes.append("រកមិនឃើញ Beat ក្នុងភ្លេង — មិនបាន Beat sync")

    theme = CATEGORIES.get(t.get("category"), {}).get("theme", "navy")
    prev_visual: tuple[dict[str, Any], float, float] | None = None
    first_v = True
    live_idx = [i for i in range(len(shots)) if not skip[i]]
    for n, i in enumerate(live_idx):
        sh = shots[i]
        start, dur = snap(starts[i], fps), snap(durs[i], fps)
        if n == len(live_idx) - 1:
            dur = snap(total - starts[i], fps)
        speed = sh.get("speed", 1.0)
        m, src_in = None, 0.0
        if sh.get("special") == "card":
            m = gen_media(f"card_{theme}_{W}x{H}", lambda p: make_card_background(p, W, H, theme), "🎨 Card", ".png")
        elif sh.get("special") == "freeze":
            if prev_visual is None:
                continue
            pm, pin, plen = prev_visual
            if pm["kind"] == "image":
                m = pm
            else:
                ft = max(0.0, pin + plen - 0.08)
                key = f"freeze_{pm['id']}_{ft:.2f}"

                def grab(p: Path, src=pdir / pm["file"], at=ft) -> Path:
                    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{at:.3f}", "-i", str(src), "-frames:v", "1",
                                    str(p)], check=True, timeout=120)
                    return p
                m = gen_media(key, grab, f"❄ Freeze {pm.get('name', '')}"[:40], ".png")
            speed = 1.0
        else:
            a = assignments[i]
            m = media[a["media"]]
            src_in = float(a.get("in") or 0)
        is_video = m["kind"] == "video"
        if not is_video:
            speed = 1.0
        nxt_overlap = trans in OVERLAP_TRANS and n + 1 < len(live_idx)
        if is_video:
            avail = max(0.1, float(m.get("duration") or 0) - src_in)
            need = (dur + (trans_dur if nxt_overlap else 0)) * speed
            if need > avail:  # footage too short for this shot: slow it down a little, else shorten
                speed = max(0.5, avail / (dur + (trans_dur if nxt_overlap else 0)))
                if (dur + (trans_dur if nxt_overlap else 0)) * speed > avail + 1e-3:
                    src_in = max(0.0, float(m.get("duration") or 0) - (dur + (trans_dur if nxt_overlap else 0)) * speed)
        fit = sh.get("fit") or ("fit" if sh.get("special") == "card" else st.get("fit", "fill"))
        if sh.get("placeholder") == "LOGO":
            fit = "fit"
        c = visual_clip(m, "V1", start, dur, W, H, fit)
        c["in"] = round(src_in, 3)
        c["speed"] = round(speed, 4)
        if is_video and m.get("hasAudio"):
            vol = float(sh.get("volume", st.get("orig_audio", 0.5)))
            c["volume"], c["mute"] = vol, vol <= 0.001
        if sh.get("special") != "card" and sh.get("placeholder") != "LOGO":
            # a saved template keeps its own grade unless a look was chosen when applying
            c["fx"] = {**FX_DEFAULT, **(sh["fx"] if sh.get("fx") and not opts.get("look") else look)}
        kf, props = (sh["kf"], {}) if sh.get("kf") else motion_kf(sh.get("motion", "none"), dur, W, H, k_motion, i)
        if sh.get("kf") and sh.get("kf_dur"):  # saved template: stretch keyframes to the new length
            f = dur / float(sh["kf_dur"])
            kf = {k: [[round(tt * f, 4), v] for tt, v in pts] for k, pts in sh["kf"].items()}
        c["kf"] = kf
        c.update(props)
        c.update(sh.get("props") or {})
        c["kfEase"] = sh.get("motion") in EASED or bool(sh.get("kfEase"))
        tr = sh.get("transition") or ({"type": trans, "dur": trans_dur} if trans != "none" else None)
        if tr and not first_v:
            c["trans"] = {"type": tr["type"], "dur": round(min(float(tr.get("dur", trans_dur)), dur * 0.45), 3)}
        if first_v:
            c["fadeIn"] = 0.3
        first_v = False
        clips.append(c)
        if m["kind"] in ("video", "image") and sh.get("special") != "card":
            prev_visual = (m, src_in, dur * speed)

        for tx in sh.get("texts") or []:
            body = _fill(tx.get("text", ""), values)
            if not body:
                continue
            sname = tx.get("style", "title")
            if sname == "$text":
                sname = st.get("text_style", "title")
            tp = _text_props(sname, st, W, H, fonts, body)
            stretch = dur / max(sh.get("dur0", dur), 0.01) if t.get("timing") == "absolute" else 1.0
            ts = snap(start + float(tx.get("t", 0)) * stretch, fps)
            td = max(0.5, snap(start + dur - ts, fps))
            if tx.get("dur"):
                td = min(td, float(tx["dur"]) * stretch)
            if tx.get("props"):
                tp.update(copy.deepcopy(tx["props"]))
            y = tp.pop("y")
            clips.append(text_clip("T2", ts, td, body, W / 2, y, **tp))

        if sfx_on:
            for sx in sh.get("sfx") or []:
                kind = sx.get("kind")
                if isinstance(kind, str) and kind.startswith("$"):
                    kind = st.get(f"sfx_{kind[1:]}")
                if not kind or kind not in SFX_KINDS or (n == 0 and sx.get("kind") == "$cut"):
                    continue
                lib = _lib_sfx(kind)  # a real recording from the 🎵 library when there is one
                if lib:
                    sm = gen_media(f"sfxlib_{lib['id']}", lambda p, x=lib: shutil.copyfile(_lib_path(x), p),
                                   f"🔊 {lib['title'][:30]}", ".wav")
                else:
                    sm = gen_media(f"sfx_{kind}", lambda p, k=kind: make_sfx(k, p), f"🔊 SFX {kind}", ".wav")
                at = max(0.0, start + float(sx.get("t", 0)) - (0.25 if kind == "whoosh" else 0))
                vol = float(sx.get("volume", st.get("sfx_volume", 0.7)))
                clips.append(audio_clip(sm, "A3", snap(at, fps), round(float(sm["duration"]), 3), vol))

        if ov_on:
            for ov in sh.get("overlays") or []:
                kind = ov.get("kind")
                if isinstance(kind, str) and kind.startswith("$"):
                    kind = st.get(f"overlay_{kind[1:]}")
                if not kind or kind not in OVERLAYS:
                    continue
                om = gen_media(f"ov_{kind}_{W}x{H}", lambda p, k=kind: make_overlay(k, p, W, H), f"✨ {kind}", ".png")
                at = snap(start + float(ov.get("t", 0)), fps)
                if kind == "flash":
                    od = snap(min(0.35, dur), fps)
                    oc = visual_clip(om, "V2", at, od, W, H, "fill")
                    oc["kf"] = {"opacity": [[0, 0.0], [0.05, 0.85], [od, 0.0]]}
                elif kind == "confetti":
                    od = snap(min(2.2, dur + 0.6), fps)
                    oc = visual_clip(om, "V2", at, od, W, H, "fit")
                    oc["kf"] = {"y": [[0, -H * 0.55], [od, H * 0.75]], "opacity": [[0, 1.0], [od * 0.7, 1.0], [od, 0.0]],
                                "rot": [[0, -4.0], [od, 4.0]]}
                else:
                    od = snap(max(0.8, dur), fps)
                    oc = visual_clip(om, "V2", at, od, W, H, "fill")
                    oc["kf"] = {"opacity": [[0, 0.0], [od * 0.4, 0.75], [od, 0.0]], "x": [[0, W * 0.46], [od, W * 0.54]]}
                oc["scale"] = 1.0
                clips.append(oc)

    if not any(c["track"] == "V1" for c in clips):
        raise RuntimeError("គ្មាន Media សម្រាប់ Template នេះ — សូម Import វីដេអូ ឬរូបភាពជាមុនសិន")
    last_v = max((c for c in clips if c["track"] == "V1"), key=lambda c: c["start"])
    last_v["fadeOut"] = min(0.8, last_v["dur"] / 3)

    # music: looped under everything, faded at both ends (ducked under voice by the mixer)
    if music is not None:
        md = float(music.get("duration") or 0)
        pos, vol = 0.0, float(st.get("music_volume", 0.5))
        while md > 1 and pos < total - 0.05:
            d = round(min(md, total - pos), 4)
            clips.append(audio_clip(music, "A2", snap(pos, fps), d, vol))
            pos += d
        mus = [c for c in clips if c["track"] == "A2"]
        if mus:
            mus[0]["fadeIn"] = min(1.0, mus[0]["dur"] / 3)
            mus[-1]["fadeOut"] = min(2.0, mus[-1]["dur"] / 2)

    _no_overlap(clips)
    for c in clips:
        c["tpl"] = t["id"]  # lets "switch variation" replace exactly the clips it generated
    return {"clips": clips, "media": new_media, "width": W, "height": H, "total": round(total, 3), "notes": notes,
            "style": st, "shots": len(live_idx)}


# ------------------------------------------------------------------ quality control
def quality_check(t: dict[str, Any], st: dict[str, Any], shots: list[dict[str, Any]], assignments: list,
                  media: dict[str, Any], opts: dict[str, Any], fonts: dict[str, Any]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []

    def add(level: str, msg: str, fix: str = "") -> None:
        out.append({"level": level, "msg": msg, "fix": fix})

    for e in validate_template(t):
        add("error", f"Template មិនត្រឹមត្រូវ: {e}")
    vis = [m for m in media.values() if m.get("kind") in ("video", "image") and not m.get("gen")]
    if not vis:
        add("error", "មិនទាន់មាន វីដេអូ/រូបភាព ក្នុង Media", "ចុច ＋ Import ដើម្បីបញ្ចូល Media")
        return out
    need = [i for i, s in enumerate(shots) if s.get("placeholder")]
    miss = [i for i in need if assignments[i] is None]
    for i in miss:
        ph = shots[i]["placeholder"]
        if ph == "LOGO":
            add("warn", "រកមិនឃើញ Logo (PNG ថ្លា ឬឈ្មោះមានពាក្យ logo) — ឈុត Logo នឹងរំលង",
                "Import Logo (.png) ឬជ្រើសដោយដៃក្នុងតារាង Scene")
        else:
            add("warn", f"Scene {shots[i]['scene'] + 1}: គ្មាន Media សមស្រប — នឹងរំលង", "Import Media បន្ថែម")
    used = [a["media"] for a in assignments if a]
    if used and len(set(used)) < len(used):
        add("info", f"Footage ត្រូវបានប្រើឡើងវិញ ({len(used)} ឈុតពី {len(set(used))} ឯកសារ) — ផ្នែកផ្សេងៗគ្នានៃឯកសារ",
            "Import Media បន្ថែម ដើម្បីភាពចម្រុះ")
    music = media.get(opts.get("music") or "")
    if opts.get("music") == "@auto":
        add("info", f"🎵 AI នឹងជ្រើសភ្លេងពីបណ្ណាល័យ តាមអារម្មណ៍ Template ({st.get('music_label', '')})", "")
    elif not music:
        add("warn" if st.get("beat_sync") else "info",
            "គ្មានភ្លេងផ្ទៃក្រោយ" + (" — Template នេះកាត់តាមចង្វាក់ភ្លេង" if st.get("beat_sync") else ""),
            f"Import ភ្លេង ({st.get('music_label', '')}) ហើយជ្រើសក្នុង 'ភ្លេង'")
    font = st.get("font")
    if font and font not in fonts:
        add("warn", f"Font '{font}' មិនមានលើកុំព្យូទ័រនេះ — ប្រើ Kantumruy Pro ជំនួស")
    for sname in {tx.get("style") for s in shots for tx in s.get("texts") or []}:
        f = TEXT_STYLES.get(sname or "", {}).get("font")
        if f and f not in fonts:
            add("info", f"Font '{f}' មិនមាន — ប្រើ Font ខ្មែរផ្សេងជំនួស")
    for i, s in enumerate(shots):
        if s["dur"] < 0.4:
            add("warn", f"Scene {s['scene'] + 1}: ខ្លីពេក ({s['dur']:.2f}s)", "បង្កើនរយៈពេល Template ឬបន្ថយល្បឿនកាត់")
        if st.get("transition") in OVERLAP_TRANS and float(st.get("trans_dur", 0)) > s["dur"] * 0.45:
            add("info", f"Scene {s['scene'] + 1}: Transition វែងជាងឈុត — បានបង្រួមអូតូ")
            break
    aspect = opts.get("aspect") or t["settings"]["aspect"]
    W, H = ASPECTS.get(aspect, (1920, 1080))
    land = sum(1 for m in vis if (m.get("width") or 1) >= (m.get("height") or 1))
    if H > W and land > len(vis) / 2 and st.get("fit") == "fill":
        add("info", "Footage ភាគច្រើនជាផ្តេក (16:9) ក្នុងវីដេអូបញ្ឈរ — 'Fill' នឹងកាត់ចំហៀង",
            "ប្តូរ 'ដាក់រូប' ទៅ Fit ក្នុង Advanced ដើម្បីបង្ហាញពេញរូប")
    if W > H and land < len(vis) / 2:
        add("info", "Footage ភាគច្រើនជាបញ្ឈរ ក្នុងវីដេអូផ្តេក", "ជ្រើស Aspect 9:16 ឬ 'ដាក់រូប' = Fit")
    for a in assignments:
        if not a:
            continue
        m = media.get(a["media"])
        if m and m["kind"] == "video" and float(m.get("duration") or 0) < 0.5:
            add("warn", f"'{m.get('name')}' ខ្លីពេក")
    return out


# ------------------------------------------------------------------ recommendation
def recommend(templates: list[dict[str, Any]], prof: dict[str, Any], prefs: dict[str, int] | None = None) -> list[dict[str, Any]]:
    """Relevance 0-100 + reasons for every template, from the analysed footage (never applies anything)."""
    prefs = prefs or {}
    out = []
    if not prof.get("n_visual"):
        return out
    photo_ratio = prof["n_photo"] / max(1, prof["n_visual"])
    portrait = prof["portrait"] > prof["landscape"]
    for t in templates:
        st = {**CATEGORIES.get(t.get("category"), {}).get("style", {}), **(t.get("style") or {})}
        reasons, score = [], 0.0
        energy = float(st.get("energy", 0.5))
        if prof["n_video"]:
            fit = 1 - abs(prof["motion"] - energy)
            score += 35 * fit
            if fit > 0.75:
                reasons.append(f"ចលនាក្នុង Footage ({prof['motion'] * 100:.0f}%) ស៊ីនឹងស្ទីល{'លឿន' if energy > 0.6 else 'យឺត'}")
        else:
            score += 35 * (1 - energy)
        n_need = len({s.get("placeholder") for s in t["scenes"] if s.get("placeholder")})
        cov = min(1.0, prof["n_visual"] / max(1, min(n_need, 6)))
        score += 20 * cov
        if cov >= 1:
            reasons.append(f"មាន Media គ្រប់គ្រាន់ ({prof['n_visual']} ឯកសារ)")
        photos = sum(1 for s in t["scenes"] if s.get("kind") == "photo")
        if photo_ratio > 0.5:
            score += 15 if (photos or t.get("category") == "memories") else 0
            if photos or t.get("category") == "memories":
                reasons.append("រូបថតច្រើន — ស័ក្តិសមនឹង Slideshow/អនុស្សាវរីយ៍")
        else:
            score += 10
        if t.get("category") == "comedy" and prof["loud_peaks"] > 0:
            score += min(14, 6 + 2 * prof["loud_peaks"])
            reasons.append(f"រកឃើញសំឡេងខ្លាំង {prof['loud_peaks']} កន្លែង (សើច/ប្រតិកម្ម)")
        aspect = t["settings"]["aspect"]
        if (aspect in ("9:16", "4:5")) == portrait:
            score += 10
            reasons.append("ទម្រង់ Footage ត្រូវនឹង " + aspect)
        if prof.get("music") and st.get("beat_sync"):
            score += 8
            tempo = prof.get("tempo")
            reasons.append(f"មានភ្លេង{f' {tempo:.0f} BPM' if tempo else ''} — កាត់តាមចង្វាក់បាន")
            if tempo and (tempo > 115) == (energy > 0.6):
                score += 4
        if any(s.get("placeholder") == "LOGO" for s in t["scenes"]):
            if prof.get("logos"):
                score += 8
                reasons.append("\u179a\u1780\u1783\u17be\u1789 Logo (PNG \u1790\u17d2\u179b\u17b6) \u2014 \u178a\u17b6\u1780\u17cb\u1780\u17d2\u1793\u17bb\u1784\u1788\u17bb\u178f Logo")
            else:
                score -= 6
        # footage length vs template length (enough distinct footage, without most of it going unused)
        if prof["n_video"]:
            want = max(4.0, natural_duration(t, st))
            ratio = prof["footage_s"] / want
            score += 8 * (1 - min(1.0, abs(math.log(max(ratio, 0.05) / 1.6)) / 1.6))
        score += min(6, prefs.get(t["id"], 0) * 2)
        out.append({"id": t["id"], "score": int(max(0, min(100, round(score)))), "reasons": reasons[:4]})
    out.sort(key=lambda r: -r["score"])
    return out


# ------------------------------------------------------------------ trending + seasonal calendar
# There is no free, legal live feed of TikTok/Facebook trends, so "trending" = how popular each short-video FORMAT
# is (editorial weights, dated), + festivals coming soon, + what this computer uses most.
# resources/templates/trends.json can override weights and events without touching code:
#   {"updated": "2027-01", "weights": {"trend.pov": 95}, "events": [{"id": ..., "dates": {"2027": "04-14"}, ...}]}
TREND_UPDATED = "2026-12"
TREND_WEIGHTS = {
    "trend.pov": 90, "trend.before_after": 88, "trend.three_tips": 85, "trend.photo_dump": 82, "trend.day_in_life": 80,
    "trend.unboxing": 78, "trend.quick_recipe": 76, "trend.grwm": 75, "trend.top5": 74, "trend.storytime": 72,
    "trend.expect_reality": 70, "trend.glow_up": 68, "fun.social_reel": 66, "business.promo_reel": 64,
    "comedy.funny_moments": 62, "action.transformation": 60,
}
# date: "MM-DD" every year, or "dates" per year for moon-calendar festivals; approx = check a Khmer calendar
EVENTS: list[dict[str, Any]] = [
    {"id": "new_year", "name": "ឆ្នាំសកលថ្មី", "date": "01-01", "days": 1, "lead": 25, "templates": ["season.new_year", "memories.beautiful_memories"]},
    {"id": "cny", "name": "ចូលឆ្នាំចិន", "dates": {"2026": "02-17", "2027": "02-06", "2028": "01-26"}, "days": 3, "lead": 21,
     "templates": ["season.chinese_new_year", "happy.family_gathering"]},
    {"id": "valentine", "name": "Valentine (១៤ កុម្ភៈ)", "date": "02-14", "days": 1, "lead": 14, "templates": ["season.valentine", "memories.anniversary"]},
    {"id": "womens_day", "name": "ទិវានារីអន្តរជាតិ (៨ មីនា)", "date": "03-08", "days": 1, "lead": 10, "templates": ["season.womens_day"]},
    {"id": "khmer_new_year", "name": "ចូលឆ្នាំខ្មែរ", "date": "04-14", "days": 3, "lead": 30,
     "templates": ["season.khmer_new_year", "happy.festival", "happy.family_gathering"]},
    {"id": "children_day", "name": "ទិវាកុមារអន្តរជាតិ (១ មិថុនា)", "date": "06-01", "days": 1, "lead": 10, "templates": ["season.children_day"]},
    {"id": "pchum_ben", "name": "បុណ្យភ្ជុំបិណ្ឌ", "dates": {"2025": "09-21", "2026": "10-09", "2027": "09-28"}, "days": 3,
     "lead": 21, "approx": True, "templates": ["season.pchum_ben", "memories.family_memories"]},
    {"id": "water_festival", "name": "បុណ្យអុំទូក", "dates": {"2025": "11-04", "2026": "11-23", "2027": "11-12"}, "days": 3,
     "lead": 21, "approx": True, "templates": ["season.water_festival", "happy.festival"]},
    {"id": "sale_1111", "name": "11.11 Sale", "date": "11-11", "days": 1, "lead": 14, "templates": ["season.mega_sale", "business.sale_announcement"]},
    {"id": "black_friday", "name": "Black Friday", "rule": "black_friday", "days": 4, "lead": 14,
     "templates": ["season.mega_sale", "business.sale_announcement"]},
    {"id": "sale_1212", "name": "12.12 Sale", "date": "12-12", "days": 1, "lead": 14, "templates": ["season.mega_sale", "business.promo_reel"]},
    {"id": "christmas", "name": "បុណ្យណូអែល", "date": "12-25", "days": 2, "lead": 21, "templates": ["season.christmas"]},
]


def _trend_overrides(path: Path | None) -> dict[str, Any]:
    if path is None or not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _event_day(ev: dict[str, Any], year: int) -> datetime.date | None:
    if ev.get("rule") == "black_friday":  # the day after the 4th Thursday of November
        d = datetime.date(year, 11, 1)
        first_thu = d + datetime.timedelta(days=(3 - d.weekday()) % 7)
        return first_thu + datetime.timedelta(days=22)
    md = (ev.get("dates") or {}).get(str(year)) or ev.get("date")
    if not md:
        return None
    try:
        m, d = (int(x) for x in md.split("-"))
        return datetime.date(year, m, d)
    except ValueError:
        return None


def upcoming_events(today: datetime.date | None = None, overrides: dict[str, Any] | None = None,
                    horizon: int = 60) -> list[dict[str, Any]]:
    """Festivals in the next `horizon` days (or happening now): [{id, name, date, in_days, active, approx, templates}]."""
    today = today or datetime.date.today()
    evs = {e["id"]: dict(e) for e in EVENTS}
    for e in (overrides or {}).get("events") or []:
        if e.get("id"):
            evs[e["id"]] = {**evs.get(e["id"], {}), **e}
    out = []
    for ev in evs.values():
        for year in (today.year, today.year + 1):
            day = _event_day(ev, year)
            if day is None:
                continue
            end = day + datetime.timedelta(days=max(1, int(ev.get("days", 1))) - 1)
            if end < today:
                continue
            n = (day - today).days
            if n <= horizon:
                out.append({"id": ev["id"], "name": ev.get("name", ev["id"]), "date": day.isoformat(), "in_days": max(0, n),
                            "active": day <= today <= end, "soon": n <= int(ev.get("lead", 21)),
                            "approx": bool(ev.get("approx")), "templates": list(ev.get("templates") or [])})
            break
    out.sort(key=lambda e: e["in_days"])
    return out


def trending(templates: list[dict[str, Any]], state: dict[str, Any], today: datetime.date | None = None,
             overrides: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """[{id, score, reasons}] best first: format popularity + festival coming soon + use on this computer."""
    weights = {**TREND_WEIGHTS, **((overrides or {}).get("weights") or {})}
    ids = {t["id"] for t in templates}
    boost: dict[str, tuple[float, str]] = {}
    for ev in upcoming_events(today, overrides):
        if not (ev["soon"] or ev["active"]):
            continue
        n, lead = ev["in_days"], 21
        lead = next((int(e.get("lead", 21)) for e in EVENTS if e["id"] == ev["id"]), lead)
        b = 70 if ev["active"] or n <= 7 else max(0.0, 70 * (1 - (n - 7) / (lead * 1.2)))
        when = "ឥឡូវនេះ" if ev["active"] else f"នៅ {ev['in_days']} ថ្ងៃទៀត"
        for k, tid in enumerate(ev["templates"]):
            val = b * (1 if k == 0 else 0.6)
            if tid in ids and val > boost.get(tid, (0, ""))[0]:
                boost[tid] = (val, f"🗓 {ev['name']} {when}")
    uses = state.get("uses") or {}
    out = []
    for tid in ids:
        w = float(weights.get(tid, 0))
        b, why = boost.get(tid, (0.0, ""))
        u = min(15.0, 3.0 * float(uses.get(tid, 0)))
        fmt = w * 0.55
        score = max(fmt, b) + 0.25 * min(fmt, b) + u  # the festival template wins near its date
        if score < 20:
            continue
        reasons = []
        if why:
            reasons.append(why)
        if w >= 60:
            reasons.append(f"🔥 ទម្រង់ពេញនិយមលើ TikTok/Reels ({w:.0f}/100)")
        if u:
            reasons.append(f"⭐ អ្នកប្រើ {uses[tid]} ដង")
        out.append({"id": tid, "score": int(min(100, round(score))), "reasons": reasons})
    out.sort(key=lambda r: -r["score"])
    return out


# ------------------------------------------------------------------ timeline -> template
def timeline_to_template(project: dict[str, Any], name: str, category: str, description: str = "") -> dict[str, Any]:
    """Save the current V1 edit as a reusable template (media become placeholders; no file paths stored)."""
    W, H = int(project["width"]), int(project["height"])
    media = project.get("media", {})
    clips = [c for c in project.get("clips", []) if c.get("enabled", True)]
    v1 = sorted([c for c in clips if c["track"] == "V1" and c.get("media") in media], key=lambda c: c["start"])
    if not v1:
        raise RuntimeError("Timeline មិនមាន Clip លើ V1 ទេ")
    t0 = v1[0]["start"]
    ph_of: dict[str, str] = {}
    scenes = []
    texts = [c for c in clips if c.get("type") == "text"]
    sfx = [c for c in clips if c["track"] != "A2" and c.get("type") == "audio"
           and ((media.get(c.get("media")) or {}).get("gen") or {}).get("key", "").startswith("sfx_")]
    ovs = [c for c in clips if c.get("type") in ("image", "video") and c["track"] != "V1"
           and ((media.get(c.get("media")) or {}).get("gen") or {}).get("key", "").startswith("ov_")]
    dropped = 0
    for i, c in enumerate(v1):
        m = media[c["media"]]
        gen = (m.get("gen") or {}).get("key", "")
        sc: dict[str, Any] = {"purpose": f"Scene {i + 1}", "dur": round(float(c["dur"]), 3),
                              "speed": float(c.get("speed", 1) or 1), "fit": c.get("fit", "fill"),
                              "fx": c.get("fx") or {}, "kfEase": bool(c.get("kfEase"))}
        if gen.startswith("card_"):
            sc["special"] = "card"
        else:
            if m["id"] not in ph_of:
                ph_of[m["id"]] = f"MEDIA_{len(ph_of) + 1}"
            sc["placeholder"] = ph_of[m["id"]]
            sc["prefer"] = "photo" if m["kind"] == "image" else "any"
        if c.get("kf"):
            sc["kf"], sc["kf_dur"] = copy.deepcopy(c["kf"]), float(c["dur"])
        for k in ("x", "y", "scale", "rot"):
            if c.get(k) is not None and not (c.get("kf") or {}).get(k):
                sc.setdefault("props", {})[k] = c[k]
        tr = c.get("trans") or {}
        if i > 0:
            sc["transition"] = {"type": tr.get("type", "none") if tr.get("type") in TRANSITIONS else "none",
                                "dur": float(tr.get("dur", 0.5) or 0.5)}
        if m.get("hasAudio"):
            sc["volume"] = 0.0 if c.get("mute") else float(c.get("volume", 1))
        a, b = c["start"], c["start"] + c["dur"]
        sc["texts"] = [{"text": x.get("text", ""), "t": round(x["start"] - a, 3), "dur": round(x["dur"], 3),
                        "style": "title", "props": {k: copy.deepcopy(x[k]) for k in
                                                    ("font", "size", "color", "bold", "outline", "outlineColor", "box",
                                                     "boxColor", "boxOpacity", "boxPad", "shadow", "capAnim", "hlColor",
                                                     "fadeIn", "fadeOut", "kf", "kfEase", "trans", "y") if k in x}}
                       for x in texts if a - 1e-3 <= x["start"] < b - 1e-3]
        sc["sfx"] = [{"kind": media[x["media"]]["gen"]["key"][4:], "t": round(x["start"] - a, 3), "volume": x.get("volume", 0.7)}
                     for x in sfx if a - 1e-3 <= x["start"] < b - 1e-3]
        sc["overlays"] = [{"kind": media[x["media"]]["gen"]["key"].split("_")[1], "t": round(x["start"] - a, 3)}
                          for x in ovs if a - 1e-3 <= x["start"] < b - 1e-3]
        scenes.append(sc)
    others = [c for c in clips if c.get("type") in ("audio", "video", "image") and c["track"] not in ("V1", "A2")
              and c not in sfx and c not in ovs]
    dropped = len(others)
    aspect = min(ASPECTS, key=lambda k: abs(ASPECTS[k][0] / ASPECTS[k][1] - W / H))
    music = [c for c in clips if c["track"] == "A2"]
    cat = category if category in CATEGORIES else "fun"
    tpl = {
        "schema": SCHEMA, "id": f"user.{uuid.uuid4().hex[:8]}", "version": "1.0", "builtin": False, "featured": False,
        "name": name.strip()[:60] or "Template របស់ខ្ញុំ", "name_en": "", "category": cat,
        "description": description[:200] or f"រក្សាទុកពី Timeline ({len(scenes)} ឈុត)", "tags": [cat, "mine"],
        "timing": "absolute", "settings": {"aspect": aspect, "fps": int(project.get("fps", 30))},
        "style": {**CATEGORIES[cat]["style"], "transition": "none",
                  "music_volume": float(music[0].get("volume", 0.5)) if music else CATEGORIES[cat]["style"]["music_volume"],
                  "beat_sync": False, "aspect": aspect},
        "variations": [], "texts": dict(DEFAULT_TEXTS), "scenes": scenes, "audio": {"music": "BACKGROUND_MUSIC"},
        "created": time.time(), "collection": "",
        "dropped_clips": dropped,
    }
    tpl["settings"]["duration"] = round(sum(s["dur"] for s in scenes), 1)
    return tpl


def summary(t: dict[str, Any]) -> dict[str, Any]:
    """Card data for the template browser (scene strip uses real scene kinds and durations)."""
    st = {**CATEGORIES.get(t.get("category"), {}).get("style", {}), **(t.get("style") or {})}
    k = float(st.get("cut", 1.5)) if t.get("timing") == "relative" else 1.0
    strip = []
    for s in t["scenes"]:
        for _ in range(int(s.get("count", 1))):
            strip.append({"kind": s.get("kind") or s.get("special") or "clip", "dur": round(float(s.get("dur", 1)) * k, 2)})
    return {"shots": strip, "scenes": len(t["scenes"]), "duration": round(natural_duration(t, st), 1),
            "music": st.get("music_label", ""), "effects": st.get("effects_label", ""),
            "placeholders": sorted({s["placeholder"] for s in t["scenes"] if s.get("placeholder")})}
