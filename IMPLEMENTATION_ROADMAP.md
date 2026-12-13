# Implementation Roadmap

Date: 2026-12-10
Status legend: ✅ implemented · 🟡 partial · ⬜ not started · ⛔ intentionally out of scope

The platform was delivered additive to the existing Khmer Video Studio. Nothing in the
existing editor, TTS, document→video, translate/dub, render, or template flows was
removed or rewritten.

## Phase 0 — Inspection & architecture (✅)

- ✅ Full repository audit (`PROJECT_ANALYSIS.md`).
- ✅ Architecture and data model (`SYSTEM_ARCHITECTURE.md`, `DATABASE_DESIGN.md`).
- ✅ API contract (`API_SPECIFICATION.md`).
- ✅ Provider strategy (`AI_PROVIDER_CONFIGURATION.md`).
- ✅ Deployment guide (`DEPLOYMENT_GUIDE.md`).
- ✅ Decision to keep file-backed JSON persistence (no DB server) and no auth,
  matching the single-user local app; both documented as explicit trade-offs.

## Phase 1 — Shared platform foundation (✅)

- ✅ `StudioStore` (`aistudio/store.py`): atomic JSON, soft delete/restore/archive,
  duplicate, activity log, job history, settings, usage, media index, storage stats.
- ✅ `ProviderRegistry` (`aistudio/providers.py`): catalog, real status checks,
  Fernet-encrypted keys, OpenAI-compatible chat/image adapters, connection tests.
- ✅ `content.py`: scene normalization/split/merge, duration estimates, character
  detection, visual prompts, SRT/VTT/ASS builders, Khmer text handling.
- ✅ `StudioService` (`aistudio/services.py`): orchestration over the existing
  `run_docvideo`, `run_translate_video`, `run_dub`, `run_separate`, `run_transcribe`,
  `run_export`, VoxCPM2 TTS, NLLB, Whisper, HDemucs, Wikimedia stock.
- ✅ `routes.py`: 55 endpoints under `/api/video-studio`, job-based long work,
  path-traversal-safe file serving, consistent HTTP error mapping.
- ✅ `server.py` integration: context injection, router mount, `/ai-studio` route.
- ✅ 16-section hub SPA (`static/aistudio/`): dashboard, story, auto editor, dubbing,
  script, characters, voices, storyboard, image generation (inside storyboard), media,
  animation, timeline, subtitles, audio, render, history, providers, settings.
- ✅ Editor deep links: editor opens `?project=<pid>`; topbar button opens the hub.
- ✅ Tests: `scripts/studio/test_aistudio_hub.py` (store CRUD/soft delete/restore/
  duplicate/validation, provider encryption/no key leak, content scenes/characters/
  subtitles, route registration).

## Phase 2 — Story → Video (✅)

- ✅ Create story projects with settings (aspect, duration, voice, style).
- ✅ Document extraction (`.txt/.md/.docx/.pptx/.pdf` when `pdftotext` exists).
- ✅ Script generation via local Qwen + NLLB, deterministic fallback, scene structure.
- ✅ Scene editing API/UI (split, merge, delete, duplicate, renumber).
- ✅ Character detection + role/appearance prompts + voice suggestion.
- ✅ Storyboard plan with one frame per scene and consistent visual prompts.
- ✅ Frame sourcing: Wikimedia stock (licence + credit), manual upload, optional AI image
  generation; per-frame and bulk approval.
- ✅ Build to a real editor timeline (`run_docvideo`) using approved frames; subtitles
  captured; open in the existing editor.
- ✅ Render from the built timeline through `run_export` (background job).

Known limits: local Qwen writes English then NLLB translates to Khmer; without a
configured image provider, storyboards use stock/upload only and say so.

## Phase 3 — AI Video Auto Editor (✅)

- ✅ Upload source video (validated, original preserved, never overwritten).
- ✅ Automatic editor timeline project creation and media linkage.
- ✅ Transcription (Khmer fine-tune or multilingual Whisper) with segments/speakers.
- ✅ Caption editing with Khmer line-length control and karaoke/outline styles.
- ✅ Assemble timeline with captions and Ken Burns options.
- ✅ Subtitle persistence + SRT/VTT/ASS export and download.
- ✅ Render with quality/encoder/range options.

Known limits: sentence-level assembly; no per-word timeline UI beyond caption editing.

## Phase 4 — Chinese → Khmer Translator & Dubbing (✅)

- ✅ Source upload + ASR with language detection (Chinese supported by multilingual
  Whisper).
- ✅ NLLB translation to Khmer; editable translation table.
- ✅ Stem separation (HDemucs) that preserves music/SFX and isolates dialogue.
- ✅ Khmer TTS with VoxCPM2 per line, time-slot fitting, voice/preset selection.
- ✅ Mix dubbed voice over preserved background; original audio kept on disk.
- ✅ Safety: muting original dialogue **requires** separation; no silent fallback that
  leaves Chinese dialogue in the mix.
- ✅ Dubbing subtitles + timeline assembly + render.

Known limits: overlap-heavy dialogue may need manual timing edits; emotion transfer is
basic (no voice conversion to the original speaker's timbre).

## Phase 5 — Production hardening (🟡)

- ✅ Job history persisted across restart (`studio_data/jobs.json`), merged with live jobs.
- ✅ Usage counters, storage stats, activity log.
- ✅ Upload limits (`max_upload_mb`, `max_duration_s`), extension allow-lists.
- ✅ Path traversal protection on every file route.
- ✅ Encrypted provider keys, no key leakage in responses.
- ✅ Soft delete/restore, archive, duplicate.
- ✅ Khmer Unicode end-to-end (UTF-8 JSON, subtitle encodings, TTS).
- 🟡 Auth/RBAC/quotas/rate limiting: **not applicable** to the current local
  single-user app; documented as a limitation and a prerequisite if it is ever exposed.
- 🟡 Multi-worker/queue (Redis/Celery): current threads are sufficient for one desktop;
  a broker would add deployment weight with no user benefit here.
- 🟡 Per-word timeline editing and voice conversion: future enhancement.
- ⛔ Cloud video generation: no supported engine in this repo; UI reports the gap.

## Phase 6 — Verification & release (🟡 → ✅ on completion)

- ✅ Unit tests for store/providers/content/routes.
- ✅ Import + API smoke checks with FastAPI `TestClient` (`/ai-studio` 200,
  `/api/video-studio/dashboard` 200, `/voices` returns 12 voices, provider list 9,
  project create/get/delete).
- ✅ Existing editor boot still works; old endpoints untouched.
- ⬜ Manual end-to-end run of every hub workflow on the target machine
  (script → storyboard → build → render; upload → transcribe → captions → assemble →
  render; upload → translate → separate → dub → assemble → render).
- ⬜ Capture screenshots / short screen recording for the README.
- ⬜ Operator sign-off on Khmer output quality (subjective, human review).

## Phase 7 — Future enhancements (⬜)

- ⬜ SQL repository behind the same `StudioStore` interface (see `DATABASE_DESIGN.md`
  §7) if multi-user or multi-machine becomes a requirement.
- ⬜ Auth + per-user ownership + audit if the studio is exposed beyond localhost.
- ⬜ Redis queue + worker pool for concurrent batch rendering.
- ⬜ Voice conversion to preserve the original speaker's timbre while speaking Khmer.
- ⬜ Word-level subtitle editor and waveform snapping.
- ⬜ Additional image providers (Stable Diffusion / ComfyUI local adapter).
- ⬜ Video generation adapter when a supported engine is chosen.

## Definition of done (current release)

1. All 16 hub sections load and call real APIs (no mock data).
2. Every expensive action returns a job and can be polled/cancelled.
3. Missing providers produce explicit errors or documented fallbacks; no fake output.
4. Original uploads are preserved; renders/mixes are new files.
5. Existing editor and all legacy endpoints keep working.
6. Documentation set is complete (`PROJECT_ANALYSIS`, `SYSTEM_ARCHITECTURE`,
   `DATABASE_DESIGN`, `API_SPECIFICATION`, `IMPLEMENTATION_ROADMAP`,
   `AI_PROVIDER_CONFIGURATION`, `DEPLOYMENT_GUIDE`, `README`).
7. Tests pass and the server starts from `start_studio.bat`.
