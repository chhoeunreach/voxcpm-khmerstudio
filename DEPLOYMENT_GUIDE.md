# Deployment Guide

Date: 2026-12-10
Target: Windows 10/11 local workstation (the app is a single-user desktop studio).

## 1. Prerequisites

| Requirement | Notes |
|---|---|
| Windows 10/11, PowerShell 5.1+ | the installer/boot scripts are `.bat`/`.ps1` |
| Python 3.11 | installed to `%USERPROFILE%\voxcpm2-khmer` by the bootstrap script |
| FFmpeg + FFprobe on `PATH` | `winget install Gyan.FFmpeg`; verify `ffmpeg -version` |
| NVIDIA GPU 8 GB+ (recommended) | CPU works but LLM/TTS/ASR are slow |
| RAM 16 GB+ | models are lazy-loaded; only one heavy model should run at a time |
| Disk 15 GB+ free | model weights + projects + renders |
| Optional `pdftotext` | needed only for PDF document import (Git for Windows provides one) |

No database server, Redis, Node.js, or web server is required. The Python app serves
both the API and the static UI.

## 2. First-time install

```powershell
# from the repository root
powershell -ExecutionPolicy Bypass -File ".\scripts\install_voxcpm2.ps1"
winget install Gyan.FFmpeg
```

Optional: pre-download the Khmer model and install CPU-only PyTorch.

```powershell
powershell -ExecutionPolicy Bypass -File ".\scripts\install_voxcpm2.ps1" -ModelId "ravuthz/VoxCPM2-khmer" -DownloadModel
powershell -ExecutionPolicy Bypass -File ".\scripts\install_voxcpm2.ps1" -CpuOnly
```

## 3. Start

```text
Double-click start_studio.bat
```

The script:

1. switches the console to UTF-8 (`chcp 65001`) for Khmer output;
2. locates `%USERPROFILE%\voxcpm2-khmer\.venv\Scripts\python.exe`;
3. installs the small required packages (`fastapi`, `uvicorn`, `python-multipart`,
   `python-pptx`, `python-docx`, `khmer-nltk`) if missing;
4. runs `scripts/studio/server.py`, which binds **127.0.0.1:7870** and opens the browser.

Open:

- `http://127.0.0.1:7870/` — existing Khmer Video Studio editor;
- `http://127.0.0.1:7870/ai-studio` — AI Video Studio hub.

### Manual start

```powershell
$py = "$env:USERPROFILE\voxcpm2-khmer\.venv\Scripts\python.exe"
& $py "scripts\studio\server.py"
# custom port:
& $py "scripts\studio\server.py" --port 7871
```

### Safe exposure (optional)

The app has **no authentication**. Keep it on `127.0.0.1`. To reach it from another
machine, put it behind a VPN or a reverse proxy that enforces auth and TLS, and only
expose the specific routes you need. Do not port-forward it to the internet.

## 4. Directory layout at runtime

```text
<repo>/
├─ scripts/studio/server.py          # entrypoint
├─ scripts/studio/aistudio/          # AI Studio backend modules
├─ scripts/studio/static/            # editor UI (existing)
├─ scripts/studio/static/aistudio/   # hub UI
├─ projects/<pid>/                   # existing editor projects (timeline + media)
├─ studio_data/                      # NEW hub persistence (see DATABASE_DESIGN.md)
├─ resources/                        # voices, presets, topics, fonts
├─ outputs/                          # legacy outputs
└─ start_studio.bat
```

Create `studio_data/` automatically on first start; do not delete it while the server
is running.

## 5. Configuration

| Where | What |
|---|---|
| `studio_data/settings.json` | upload/duration limits, concurrency, render quality, theme |
| `studio_data/providers.json` | provider enable/default/config + encrypted keys |
| `studio_data/.secret.key` | Fernet key for provider secrets |
| AI Studio → Settings | same settings via `PATCH /api/video-studio/system/settings` |
| AI Studio → Providers | enable/test providers, set defaults |

Environment variables for remote keys are documented in
`AI_PROVIDER_CONFIGURATION.md` §4.3.

## 6. Upgrade

1. Stop the server (close the console / `Ctrl+C`).
2. Back up `studio_data/` and `projects/` (see §8).
3. Replace the application files.
4. Start again. JSON documents are additive; existing `project.json` files are read
   unchanged. No migration step is required for the current schema v1.

If a future schema bump ships, follow the migration notes in `DATABASE_DESIGN.md` §8.

## 7. Tests

```powershell
$py = "$env:USERPROFILE\voxcpm2-khmer\.venv\Scripts\python.exe"

# AI Studio hub (store, providers, content, routes)
& $py "scripts\studio\test_aistudio_hub.py"

# existing suites
& $py "scripts\studio\test_aistudio_p0.py"
& $py "scripts\studio\test_captions.py"
& $py "scripts\studio\test_aifx.py"
& $py "scripts\studio\test_slice.py"
& $py "scripts\studio\test_topic_ideas.py"
```

Expected: all pass. The hub test uses temporary directories and does not touch real
projects or download models.

### Fast smoke check

```powershell
& $py -c "from fastapi.testclient import TestClient; import sys; sys.path.insert(0,'scripts/studio'); import server; c=TestClient(server.app); print(c.get('/ai-studio').status_code, c.get('/api/video-studio/dashboard').status_code, len(c.get('/api/video-studio/voices').json()['voices']), len(c.get('/api/video-studio/providers').json()['providers']))"
# expected: 200 200 12 9
```

## 8. Backup & restore

Back up while the server is stopped (or idle):

```powershell
$stamp = Get-Date -Format yyyyMMdd-HHmm
Compress-Archive -Path studio_data,projects,resources -DestinationPath "backup-$stamp.zip"
```

Restore by extracting the archive over the repository root. Keep
`studio_data/.secret.key` and `studio_data/providers.json` together, otherwise stored
API keys cannot be decrypted and must be re-entered.

## 9. Troubleshooting

| Symptom | Fix |
|---|---|
| `Python environment not found` | run `scripts/install_voxcpm2.ps1` |
| Port 7870 already in use | `server.py --port 7871`, or stop the other process |
| Khmer text shows as `?` in console | use `start_studio.bat` (sets `chcp 65001`) |
| `ffmpeg`/`ffprobe` not found | install FFmpeg and reopen the terminal so `PATH` refreshes |
| Provider shows `unavailable` | a Python module/runtime is missing; run its **Test** for the exact reason |
| Provider shows `needs_key` | configure the key (encrypted) or set `OPENAI_API_KEY` |
| Script generation is slow / OOM | close other apps; Qwen + NLLB are large; GPU recommended |
| Dubbing returns 409 about separation | run **Separate** first (required to mute original dialogue without losing music/SFX) |
| Batch image generation returns 400 | send `confirm: true`; this guard prevents surprise spend |
| No image generation available | configure `openai-image`, or use stock/upload frames |
| Render fails | check the job error; confirm the project has a linked editor timeline and FFmpeg works |
| Hub page loads but is empty | hard-refresh (`Ctrl+F5`) to bypass cached `app.js` |
| Existing editor broken after upgrade | confirm `/` still returns 200; no existing routes were removed |

## 10. Operational notes

- Long jobs run on daemon threads and survive request completion; the job history is
  persisted, but a job interrupted by shutdown stays `running` until the process
  restarts.
- Only one heavy model should be resident at a time; the existing code lazy-loads and the
  pipeline runs steps sequentially.
- Do not expose `studio_data/` through a web server; it contains encrypted secrets.
- Renders are never auto-deleted; monitor disk usage on the Dashboard.
- The original uploaded video is always preserved; renders and mixes are new files.
