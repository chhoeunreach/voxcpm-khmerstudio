# System Architecture (additive)

## Guiding rule
Extend the existing FastAPI + static-JS + JSON-file studio. Do **not** replace it.

## Components

```text
Browser (static/index.html + app.js + aistudio.js + existing modules)
   |  fetch /api/*
FastAPI (scripts/studio/server.py)  -- local 127.0.0.1:7870
   |-- existing routes (projects/timeline/tts/translate/render/...)
   |-- NEW /api/studio/*  (AI Studio P0)
           |-- studio_store.py      (JSON CRUD, schema v1)
           |-- scriptwriter.py      (script structure, scene split, character detect, voice assign)
           |-- providers.py         (adapters: llm/tts/media/image/video) -> wraps existing local modules
   |-- JOBS dict (threads) for long tasks

Disk
  projects/<id>/project.json        (existing timeline project, unchanged)
  projects/<id>/studio_project.json (NEW, additive, schema v1)
  projects/<id>/media|exports|cache
  resources/*.json / voices / stock_images / ...
```

## Data model (JSON, schema v1 — additive "migration")
`studio_project.json`:
- `schema_version`: 1
- `id`, `name`, `project_type` (`story_to_video`|`auto_editor`|`dubbing`), `status`
- `created_at`, `updated_at`
- `config`: {language, target_audience, category, tone, duration_sec, aspect, style}
- `script`: {title, topic, source_text, introduction, ending, moral_lesson, raw_text}
- `scenes[]`: {id, number, title, description, narration, dialogue:[{speaker,text}], action, environment, emotion, camera_angle, camera_movement, lighting, duration_sec, visual_prompt, transition, status}
- `characters[]`: {id, name, gender, age_group, role, personality, appearance, clothing, voice_profile, reference_image, description_prompt}
- `voice_assignments[]`: {character_id, character_name, voice_id, mode(`auto`|`manual`), style, speed, pitch, emotion, language}
- `storyboard[]`, `media[]`, `render_jobs[]` (reserved for P1+)

This is versioned JSON (no SQL migration). Backward compatible: existing projects lack this file and are unaffected.

## Provider adapters (P0)
- `LLMProvider.generate_script()` -> wraps `scriptgen.write`/`dubfit.chat` (local). Fallback: deterministic template.
- `TTSProvider.synthesize()` -> wraps `khmer_tts.synthesize_text` (existing).
- `MediaSearchProvider.search()` -> wraps `stock.py` (Wikimedia, licensed).
- `ImageGenProvider` / `VideoGenProvider` -> **explicitly unavailable** (no provider configured) unless added later. No fake output.
All return structured results + `provider` + `status`.

## Security (honest)
- Local-only binding 127.0.0.1, no auth (matches existing). Documented limitation.
- File paths validated to project dir. No secrets exposed (no cloud keys). 
- Expensive endpoints can be rate-limited later; P0 keeps existing pattern.

## Frontend
- New `static/aistudio.js` + nav button "🤖 AI Studio". Renders a step workflow (Setup → Script → Characters → Voices) using existing modal/toast/api/CSS.
- No build step; script tag added to `index.html`. 

## Fallbacks
- LLM unavailable -> rule-based script/scene/character extraction still works.
- Image/video gen unavailable -> reported clearly; storyboard uses stock/manual images.
- TTS unavailable -> assignment still produced; synthesis uses existing voice endpoint when model present.