# AI Provider Configuration

Date: 2026-12-10
Implementation: `scripts/studio/aistudio/providers.py`
UI: AI Studio → **Providers** (`/ai-studio` → Providers)

## 1. Design rules

1. **Adapters only.** A capability (script, translation, TTS, ASR, separation, image,
   media) goes through a provider adapter. No vendor call is hard-coded in a route.
2. **Truthful availability.** A provider reports `available` only when its runtime
   modules (and key, if remote) are actually present. Missing pieces report
   `unavailable` / `needs_key`, never a fake success.
3. **Secrets never reach the browser.** Remote API keys are encrypted at rest and
   GET responses only expose `has_key: true|false`.
4. **No invented capability.** There is deliberately **no video-generation adapter**
   because no supported engine exists in this repo. The UI shows the limitation.
5. **Offline by default.** All defaults are local models; the studio works without any
   internet connection or API key.

## 2. Provider catalog

| id | Name | Category | Kind | Key | Default | Notes |
|---|---|---|---|---|---|---|
| `local-qwen` | Local Qwen 2.5-3B | llm | local | no | ✅ | `dubfit.chat()`; weights (~6 GB) on first use |
| `local-nllb` | Meta NLLB-200 | translation | local | no | ✅ | 1.3B default; downloads on first use |
| `local-voxcpm` | VoxCPM2 Khmer | tts | local | no | ✅ | 48 kHz, voice cloning; GPU recommended |
| `local-whisper-khmer` | Whisper Khmer fine-tune | asr | local | no | ✅ | `seanghay/whisper-small-khmer-v2`, medium |
| `local-whisper-multi` | Whisper large-v3-turbo | asr | local | no | — | multilingual / language ID |
| `local-demucs` | HDemucs (torchaudio) | separation | local | no | ✅ | dialogue vs music/SFX stems |
| `wikimedia-stock` | Wikimedia Commons | media | wikimedia | no | ✅ | licence-checked photos + credit |
| `openai-llm` | OpenAI-compatible LLM | llm | http | ✅ | — | chat models; OpenAI/Azure/vLLM |
| `openai-image` | OpenAI-compatible Image | image | http | ✅ | — | `/images/generations` for storyboards |
| `local-sd` | Local Stable Diffusion | image | local-http | no | — | Automatic1111 `/sdapi/v1/txt2img`; offline, no key. Unavailable until the server URL answers |

`GET /api/video-studio/providers` returns this catalog plus live status; category icons
come from `CATEGORIES`.

Status values:

| status | Meaning |
|---|---|
| `available` | enabled, runtime present (and key present for remote) |
| `needs_key` | remote provider enabled but no key configured |
| `disabled` | operator disabled it |
| `unavailable` | a required Python module / FFmpeg / model is missing |
| `error` | last connection test failed |

## 3. Local providers

### 3.1 Installation

Local providers use the project venv (Python 3.11):

```powershell
$py = "$env:USERPROFILE\voxcpm2-khmer\.venv\Scripts\python.exe"
& $py -m pip install torch torchaudio transformers cryptography
# VoxCPM2 / voice cloning:
powershell -ExecutionPolicy Bypass -File .\scripts\install_voxcpm2.ps1
# FFmpeg (required for audio/video):
winget install Gyan.FFmpeg
```

Model weights download on first use and are cached by Hugging Face. Plan disk space:
Qwen ~6 GB, NLLB 1.3B ~2.5 GB, VoxCPM2 ~2 GB, Whisper large ~3 GB, HDemucs ~80 MB.

### 3.2 Truthful checks

`POST /providers/local-qwen/test` checks module specs (`torch`, `transformers`,
`dubfit`) without importing gigabytes. `local-voxcpm` additionally requires `ffmpeg` on
`PATH`. If a check fails, the UI shows the exact missing dependency and the workflow
that depends on it stays disabled with a clear message.

### 3.3 Default selection & fallbacks

- `local-qwen` is the default LLM. If it cannot load, script generation falls back to a
  deterministic, documented scene template (still real output, clearly labelled).
- `local-nllb` is the default translator. If unavailable, translation reports an error;
  it does not silently pass Chinese text through as if translated.
- `local-voxcpm` is the default TTS. Dubbing requires it; without it the `dub` step
  fails with a 409 and instructions, rather than producing a silent/empty track.
- `local-demucs` is required to mute original dialogue safely. If separation is missing,
  `assemble-dub` refuses to leave the original Chinese dialogue in the mix.

## 4. Remote providers (optional)

Remote providers are the only place secrets are involved. They are disabled by default.

### 4.1 Configure in the UI

1. Open `/ai-studio` → **Providers**.
2. Choose `openai-llm` or `openai-image`.
3. Set `base_url`, `model` (and `size` for images).
4. Paste the API key and click **Save**; then **Enable** and **Set default** if desired.
5. Click **Test** — a real request is made.

### 4.2 Configure via API

```bash
curl -X PATCH http://127.0.0.1:7870/api/video-studio/providers/openai-llm \
  -H 'Content-Type: application/json' \
  -d '{"enabled":true,"default":true,
       "config":{"base_url":"https://api.openai.com/v1","model":"gpt-4o-mini"},
       "api_key":"sk-..."}'
```

Clearing a key: send `{"api_key": ""}`. The response never echoes it.

### 4.3 Environment variables

Keys may also come from the environment (useful for CI or shared machines). The stored
encrypted key takes precedence; the environment is the fallback:

| Provider | Variable |
|---|---|
| `openai-llm`, `openai-image` | `OPENAI_API_KEY` |
| any other remote id | `AI_STUDIO_<ID_UPPER_SNAKE>_KEY` (e.g. `AI_STUDIO_MY_PROVIDER_KEY`) |

Environment keys are never written to disk and never returned by the API.

### 4.4 Supported endpoints

- Chat: `POST {base_url}/chat/completions` (OpenAI-compatible schema).
- Image: `POST {base_url}/images/generations`, response `data[0].b64_json` or `url`.
- Test: `GET {base_url}/models` (fallback: a 1-token chat).

Compatible gateways include OpenAI, Azure OpenAI-compatible proxies, local vLLM,
LM Studio, Ollama's OpenAI endpoint, and most aggregators.

### 4.5 Costs & limits

Local providers cost `0`. Remote cost depends on the operator's contract; the studio
reports `estimated_usd: 0` and documents that remote billing is external. Global limits
in `studio_data/settings.json`:

- `max_upload_mb` (default 2048)
- `max_duration_s` (default 7200)
- `max_concurrent_jobs` (default 2)
- `monthly_generation_limit` (0 = unlimited)

Batch image generation always requires `confirm=true` to avoid surprise spend.

## 4A. Local Stable Diffusion (`local-sd`, offline image)

Storyboard images can be generated entirely offline with a local Automatic1111 server —
no cloud key. This is a real adapter: it calls `/sdapi/v1/txt2img` and writes the returned
PNG bytes. It is **not** a mock, and it is reported honestly as unavailable until configured.

1. Launch Automatic1111 with the API enabled, e.g. `webui.bat --api --listen`.
2. It serves at something like `http://127.0.0.1:7860`.
3. In `/ai-studio` → **Providers** → `local-sd`: set `base_url` to that URL, then **Enable**.
4. Click **Test**. Status becomes `available` only when `/sdapi/v1/options` answers; otherwise
   the note explains the failure (`Set the local server URL…` or `cannot reach <url>`).

Optional config: `steps` (default 25), `width`/`height` (default 1024×576), `sampler`
(default `Euler a`). If no image provider is available, the storyboard still works with
approved Wikimedia stock photos or manual upload.

## 5. Encryption at rest

- A Fernet key is generated on first use: `studio_data/.secret.key` (`chmod 0600` on
  POSIX). On Windows AC creates it under the user profile; restrict ACLs if the machine
  is shared.
- `studio_data/providers.json` stores `key: "gAAAAA…"` ciphertext only.
- Decryption happens in-process, only when a remote call is made.
- **Back up `.secret.key` with `providers.json`.** Losing the key means stored API keys
  must be re-entered (nothing else is lost).
- `.gitignore` should exclude `studio_data/.secret.key` and `studio_data/providers.json`;
  verify before committing.

## 6. Capability matrix (what each provider unlocks)

| Workflow step | Requires | If missing |
|---|---|---|
| Script generation | `local-qwen` or `openai-llm` | deterministic template fallback |
| Translation | `local-nllb` or `openai-llm` | 409 error, no fake translation |
| Khmer TTS / dubbing | `local-voxcpm` | 409, dubbing disabled |
| Auto subtitles (ASR) | `local-whisper-khmer` / `-multi` | 409, manual captions still possible |
| Preserve music/SFX | `local-demucs` | 409 before muting original dialogue |
| Storyboard stock images | `wikimedia-stock` | upload images manually |
| AI storyboard images | `openai-image` | stock/upload only; clear message |
| Video generation | — | **not available** (no adapter, by design) |
| Render | FFmpeg/FFprobe | 409/error, no output claimed |

## 7. Testing a provider

Use the UI **Test** button or:

```bash
curl -X POST http://127.0.0.1:7870/api/video-studio/providers/local-voxcpm/test
# {"ok": true, "status": "available", "detail": "..."}
```

A failing test returns non-OK status with the concrete reason (missing module, missing
FFmpeg, HTTP 401, timeout). This is deliberate: the platform must not claim a provider
works when it does not.

## 8. Security checklist

- [ ] `studio_data/.secret.key` not committed and backed up securely.
- [ ] `studio_data/providers.json` not committed.
- [ ] Server bound to `127.0.0.1` (default) — do not expose publicly without a reverse
      proxy + auth, since the app itself has no login.
- [ ] Rotate remote keys from the provider dashboard if a machine is lost.
- [ ] Review `PATCH /providers/{id}` callers; only the local UI should reach it.
