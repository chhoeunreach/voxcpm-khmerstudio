# API Specification — AI Video Production Platform

Date: 2026-12-10
Base path: `/api/video-studio`
Implementation: `scripts/studio/aistudio/routes.py` (FastAPI `APIRouter`)
OpenAPI: served by FastAPI at `/openapi.json` and `/docs` (the router is tagged
`ai-video-studio`).

## 0. Conventions

### Request / response
- All JSON is UTF-8. Khmer text is sent and returned as-is.
- `Content-Type: application/json` for JSON bodies; `multipart/form-data` for uploads.
- IDs are strings: studio project `sp_…`/`story_…`/`au_…`/`du_…`, editor project
  `p_…`, media `m_…`, job `job_…` / existing editor job ids.
- Timestamps are unix seconds as floats.

### Background work
Every expensive action returns immediately with a job reference:

```json
{ "job": "job_ab12cd34", "project": "du_a1b2c3d4e5" }
```

or, for build/assemble, `{ "job": "...", "editor_pid": "p_..." }`. Poll:

```http
GET /api/video-studio/jobs/{jid}
```

Existing editor jobs are also visible at `GET /api/jobs/{jid}` (kept for the editor UI).

### Errors
The router maps service exceptions consistently:

| Exception | HTTP | Body |
|---|---|---|
| `KeyError` / `FileNotFoundError` | 404 | `{"detail":"Not found"}` / file message |
| `ValueError` | 400 | `{"detail":"<message>"}` |
| `RuntimeError` | 409 | `{"detail":"<message>"}` (missing provider, unsafe state) |
| uninitialised service | 503 | `{"detail":"AI Studio backend is not initialised"}` |

Validation errors from FastAPI itself return `422` with the standard `detail` array.

### Security
- Server binds `127.0.0.1`; there is no auth layer (single-user desktop app). This is a
  documented limitation, not an oversight.
- Provider API keys are write-only. No GET response contains a key; only `has_key`.
- Every `{sid}`, `{index}`, `{name}` is validated before a filesystem path is built;
  file routes resolve and `relative_to()`-check against the project/media root.

---

## 1. Dashboard & system

### `GET /dashboard`
Aggregated home screen.

```json
{
  "counts": { "projects": 4, "completed": 1, "processing": 0, "failed": 0,
              "drafts": 3, "editor_projects": 2 },
  "render_seconds": 812.4,
  "generation": { "jobs": 12, "images_generated": 0, "render_seconds": 812.4 },
  "costs": { "local": 0.0, "estimated_usd": 0.0, "note": "All enabled providers are local. …" },
  "storage": { "studio": 123456, "projects": 99887766, "free": 0 },
  "activity": [ /* activity entries */ ],
  "recent": [ /* recent projects */ ],
  "jobs": [ /* running/recent jobs */ ],
  "outputs": [ /* recent renders */ ],
  "editor_projects": [ /* existing timeline projects */ ],
  "stages": { "story": [...], "autoedit": [...], "dubbing": [...] }
}
```

### `GET /system`
Environment + settings + provider view.

```json
{
  "settings": { "max_upload_mb": 2048, "render_quality": "high", "theme": "dark", "…": "…" },
  "storage": { "studio": 0, "projects": 0 },
  "usage": { "jobs": 0 },
  "providers": [ /* provider view rows */ ],
  "jobs_live": 1,
  "python": "3.11.15",
  "ffmpeg": "C:\\…\\ffmpeg.exe",
  "root": "C:\\…\\voxcpm2-khmer-tts--main",
  "counts": { "projects": 4, "editor_projects": 2 }
}
```

### `PATCH /system/settings`
Body: any subset of `max_upload_mb`, `max_duration_s`, `max_concurrent_jobs`,
`default_resolution`, `allow_4k`, `render_quality`, `monthly_generation_limit`, `theme`.
Response: `{ "ok": true, "settings": { … } }`.

---

## 2. Projects

### `GET /projects`
Query: `kind` (`story|autoedit|dubbing`), `status`, `q` (title search), `archived`
(bool), `deleted` (bool, include soft-deleted).
Response: `{ "projects": [ /* summaries, newest first */ ] }`.

### `POST /projects`
Body:

```json
{ "title": "រឿងនិទាន", "type": "story", "description": "",
  "aspect": "16:9", "source_lang": "auto", "target_lang": "km", "voice": "m_vichet" }
```

Response: the full project document (HTTP 200). `type` defaults to `story`.

### `GET /projects/{sid}`
Full project document (see `DATABASE_DESIGN.md` §3.1). 404 if missing.

### `PATCH /projects/{sid}`
Allowed keys: `title`, `description`, `status`, `settings`, `source_lang`,
`target_lang`, `script`, `characters`, `transcript`, `translation`, `audio`,
`storyboard`. Nested objects are merged, not replaced.

### `DELETE /projects/{sid}?hard=false`
Soft delete by default. `hard=true` removes JSON + folder. Response `{ "ok": true }`.

### `POST /projects/{sid}/duplicate`
Body optional `{ "title": "Copy" }`. Returns the new project document.

### `POST /projects/{sid}/archive` · `POST /projects/{sid}/restore`
Toggle archive / clear soft delete. Return the updated document.

---

## 3. Document & script (Story → Video)

### `POST /projects/{sid}/document`
`multipart/form-data`, field `file` (`.txt`, `.md`, `.docx`, `.pptx`, `.pdf` where
`pdftotext` is available). Extracts plain text into `script.source_text`-ready content.
Response includes `{ "text": "…", "chars": 1234, "name": "story.docx" }`.

### `POST /projects/{sid}/script/generate`
Body:

```json
{ "topic": "រឿងនិទានខ្មែរ", "source_text": "", "lang": "km",
  "seconds": 60, "tone": "story", "mt_model": "1.3B" }
```

Runs the local LLM (or deterministic template fallback), normalizes scenes, stores
`script`. Returns `{ "job": "…", "project": "…" }`; scene output is read from
`GET /projects/{sid}` when the job completes.

### `PUT /projects/{sid}/script`
Body:

```json
{ "title": "…", "scenes": [ /* scene objects */ ], "lang": "km" }
```

Normalizes and renumbers scenes. Returns the project.

### Scene editing
| Method | Path | Body | Effect |
|---|---|---|---|
| `POST` | `/projects/{sid}/scenes/{index}/split` | `{ "at": "…" }` optional | split scene text |
| `POST` | `/projects/{sid}/scenes/{index}/merge` | — | merge into next scene |
| `DELETE` | `/projects/{sid}/scenes/{index}` | — | delete scene, renumber |
| `POST` | `/projects/{sid}/scenes/{index}/duplicate` | — | insert copy after |

All return the updated project document.

### Characters
- `POST /projects/{sid}/characters/detect` — parse `script`/`source_text`, detect named
  speakers, infer gender/role, assign a matching voice. Returns `{ "characters": [...] }`.
- `PUT /projects/{sid}/characters` — body `{ "characters": [ … ] }`; normalizes and saves.

---

## 4. Storyboard & images

### `POST /projects/{sid}/storyboard/plan`
Builds one frame per scene with a consistent `visual_prompt`. Returns
`{ "frames": [...] }` and persists `storyboard.frames`.

### `GET /storyboard/search?q=…`
Licence-checked Wikimedia Commons search. Response:

```json
{ "items": [{ "title": "…", "thumb": "https://…", "url": "https://…",
              "license": "CC0", "credit": "Photo: …", "width": 1200, "height": 800 }] }
```

### `POST /projects/{sid}/storyboard/{index}/stock`
Body: one search item `{ "url": "…", "title": "…", "license": "CC0", "credit": "…" }`.
Downloads the licensed image into `storyboard/NNN_stock.jpg`, records licence/credit.

### `POST /projects/{sid}/storyboard/{index}/upload`
`multipart/form-data`, field `file` (`.png/.jpg/.jpeg/.webp`). Stores
`storyboard/NNN_upload.ext` with `license: "user-provided"`.

### `POST /projects/{sid}/storyboard/{index}/generate`
Generates one frame with the default image provider. Requires a configured image
provider; otherwise returns **409** (`No image generation provider is available …`).
Response includes frame metadata and `_image`.

### `POST /projects/{sid}/storyboard/generate-all`
Body **must** include `{ "confirm": true }`. Without it: **400**
(`Batch image generation needs explicit confirmation (confirm=true)`). Also 409 when no
image provider is configured. Runs as a background job.

### `POST /projects/{sid}/storyboard/approve`
Body `{ "index": 0, "approved": true }` for one frame, or
`{ "approved": true }` (omit `index`) for all frames. Only approved frames are used by
build unless `use_unapproved` is passed.

### `GET /projects/{sid}/storyboard/{index}/image`
Streams the frame image (`Cache-Control: no-cache`). 404 if unset/missing/outside the
project directory.

---

## 5. Build story → timeline

### `POST /projects/{sid}/build`
Body:

```json
{ "name": "AI Story", "settings": { "aspect": "16:9", "fps": 30, "voice": "m_vichet",
  "preset": "reading", "transition": "dissolve", "ken_burns": true, "gap": 0.6 },
  "use_unapproved": false, "stock": false }
```

Creates a real editor timeline project via the existing `new_project`/`run_docvideo`
pipeline, preferring approved storyboard images (`opts["storyboard_images"]`). Stores
`editor_pid` on the studio project, captures subtitles, sets stage `build`/`assembly`.
Response: `{ "job": "...", "editor_pid": "p_..." }`.

Open the result in the existing editor:
`/?project=<editor_pid>` (the editor also exposes an **AI Video Studio** button).

---

## 6. Auto editor (upload → transcribe → captions → assemble)

### `POST /projects/{sid}/upload`
`multipart/form-data`, field `file` (`.mp4/.mov/.mkv/.webm/...`).
- Validates extension, `max_upload_mb`, and duration vs `max_duration_s`.
- Copies the source into `projects/<sid>/source/` and creates the editor timeline
  project; **the original is never overwritten**.
- Response: `{ "job": "…", "editor_pid": "p_…", "media": { … }, "duration": 312.4 }`.

### `POST /projects/{sid}/transcribe`
Body:

```json
{ "language": "auto", "max_chars": 45, "model": "…" }
```

Uses the ASR default for the language (Khmer fine-tune for `km`, multilingual Whisper
otherwise). Background job. Writes `transcript.segments`.

### `PUT /projects/{sid}/captions`
Body `{ "segments": [{ "start": 0.0, "end": 2.0, "text": "…" }] }`. Saves edited
captions/subtitles. Returns the project.

### `POST /projects/{sid}/assemble`
Body:

```json
{ "ken_burns": true, "segments": [ … ], "caption_style": "outline",
  "cap_anim": "karaoke", "max_chars": 45 }
```

Builds the editor timeline with captions, persists subtitles, stage `assemble`.
Response `{ "job": "…", "editor_pid": "…" }`.

---

## 7. Dubbing (Chinese → Khmer)

Order matters: **transcribe → translate → separate → dub → assemble**.

### `POST /projects/{sid}/translate`
Body:

```json
{ "source": "auto", "target": "km", "mt_model": "1.3B",
  "asr_model": null, "speakers": "auto", "emotion": true }
```

Runs ASR (if needed) + NLLB translation, stores `translation.rows`
(`source`/`target`/times/speaker). Background job.

### `PUT /projects/{sid}/translation`
Body `{ "rows": [{ "start": 0.0, "end": 2.0, "target": "ខ្មែរ", … }] }`.
Saves human-edited translation (this is what TTS will read).

### `POST /projects/{sid}/separate`
Splits the source audio into dialogue vs background with HDemucs. Required before a
mute-original dub. Stores stems in `audio.stems`, sets `audio.separation`.
Response `{ "job": "…" }`.

### `POST /projects/{sid}/dub`
Body:

```json
{ "params": { "voice": "f_sreypov", "speed": 1.0, "pitch": 0, "style": "reading" },
  "keep_original": "muted" }
```

Synthesizes Khmer TTS per translated row with VoxCPM2 (fits each line into its time
slot). Background job. **Refuses to leave Chinese dialogue in the mix**: if separation
is missing and `keep_original` is `muted`, returns **409** telling the operator to run
separation first.

### `POST /projects/{sid}/assemble-dub`
Body:

```json
{ "keep_original": "muted", "fit": true, "subtitles": true,
  "caption_style": "outline", "cap_anim": "karaoke", "max_chars": 45 }
```

Mixes dubbed voice over the preserved background/music/SFX, writes subtitles, updates
the editor timeline. Background job. Response `{ "job": "…", "editor_pid": "…" }`.

> Separation preserves music/SFX; only the dialogue stem is replaced. The original
> audio is always kept on disk.

---

## 8. Subtitles

### `GET /projects/{sid}/subtitles?lang=km`
`{ "segments": [{ "start": 0.0, "end": 2.0, "text": "…" }], "lang": "km" }`.
Prefers `subtitles` store, then translation rows, then transcript.

### `PUT /projects/{sid}/subtitles`
Body `{ "segments": [ … ], "lang": "km" }`. Normalizes ordering/timing.

### `POST /projects/{sid}/subtitles/export`
Body `{ "format": "srt" | "vtt" | "ass", "lang": "km" }`.
Response `{ "file": "…", "name": "km.srt", "url": "/api/video-studio/projects/<sid>/subtitles/file/km.srt" }`.

### `GET /projects/{sid}/subtitles/file/{name}`
Streams the exported subtitle file (`text/plain; charset=utf-8`). Path-traversal safe.

---

## 9. Render

### `POST /projects/{sid}/render`
Body:

```json
{ "format": "mp4", "quality": "high", "encoder": "auto",
  "filename": "ai-video", "range": [0, 30] }
```

Renders from the linked editor timeline (`editor_pid`) via the existing `run_export`.
Background job; appends to `render.outputs[]`. Response `{ "job": "…", "editor_pid": "…" }`.
Poll the job for `status`, `progress`, `output`, `url`, `size`.

---

## 10. Jobs

### `GET /jobs`
Merged live + persisted history, newest first, max ~200.

```json
{ "jobs": [{ "id": "job_x", "project_id": "du_x", "kind": "render",
             "status": "running", "progress": 0.42, "stage": "render",
             "created": 0, "updated": 0, "error": "" }] }
```

### `GET /jobs/{jid}`
Single job. 404 if unknown.

### `POST /jobs/{jid}/cancel`
Requests cancellation. Response `{ "ok": true }`.

---

## 11. Media library

### `GET /media?q=&kind=`
`{ "items": [ { "id": "m_x", "name": "…", "kind": "video", "file": "x.mp4",
"size": 1, "duration": 12.0, "url": "/api/video-studio/media/file/x.mp4",
"scope": "studio" } ], "counts": { … } }`

### `POST /media`
`multipart/form-data`, field `file`. Accepted: images, video, audio. Enforces
`max_upload_mb`. Returns the media item with `url`.

### `DELETE /media/{mid}`
Removes index entry + file. `{ "ok": true }`.

### `GET /media/file/{name}`
Streams a media object with a guessed content type. Path-traversal safe.

---

## 12. Voices

### `GET /voices`
```json
{ "voices": [ { "id": "m_vichet", "name": "…", "gender": "male", … } ],
  "presets": [ … ],
  "provider": { "id": "local-voxcpm", "status": "available", "…": "…" },
  "khmer_supported": true }
```

### `GET /editor-projects`
Existing timeline projects usable as render/build targets. `{ "projects": [ … ] }`.

---

## 13. Providers

### `GET /providers`
Returns the catalog with **truthful** availability (module presence + key presence) and
never any secret:

```json
{ "categories": [ { "id": "llm", "name": "LLM / Script", "icon": "✍️" } ],
  "providers": [ { "id": "local-qwen", "name": "Local Qwen 2.5-3B", "category": "llm",
    "kind": "local", "enabled": true, "default": true,
    "status": "available", "has_key": false, "requires_key": false,
    "config": { … }, "note": "…" } ] }
```

`status ∈ available | needs_key | disabled | unavailable | error`.
`unavailable` means a required module/runtime is missing; the UI must show that, never
pretend the provider works.

### `PATCH /providers/{pid}`
Body (any subset):

```json
{ "enabled": true, "default": false,
  "config": { "base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini" },
  "api_key": "sk-…" }
```

`api_key` is encrypted with Fernet and stored; an empty string clears the stored key.
Sending `default: true` clears the default flag on the other providers in the category.
Response: the provider view row (no key).

### `POST /providers/{pid}/test`
Runs a **real** connectivity check:
- local providers: required modules present, FFmpeg available, model path resolvable;
- HTTP providers: `POST {base_url}/models` or a 1-token chat with the stored key;
- Wikimedia: a live search request.

Response `{ "ok": true|false, "status": "...", "detail": "..." }`. A failure is reported
as a failure — it is never converted into a fake success.

### Version history (autosave / restore points)

A restore point is written automatically before every mutating step (script save,
generate, storyboard, approve, build, captions, translate, separate, dub, subtitles,
render). Identical consecutive snapshots are de-duplicated and only the newest 40 are
kept per project under `studio_data/projects/{sid}/versions/studio/`.

- `GET /projects/{sid}/versions` → `{ "versions": [{ "name", "label", "at", "bytes", "fingerprint" }], "current": <updated> }`
- `POST /projects/{sid}/versions` `{ "label": "manual" }` → create one now (always writes).
- `POST /projects/{sid}/versions/{name}/restore` → restores that snapshot; the pre-restore
  state is itself saved as a `before-restore` snapshot so the action is undoable.
- `DELETE /projects/{sid}/versions/{name}` → delete one restore point.

### Export / import bundle

- `GET /projects/{sid}/export` → downloads a portable `.zip` containing `project.json`,
  `manifest.json` (with a `path_map` for path rewriting) and `files/…` media. The internal
  `cache/` folder is skipped.
- `POST /import` (multipart `file`) → validates the archive (rejects absolute/`..` paths),
  restores it as a **new** project, rewrites recorded absolute paths into the new folder,
  and clears `editor_pid`/render outputs (a timeline is not portable).

### Projects: tags, search, sort

`GET /projects` accepts `q` (title/description/tags), `tag`, `sort` (`updated|created|title|status`),
`order` (`asc|desc`) and returns `{ "projects": [...], "tags": [...] }`.
`PUT /projects/{sid}/tags` `{ "tags": ["khmer","demo"] }` stores up to 20 unique tags.

### Global render queue

Queued renders run sequentially (one at a time) in a background worker and survive a
page reload; in-flight items are re-queued on server restart. State is persisted to
`studio_data/queue.json`.

- `POST /projects/{sid}/queue` `{ format, quality, encoder, filename }` → enqueue (requires a built timeline).
- `GET /queue` → `{ "running": [...], "queued": [...], "history": [...], "count": n }`.
- `POST /queue/{qid}/cancel` → cancel a queued item (or request cancellation of the running one).
- `DELETE /queue/{qid}` → remove a finished/failed/cancelled item.

---

## 14. Complete endpoint index

| # | Method | Path |
|---|---|---|
| 1 | GET | `/dashboard` |
| 2 | GET | `/system` |
| 3 | PATCH | `/system/settings` |
| 4 | GET | `/projects` |
| 5 | POST | `/projects` |
| 6 | GET | `/projects/{sid}` |
| 7 | PATCH | `/projects/{sid}` |
| 8 | DELETE | `/projects/{sid}` |
| 9 | POST | `/projects/{sid}/duplicate` |
| 10 | POST | `/projects/{sid}/archive` |
| 11 | POST | `/projects/{sid}/restore` |
| 12 | POST | `/projects/{sid}/document` |
| 13 | POST | `/projects/{sid}/script/generate` |
| 14 | PUT | `/projects/{sid}/script` |
| 15 | POST | `/projects/{sid}/scenes/{index}/split` |
| 16 | POST | `/projects/{sid}/scenes/{index}/merge` |
| 17 | DELETE | `/projects/{sid}/scenes/{index}` |
| 18 | POST | `/projects/{sid}/scenes/{index}/duplicate` |
| 19 | POST | `/projects/{sid}/characters/detect` |
| 20 | PUT | `/projects/{sid}/characters` |
| 21 | POST | `/projects/{sid}/storyboard/plan` |
| 22 | GET | `/storyboard/search` |
| 23 | POST | `/projects/{sid}/storyboard/{index}/stock` |
| 24 | POST | `/projects/{sid}/storyboard/{index}/upload` |
| 25 | POST | `/projects/{sid}/storyboard/{index}/generate` |
| 26 | POST | `/projects/{sid}/storyboard/generate-all` |
| 27 | POST | `/projects/{sid}/storyboard/approve` |
| 28 | GET | `/projects/{sid}/storyboard/{index}/image` |
| 29 | POST | `/projects/{sid}/build` |
| 30 | POST | `/projects/{sid}/upload` |
| 31 | POST | `/projects/{sid}/transcribe` |
| 32 | PUT | `/projects/{sid}/captions` |
| 33 | POST | `/projects/{sid}/assemble` |
| 34 | POST | `/projects/{sid}/translate` |
| 35 | PUT | `/projects/{sid}/translation` |
| 36 | POST | `/projects/{sid}/separate` |
| 37 | POST | `/projects/{sid}/dub` |
| 38 | POST | `/projects/{sid}/assemble-dub` |
| 39 | GET | `/projects/{sid}/subtitles` |
| 40 | PUT | `/projects/{sid}/subtitles` |
| 41 | POST | `/projects/{sid}/subtitles/export` |
| 42 | GET | `/projects/{sid}/subtitles/file/{name}` |
| 43 | POST | `/projects/{sid}/render` |
| 44 | GET | `/jobs` |
| 45 | GET | `/jobs/{jid}` |
| 46 | POST | `/jobs/{jid}/cancel` |
| 47 | GET | `/media` |
| 48 | POST | `/media` |
| 49 | DELETE | `/media/{mid}` |
| 50 | GET | `/media/file/{name}` |
| 51 | GET | `/voices` |
| 52 | GET | `/editor-projects` |
| 53 | GET | `/providers` |
| 54 | PATCH | `/providers/{pid}` |
| 55 | POST | `/providers/{pid}/test` |
| 56 | PUT | `/projects/{sid}/tags` |
| 57 | GET | `/projects/{sid}/versions` |
| 58 | POST | `/projects/{sid}/versions` |
| 59 | POST | `/projects/{sid}/versions/{name}/restore` |
| 60 | DELETE | `/projects/{sid}/versions/{name}` |
| 61 | GET | `/projects/{sid}/export` |
| 62 | POST | `/import` |
| 63 | GET | `/queue` |
| 64 | POST | `/projects/{sid}/queue` |
| 65 | POST | `/queue/{qid}/cancel` |
| 66 | DELETE | `/queue/{qid}` |

## 15. UI routes

| Path | Content |
|---|---|
| `/` | existing Khmer Video Studio editor |
| `/ai-studio` | AI Video Studio hub (16 sections) |
| `/ai-studio?project=<sid>` | hub opened on a specific studio project |
| `/?project=<pid>` | editor opened on a specific timeline project |
| `/files/...` | existing project media mount |
| `/api/stock/file/{name}` | existing stock image cache |
| `/api/jobs/{jid}` | existing editor job status |

## 16. Example: full dubbing session

```bash
BASE=http://127.0.0.1:7870/api/video-studio

# 1. create project
SID=$(curl -s -X POST $BASE/projects -H 'Content-Type: application/json' \
  -d '{"title":"Chinese clip","type":"dubbing"}' | python -c 'import sys,json;print(json.load(sys.stdin)["id"])')

# 2. upload source (never overwritten)
curl -s -F "file=@clip.mp4" $BASE/projects/$SID/upload

# 3. translate
curl -s -X POST $BASE/projects/$SID/translate -H 'Content-Type: application/json' \
  -d '{"source":"zh","target":"km"}'      # -> {"job": "..."}

# 4. review edits, then separate stems (required before muting original)
curl -s -X POST $BASE/projects/$SID/separate # -> {"job": "..."}

# 5. synthesize Khmer voices
curl -s -X POST $BASE/projects/$SID/dub -H 'Content-Type: application/json' \
  -d '{"params":{"voice":"f_sreypov"},"keep_original":"muted"}'

# 6. mix + subtitles + timeline
curl -s -X POST $BASE/projects/$SID/assemble-dub -H 'Content-Type: application/json' \
  -d '{"keep_original":"muted","subtitles":true}'

# 7. render
curl -s -X POST $BASE/projects/$SID/render -H 'Content-Type: application/json' \
  -d '{"quality":"high"}'

# poll any job
curl -s $BASE/jobs/<jid>
```
