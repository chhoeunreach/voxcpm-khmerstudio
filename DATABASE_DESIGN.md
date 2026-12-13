# Database Design — AI Video Production Platform

Date: 2026-12-10
Status: implemented (file-backed persistence, versioned JSON)

## 1. Why there is no SQL database

The host repository is a **local, single-user studio**: FastAPI + static JS + JSON
project folders, bound to `127.0.0.1`. It has no users, no ORM, no migrations and no
database server. Introducing Postgres/MySQL/SQLite would change the deployment model,
break the "download ZIP and run `start_studio.bat`" promise, and add operational cost
for a platform that only ever serves one desktop.

The AI Video Studio therefore follows the existing convention: **atomic JSON documents
on disk**, organized into a small number of well-defined stores. This is a deliberate
design decision, not a stub. The schema is documented below, versioned, and isolated
behind `scripts/studio/aistudio/store.py` so it can be replaced by a SQL repository
later without touching routes or services.

> `PROJECT_ANALYSIS.md` §4 already records this constraint: "No DB means migrations/
> tables can only be satisfied as a versioned JSON schema (documented) unless we
> introduce SQLite (additive)."

## 2. Storage layout

```text
<repo root>/
├─ studio_data/                       # NEW hub persistence (AI Video Studio)
│  ├─ projects/<sid>.json             # one AI Studio project (source of truth)
│  ├─ projects/<sid>/                 # per-project binary assets
│  │  ├─ storyboard/                  # frame images (stock/upload/generated)
│  │  ├─ subtitles/                   # SRT / VTT / ASS exports
│  │  ├─ source/                      # uploaded original video (never overwritten)
│  │  ├─ audio/                       # TTS output, separated stems, mixes
│  │  └─ renders/                     # rendered MP4 outputs
│  ├─ media/index.json                # shared media library index
│  ├─ media/<mid>/                    # shared media objects
│  ├─ cache/                          # transient analysis/thumbnail cache
│  ├─ activity.json                   # append-only activity log (last 500)
│  ├─ jobs.json                       # persisted job history (restart-safe view)
│  ├─ settings.json                   # global studio settings
│  ├─ usage.json                      # counters (generation, render seconds, ...)
│  ├─ providers.json                  # provider config + encrypted keys
│  └─ .secret.key                     # Fernet key for provider secrets (0600)
│
├─ projects/<pid>/project.json        # EXISTING editor timeline project (unchanged)
├─ projects/<pid>/{media,exports,cache}/
└─ resources/                         # EXISTING voices/presets/topics/fonts (unchanged)
```

Hard rules:

- The existing `projects/<pid>/project.json` format is **never modified in place by the
  hub** except through the existing editor helpers; the original upload is preserved.
- The hub never overwrites a source video. Renders and mixes are new files.
- Every JSON write is atomic: write `<file>.tmp`, then `Path.replace()`.
- All text is UTF-8 with `ensure_ascii=False` so Khmer survives round-trips.

## 3. Entities

### 3.1 Studio project — `studio_data/projects/<sid>.json`

`sid` matches `^(story|au|du)_[a-f0-9]{10}$` (prefix by type) and is validated against
`^[A-Za-z0-9_\-]+$` before any path is built.

```jsonc
{
  "id": "story_a1b2c3d4e5",
  "title": "រឿងនិទានខ្មែរ",
  "description": "",
  "type": "story",                  // story | autoedit | dubbing
  "status": "draft",                // draft|uploaded|analyzing|generating|processing|
                                    // rendering|completed|failed|cancelled|archived
  "owner": "local",
  "source_lang": "auto",
  "target_lang": "km",
  "editor_pid": "p_xxx",            // linked editor timeline project (nullable)
  "media_id": "m_xxx",              // shared media library entry (nullable)
  "created": 1765000000.0,          // unix seconds (float)
  "updated": 1765000100.0,
  "deleted": false,                 // soft delete
  "archived": false,                // archive flag
  "settings": {
    "width": 1920, "height": 1080, "fps": 30, "aspect": "16:9",
    "style": "cinematic", "audience": "general", "duration": 60,
    "voice": "m_vichet", "preset": "reading", "captions": true,
    "target_lang": "km"
  },
  "stages": [                       // workflow progress per project type
    { "key": "script", "label": "អត្ថបទ", "status": "done", "note": "", "updated": 0 }
  ],
  "script": {
    "title": "", "topic": "", "source_text": "",
    "scenes": [ /* see 3.2 */ ],
    "moods": [], "words": 0
  },
  "characters": [ /* see 3.3 */ ],
  "storyboard": {
    "frames": [ /* see 3.4 */ ],
    "approved": false
  },
  "transcript": {
    "language": "auto",
    "segments": [{ "start": 0.0, "end": 2.0, "text": "…", "speaker": "SPEAKER_00" }],
    "speakers": []
  },
  "translation": {
    "source": "auto", "target": "km",
    "rows": [{ "start": 0.0, "end": 2.0, "source": "中文", "target": "ខ្មែរ",
               "speaker": "SPEAKER_00", "approved": true }]
  },
  "audio": {
    "stems": { "vocals": "audio/vocals.wav", "background": "audio/background.wav" },
    "mix":   { "file": "audio/dub_mix.wav", "duration": 42.5 },
    "separation": "done"            // null | running | done | error
  },
  "render": { "outputs": [ /* see 3.6 */ ] }
}
```

`script.moods` / `script.words` are derived counters used by the UI; they are cheap to
recompute and never authoritative.

### 3.2 Scene — `script.scenes[]`

```jsonc
{
  "id": "sc_ab12",
  "number": 1,
  "title": "ការបើករឿង",
  "description": "ព្រៃព្រឹក…",
  "narration": "នៅក្នុងភូមិ…",
  "dialogue": [{ "speaker": "សុភា", "text": "សួស្តី!" }],
  "action": "ដើរចូល",
  "environment": "ព្រៃ",
  "emotion": "calm",
  "camera_angle": "wide",
  "camera_movement": "slow pan",
  "lighting": "golden hour",
  "duration_sec": 8.0,
  "visual_prompt": "cinematic 2D storybook illustration …",
  "transition": "dissolve",
  "status": "draft"                 // draft | ready
}
```

Normalization rules live in `aistudio/content.py`
(`normalize_scenes`, `split_scene`, `merge_scenes`) and guarantee stable `id`/`number`.

### 3.3 Character — `characters[]`

```jsonc
{
  "id": "ch_x1",
  "name": "សុភា",
  "gender": "female",
  "age_group": "child",
  "role": "protagonist",
  "personality": "kind",
  "appearance": "…",
  "clothing": "…",
  "voice_profile": "f_sreypov",
  "reference_image": "",
  "description_prompt": "consistent 2D character sheet …"
}
```

Voice assignment is stored on the character (`voice_profile`) and reflected in the
project `settings.voice` default; there is no separate join table because there is one
voice per character per project.

### 3.4 Storyboard frame — `storyboard.frames[]`

```jsonc
{
  "index": 0,
  "scene": 1,
  "prompt": "…",
  "file": "storyboard/001_stock.jpg",   // relative to project dir; "" if empty
  "source": "stock",                     // stock | upload | generated | none
  "license": "CC0",
  "credit": "Photo: … / Wikimedia Commons",
  "approved": false,
  "meta": { "provider": "wikimedia-stock", "url": "…" }
}
```

Only frames with `approved: true` (or an explicit `use_unapproved` build flag) are
passed to the editor as `opts["storyboard_images"]`.

### 3.5 Render output — `render.outputs[]`

```jsonc
{
  "id": "out_1",
  "file": "renders/ai-video_20261210.mp4",
  "url": "/api/video-studio/projects/<sid>/file/renders/…",  // served by route
  "duration": 42.5,
  "size": 12345678,
  "created": 1765000200.0,
  "quality": "high",
  "format": "mp4"
}
```

Renders are appended, never replaced, so history is preserved.

### 3.6 Media library — `studio_data/media/index.json`

```jsonc
[{
  "id": "m_xxx",
  "name": "interview.mp4",
  "kind": "video",                  // video | audio | image
  "path": "media/m_xxx/interview.mp4",
  "size": 99887766,
  "duration": 312.4,
  "width": 1920, "height": 1080,
  "created": 1765000000.0,
  "project": "du_xxx"               // optional origin project
}]
```

Media is soft-referenced by `project.media_id`; deleting an index entry removes the
index record and, when requested, the folder. Projects keep their own source copy.

### 3.7 Job history — `studio_data/jobs.json`

```jsonc
[{
  "id": "job_xxx",
  "project_id": "du_xxx",
  "kind": "transcribe",            // transcribe|translate|dub|separate|render|build|...
  "status": "running",             // running|done|error|cancelled
  "progress": 0.42,
  "stage": "asr",
  "created": 1765000000.0,
  "updated": 1765000010.0,
  "error": ""
}]
```

Live status lives in the existing in-memory `JOBS` dict; `jobs.json` is the durable
history used to repopulate the History screen after restart. `GET /jobs` merges both.

### 3.8 Settings — `studio_data/settings.json`

```json
{
  "max_upload_mb": 2048,
  "max_duration_s": 7200,
  "max_concurrent_jobs": 2,
  "default_resolution": "1080p",
  "allow_4k": false,
  "render_quality": "high",
  "monthly_generation_limit": 0,
  "theme": "dark"
}
```

### 3.9 Usage — `studio_data/usage.json`

Free-form counters incremented by `StudioStore.add_usage()`, e.g. `jobs`, `jobs_render`,
`images_generated`, `stock_images`, `render_seconds`, `tts_chars`, `translated_chars`.
Costs are reported as `0` for local providers; remote cost is the operator's contract.

### 3.10 Activity log — `studio_data/activity.json`

```jsonc
[{ "id": "act_x", "kind": "project.created", "message": "បង្កើតគម្រោង …",
   "project": "sp_xxx", "created": 1765000000.0 }]
```

Append-only, trimmed to the last 500 entries.

### 3.11 Provider configuration — `studio_data/providers.json`

```jsonc
{
  "openai-llm": {
    "enabled": false,
    "config": { "base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini" },
    "key": "gAAAAA…"                 // Fernet ciphertext; never returned in plaintext
  }
}
```

The Fernet key is generated on first use into `studio_data/.secret.key`
(`chmod 0600` where supported). API keys are accepted through
`PATCH /providers/{id}` and are **never** included in any GET response — the API
returns `has_key: true/false` only.

## 4. Relationships

There is no referential integrity engine; the following invariants are enforced in
`store.py` / `services.py`:

| Parent | Child | Rule |
|---|---|---|
| Studio project | editor timeline project | `editor_pid` points into `projects/<pid>/`; created on build/assemble |
| Studio project | media library | `media_id` is optional; copies are kept per project |
| Studio project | storyboard frames | index-based, stored inside the project JSON |
| Studio project | audio stems/mix | files under `studio_data/projects/<sid>/audio/` |
| Studio project | renders | appended to `render.outputs[]` |
| Job | studio project | `project_id` soft link; jobs survive project deletion (history) |
| Activity | any | `project` soft link; never blocks deletion |

Validation on create/update:

- `type ∈ {story, autoedit, dubbing}`;
- `status ∈ PROJECT_STATUS`;
- `title` trimmed to 120 chars; `description` to 2000;
- scene/character/subtitle arrays normalized and re-indexed;
- uploads restricted by extension + `max_upload_mb` + `max_duration_s`;
- storyboard images restricted to `.png/.jpg/.jpeg/.webp`.

## 5. Concurrency & durability

- One process, many threads. All mutations are read-modify-write on a single JSON doc.
- Writes are atomic at the file level; the platform is single-user so lost-update risk
  is limited to concurrent browser tabs editing the same project.
- Long jobs run on daemon threads and record progress through the shared `JOBS` dict.
- `jobs.json` is rewritten on each job transition; if the process dies mid-job, the
  record remains `running` and is reported as stale by the History view.
- Backups: copy `studio_data/` and `projects/` while the server is stopped (or while
  idle). `studio_data/.secret.key` must be backed up with `providers.json`, otherwise
  stored API keys become undecryptable (re-enter them after restore).

## 6. Retention & deletion

- `DELETE /projects/{sid}` = soft delete (`deleted: true`); restore with `POST /restore`.
- `DELETE /projects/{sid}?hard=true` removes the JSON document and its folder.
- `DELETE /media/{mid}` removes the index entry and media folder.
- Activity log is capped at 500 entries.
- Jobs view is capped at the most recent 200 records.
- Renders are never auto-pruned; operators manage disk manually.

## 7. Migration path to SQL (future, optional)

The store is intentionally narrow. A future SQLite/Postgres implementation can map as:

| JSON location | Table | Primary key |
|---|---|---|
| `studio_data/projects/*.json` | `studio_projects` | `id` |
| `script.scenes[]` | `scenes` | `(project_id, id)` |
| `characters[]` | `characters` | `(project_id, id)` |
| `storyboard.frames[]` | `storyboard_frames` | `(project_id, "index")` |
| `transcript.segments[]` | `transcript_segments` | `(project_id, seq)` |
| `translation.rows[]` | `translation_rows` | `(project_id, seq)` |
| `render.outputs[]` | `renders` | `id` |
| `media/index.json` | `media_assets` | `id` |
| `jobs.json` | `jobs` | `id` |
| `activity.json` | `activity` | `id` |
| `providers.json` | `providers` | `id` |

Because every access goes through `StudioStore`, the service layer does not need to
change. A one-shot migration script would read each JSON document and insert rows in a
transaction per project.

## 8. Schema versioning

Each project document is treated as **schema v1** (this document). Additive fields are
allowed without a version bump; breaking changes must bump a `schema_version` field and
ship a migration that upgrades documents in place. No such migration exists yet, and
none is required for the current release.
