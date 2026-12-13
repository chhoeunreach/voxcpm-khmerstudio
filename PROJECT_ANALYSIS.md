# Project Analysis — AI Video Production Platform (Phase 0)

Date: 2026-12-10 (repo inspection, local workspace)

## 1. Repository / stack (actual)

- **Repo**: `C:\Users\CHHOEUNREACH\Desktop\voxcpm2-khmer-tts--main` (no `.git`).
- **App type**: local desktop-style web app (single-user) for Khmer TTS + video editing.
- **Backend**: Python + **FastAPI** (`scripts/studio/server.py`, ~3310 lines) served by **uvicorn** on `127.0.0.1:7870`. Started by `start_studio.bat` / `start_ui.bat`.
- **Frontend**: static vanilla HTML/CSS/JS in `scripts/studio/static/` (no React/Vue/build step). Served by FastAPI `StaticFiles` (`/static`) and `FileResponse` for `/`. Project/media files mounted at `/files` from `projects/`.
- **Storage**: JSON files on disk. **No database, no ORM, no migrations.**
  - `projects/<id>/project.json` — timeline project (tracks/clips/markers/settings).
  - `projects/<id>/media/*`, `exports/*`, `cache/*`.
  - `resources/*.json` — voice library/presets, topics, grammar, foreign words, fonts, templates.
  - `resources/voices/` — user voice samples + `user_voices.json`.
- **Auth/permissions**: none (local-only, 127.0.0.1). No users/roles. No API keys stored (local models).
- **Background jobs**: in-memory dict `JOBS`/`DL_JOBS` in `server.py`, Python threads, polled by `GET /api/jobs/{id}`. **Not persisted across restart.** No Redis/queue worker.
- **Media/video**: FFmpeg/FFprobe (`render.py`), Pillow/OpenCV/numpy; upload/download/import endpoints; timeline render to MP4.
- **AI/models (local, lazy-loaded)**:
  - TTS: VoxCPM2 (`scripts/khmer_tts.py`, `voice_presets.json`, voice library).
  - Script LLM: Qwen2.5 via `scripts/studio/dubfit.py` (`chat()`).
  - Translation: NLLB (`scripts/studio/translate.py`).
  - ASR/diarization: Whisper/faster-whisper + separation (`translate.py`).
  - Media search: Wikimedia Commons (`scripts/studio/stock.py`), audio lib (`audiolib.py`).
  - No image/video generation provider configured; no cloud API keys.

## 2. Existing features (must preserve)

- Timeline editor (multi-track video/audio/text), preview, export MP4 (FFmpeg, NVENC optional).
- TTS voice studio (presets, voice library, clone, batch dialogue `Name: ...`, prosody/lexicon/khmer normalization).
- Text→Video (`/api/ai-script` -> `scriptgen.write`, then `docvideo.build_project`) with topic ideas.
- Document→Video (pptx/docx/txt), Translate/Dub video, Reframe, Highlights, Templates, Audio/SFX library, Stock photos, Batch export, Thumbnails, Subtitles/Captions, Fonts, Plugins/AI FX.
- Recent P0-adjacent work already done: `khmer_norm.py` (grammar/foreign words) integrated via `lexicon.apply()`; topic ideas panel (`resources/topic_ideas.json`, `topics.py`, `/api/topics/ideas`).

## 3. Gaps vs the requested platform

| Requested | Current reality |
|---|---|
| DB + migrations + normalized tables | None (JSON files). |
| Auth/RBAC/ownership/audit/rate limits/quotas | None (local single-user). |
| Encrypted provider API keys/settings UI | No cloud providers; local models only. |
| Redis/queues/workers/SSE scalable jobs | In-memory threads + polling. |
| Character auto-detection/character studio | None (only manual `Name:` dialogue parsing). |
| Per-character voice auto-assign (by profile) | Manual mapping only. |
| Structured script (intro/scenes/dialogue/action/moral) | Flat scenes `{title,text,visual}`. |
| Storyboard image generation (consistent 2D) | No image gen; stock photos only. |
| Video auto-editor / Chinese->Khmer dub pipeline | Partial pieces (translate/dub/ASR/separation exist) but not the full productized workflow. |
| Timeline tracks for characters/effects as requested | Timeline exists but not the requested full studio model. |

## 4. Constraints / risks

- Large ML models (Qwen/NLLB/Whisper/VoxCPM) are GPU/RAM heavy; cannot load all at once; existing code lazy-loads.
- No DB means “migrations/tables” can only be satisfied as a **versioned JSON schema** (documented) unless we introduce SQLite (additive). Must not break existing JSON projects.
- Adding auth/RBAC to a local desktop app would block current usage; must be additive/config-gated.
- The running server must not be broken; Python changes require restart.

## 5. Implementation strategy (fits this codebase)

- **Preserve** existing routes/files/behavior. Add new modules/endpoints alongside.
- **Storage**: introduce versioned JSON “AI Studio project” (`studio_project.json` v1) under `projects/<id>/` (additive) + a small store module. No DB migration needed; schema documented.
- **Providers**: thin adapter interfaces wrapping existing local modules; “unavailable/not configured” is explicit (no fake success).
- **P0 (this pass)**: real Script Writer structuring + scene splitting + character detection + auto/manual voice assignment + studio project CRUD + basic UI panel; tests.
- **P1+**: storyboard/media/animation/render/dubbing productization incrementally, reusing existing `render.py`, `stock.py`, `translate.py`, `docvideo.py`.

## 6. Reusable components

- Backend: `scriptgen.write`, `dubfit.chat`, `translate.py`, `khmer_tts.py` (`synthesize_text`), `stock.py`, `render.py`, `docvideo.py`, job pattern in `server.py`.
- Frontend: `api()`, `modal()`, `toast()`, `esc()`, `h()`, existing chips/cards/progress styles, voice library data.
- Data: `resources/voice_library.json`, `resources/voice_presets.json`, `resources/topic_ideas.json`.