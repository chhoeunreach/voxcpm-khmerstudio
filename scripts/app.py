"""Easy web interface (Gradio) for VoxCPM2 Khmer TTS, voice cloning and video making.

Run:  double-click start_ui.bat   (or)   python scripts/app.py
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path

import gradio as gr
import numpy as np
import soundfile as sf

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent
OUTPUT_DIR = PROJECT_DIR / "outputs"
sys.path.insert(0, str(SCRIPT_DIR))

from khmer_tts import (  # noqa: E402
    load_presets,
    load_voxcpm_model,
    resolve_style_params,
    synthesize_text,
)
from video_pipeline import IMAGE_EXTS, VIDEO_EXTS, assemble_video  # noqa: E402

PRESETS = load_presets()
NO_PRESET = "(គ្មាន / none)"
MODEL_CHOICES = ["openbmb/VoxCPM2", "ravuthz/VoxCPM2-khmer"]
RESOLUTIONS = {
    "16:9 ផ្តេក (1920x1080 YouTube)": "1920x1080",
    "9:16 បញ្ឈរ (1080x1920 TikTok / Reels)": "1080x1920",
    "1:1 ការ៉េ (1080x1080 Facebook)": "1080x1080",
}

_model_cache: dict[tuple, object] = {}
_model_lock = threading.Lock()


def get_model(model_id: str, device: str, optimize: bool):
    """Load the model once and keep it in memory for later clicks."""
    key = (model_id.strip(), device, optimize)
    with _model_lock:
        if key not in _model_cache:
            _model_cache.clear()  # keep only one model in (V)RAM
            try:
                import torch

                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:
                pass
            _model_cache[key] = load_voxcpm_model(
                model_id=key[0], device=device, optimize=optimize
            )
        return _model_cache[key]


def timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")

CONFIG_PATH = PROJECT_DIR / "llm_config.json"
def load_llm_config():
    if CONFIG_PATH.exists():
        try:
            return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}

def save_llm_config(cfg):
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def preset_info(name: str) -> tuple[str, float, int]:
    p = PRESETS.get(name, {})
    return p.get("style", ""), float(p.get("cfg_value", 2.0)), int(p.get("inference_timesteps", 10))


def preset_choices() -> list[tuple[str, str]]:
    """Dropdown choices as (Khmer label, preset key)."""
    return [(NO_PRESET, NO_PRESET)] + [(p.get("label") or k, k) for k, p in PRESETS.items()]


def on_preset_change(name: str):
    style, cfg, steps = preset_info(name)
    pause = int(PRESETS.get(name, {}).get("pause_ms", 180))
    return style, cfg, steps, pause


def load_sample(name: str):
    sample = PRESETS.get(name, {}).get("sample")
    if not sample:
        raise gr.Error("ស្ទីលនេះមិនមានអត្ថបទគំរូទេ (No sample text for this style).")
    return sample, None


import requests

AI_STORYBOARD_PATH = OUTPUT_DIR / "ai_storyboard.json"

def get_llm_base_url() -> str:
    """Read LM Studio server URL from llm_config.json, default port 1235."""
    cfg = load_llm_config()
    return cfg.get("server_url", "http://127.0.0.1:1235")

def fetch_llm_models() -> list:
    """Ask the local LM Studio server which models are loaded/available."""
    try:
        r = requests.get(f"{get_llm_base_url()}/v1/models", timeout=5)
        r.raise_for_status()
        ids = [m["id"] for m in r.json().get("data", [])]
        return ids or ["deepseek-coder-v2-lite"]
    except Exception:
        return ["deepseek-coder-v2-lite"]

def generate_storyboard_with_llm(model_name: str, prompt: str, progress=gr.Progress()):
    """Ask the local LM Studio model for a storyboard JSON and save it to outputs/ai_storyboard.json."""
    progress(0.2, desc="កំពុងសួរ AI model...")
    try:
        resp = requests.post(
            f"{get_llm_base_url()}/v1/chat/completions",
            headers={"Content-Type": "application/json"},
            json={
                "model": model_name,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.7
            },
            timeout=120
        )
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
        content = content.strip().strip("```json").strip("```")
        storyboard = json.loads(content)
    except Exception as e:
        raise gr.Error(f"បរាជ័យ LLM: {e} — ត្រូវប្រាកដថា LM Studio server កំពុងរត់ (លក់កំណត់នៅ llm_config.json)")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    AI_STORYBOARD_PATH.write_text(
        json.dumps(storyboard, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    progress(1.0, desc="រួចរាល់!")
    return json.dumps(storyboard, ensure_ascii=False, indent=2), f"✅ Storyboard រក្សាទុក: {AI_STORYBOARD_PATH}"


def render_from_ai_storyboard(model_id, device, optimize, resolution_label, burn_subs, bgm_file, bgm_volume, progress=gr.Progress()):
    """Render a video from outputs/ai_storyboard.json using the VoxCPM2 pipeline."""
    if not AI_STORYBOARD_PATH.exists():
        raise gr.Error("មិនទាន់មាន storyboard ទេ — ចុច 'បង្កើតស្គ្រីប' ជាមុនសិន។")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise gr.Error("រកមិនឃើញ FFmpeg។ សូមរត់: winget install Gyan.FFmpeg")

    storyboard = json.loads(AI_STORYBOARD_PATH.read_text(encoding="utf-8"))
    resolution = RESOLUTIONS.get(resolution_label, storyboard.get("resolution", "1920x1080"))
    storyboard["resolution"] = resolution
    storyboard["burn_subtitles"] = bool(burn_subs)
    if bgm_file:
        storyboard["bgm_path"] = str(bgm_file)
        storyboard["bgm_volume"] = float(bgm_volume)

    job_dir = OUTPUT_DIR / f"ai_video_{timestamp()}"
    job_dir.mkdir(parents=True, exist_ok=True)
    sb_path = job_dir / "storyboard.json"
    sb_path.write_text(json.dumps(storyboard, ensure_ascii=False, indent=2), encoding="utf-8")

    progress(0.1, desc="កំពុងផលិតវីដេអូ...")
    try:
        assemble_video(
            argparse.Namespace(
                storyboard=str(sb_path),
                output_dir=str(job_dir),
                model=None,
                lora_path=None,
                device=device,
                no_optimize=not optimize,
                burn_subtitles=bool(burn_subs),
                skip_tts=False,
                dry_run=False,
            )
        )
    except Exception as exc:
        traceback.print_exc()
        raise gr.Error(f"បរាជ័យ Render: {exc}") from exc

    final = job_dir / "final_video.mp4"
    srt = job_dir / "subtitles.srt"
    info = f"✅ វីដេអូរួចរាល់!\n📁 {final}"
    if not final.exists():
        info = f"⚠️ មិនឃើញ final_video.mp4 — ពិនិត្យ {job_dir}"
    files = [str(final)] if final.exists() else []
    if srt.exists():
        files.append(str(srt))
    return str(final) if final.exists() else None, files, info


# ---------------------------------------------------------------- TTS tab
def do_tts(
    text, text_file, preset, style, ref_audio, ref_text,
    model_id, device, optimize, cfg, steps, pause_ms,
    progress=gr.Progress(),
):
    if text_file:
        text = Path(text_file).read_text(encoding="utf-8")
    if not text or not text.strip():
        raise gr.Error("សូមបញ្ចូលអត្ថបទជាមុនសិន (Please enter some text).")

    progress(0.1, desc="កំពុងផ្ទុក Model... (លើកដំបូងអាចយូរបន្តិច)")
    try:
        model = get_model(model_id, device, optimize)
        progress(0.4, desc="កំពុងបង្កើតសំឡេង...")
        style_used, cfg_used, steps_used = resolve_style_params(
            PRESETS, None, (style or "").strip() or None, float(cfg), int(steps)
        )
        wav, sr = synthesize_text(
            model=model,
            text=text,
            style=style_used,
            reference_wav=ref_audio or None,
            prompt_wav=ref_audio if (ref_audio and ref_text and ref_text.strip()) else None,
            prompt_text=ref_text.strip() if ref_text else None,
            cfg_value=cfg_used,
            inference_timesteps=steps_used,
            sentence_pause_ms=int(pause_ms),
        )
    except Exception as exc:
        traceback.print_exc()
        raise gr.Error(f"បរាជ័យ: {exc}") from exc

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUTPUT_DIR / f"tts_{timestamp()}.wav"
    sf.write(str(out_path), wav, sr)
    info = f"✅ រួចរាល់! រយៈពេល {wav.shape[0] / sr:.1f} វិនាទី @ {sr} Hz\n📁 {out_path}"
    return str(out_path), str(out_path), info


# ---------------------------------------------------------------- Video tab
def make_background(path: Path, width: int, height: int) -> None:
    """Create a plain dark gradient image for scenes without media."""
    from PIL import Image

    y = np.linspace(0, 1, height, dtype=np.float32)[:, None]
    top, bottom = np.array([20, 30, 60]), np.array([5, 8, 20])
    rows = (top * (1 - y) + bottom * y).astype(np.uint8)
    img = np.repeat(rows[:, None, :], width, axis=1).reshape(height, width, 3)
    Image.fromarray(img).save(path)


def do_video(
    scenes_text, media_files, preset, ref_audio, ref_text, resolution_label,
    ken_burns, burn_subs, bgm_file, bgm_volume, scene_pause_ms,
    model_id, device, optimize,
    progress=gr.Progress(),
):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise gr.Error("រកមិនឃើញ FFmpeg។ សូមរត់: winget install Gyan.FFmpeg រួចបើក UI ម្តងទៀត។")

    texts = [t.strip() for t in (scenes_text or "").replace("\r\n", "\n").split("\n\n") if t.strip()]
    if not texts:
        raise gr.Error("សូមសរសេរអត្ថបទ Scene យ៉ាងហោចណាស់មួយ (បំបែក Scene ដោយបន្ទាត់ទទេ)។")

    media = sorted(
        [Path(f) for f in (media_files or []) if Path(f).suffix.lower() in IMAGE_EXTS | VIDEO_EXTS],
        key=lambda p: p.name.lower(),
    )
    resolution = RESOLUTIONS[resolution_label]
    width, height = (int(v) for v in resolution.split("x"))

    job_dir = OUTPUT_DIR / f"video_{timestamp()}"
    audio_dir = job_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)

    background = None
    if not media:
        background = job_dir / "background.png"
        make_background(background, width, height)

    style, cfg, steps = resolve_style_params(
        PRESETS, None if preset == NO_PRESET else preset, None, None, None
    )

    try:
        progress(0.02, desc="កំពុងផ្ទុក Model...")
        model = get_model(model_id, device, optimize)

        scenes = []
        for i, text in enumerate(texts):
            progress(0.05 + 0.6 * i / len(texts), desc=f"បង្កើតសំឡេង Scene {i + 1}/{len(texts)}...")
            wav, sr = synthesize_text(
                model=model,
                text=text,
                style=style,
                reference_wav=ref_audio or None,
                prompt_wav=ref_audio if (ref_audio and ref_text and ref_text.strip()) else None,
                prompt_text=ref_text.strip() if ref_text else None,
                cfg_value=cfg,
                inference_timesteps=steps,
            )
            scene_id = f"scene_{i + 1:02d}"
            wav_path = audio_dir / f"{scene_id}.wav"
            sf.write(str(wav_path), wav, sr)
            if media:
                scene_media = media[i] if i < len(media) else media[-1]
            else:
                scene_media = background
            scenes.append(
                {
                    "id": scene_id,
                    "media": str(scene_media),
                    "text": text,
                    "audio_path": str(wav_path),
                    "pause_ms": int(scene_pause_ms),
                    "ken_burns": bool(ken_burns),
                }
            )

        storyboard = {
            "title": "Khmer AI Video",
            "resolution": resolution,
            "fps": 30,
            "bgm_path": str(bgm_file) if bgm_file else "",
            "bgm_volume": float(bgm_volume),
            "burn_subtitles": bool(burn_subs),
            "scenes": scenes,
        }
        storyboard_path = job_dir / "storyboard.json"
        storyboard_path.write_text(json.dumps(storyboard, ensure_ascii=False, indent=2), encoding="utf-8")

        progress(0.7, desc="កំពុងផ្គុំវីដេអូជាមួយ FFmpeg...")
        assemble_video(
            argparse.Namespace(
                storyboard=str(storyboard_path),
                output_dir=str(job_dir),
                model=None,
                lora_path=None,
                device=device,
                no_optimize=not optimize,
                burn_subtitles=bool(burn_subs),
                skip_tts=True,
                dry_run=False,
            )
        )
    except Exception as exc:
        traceback.print_exc()
        raise gr.Error(f"បរាជ័យ: {exc}") from exc

    final = job_dir / "final_video.mp4"
    srt = job_dir / "subtitles.srt"
    info = f"✅ វីដេអូរួចរាល់! {len(texts)} Scene\n📁 {job_dir}"
    return str(final), [str(final), str(srt)], info


# ---------------------------------------------------------------- UI
CSS = """
.gradio-container {max-width: 1100px !important; margin: auto;}
textarea, input, .prose {font-family: 'Kantumruy Pro', 'Khmer OS Battambang', 'Leelawadee UI', sans-serif !important;}
#title {text-align: center;}
"""

EXAMPLE_TEXT = "សួស្តីអ្នកទាំងអស់គ្នា! នេះជាសំឡេងខ្មែរដែលផលិតលើកុំព្យូទ័រផ្ទាល់ ដោយឥតគិតថ្លៃ។"
EXAMPLE_SCENES = (
    "សួស្តីអ្នកទាំងអស់គ្នា! ថ្ងៃនេះយើងនឹងស្វែងយល់ពីរបៀបប្រើប្រាស់បញ្ញាសិប្បនិម្មិត។\n\n"
    "ជាមួយ VoxCPM2 យើងអាចបម្លែងអក្សរខ្មែរទៅជាសំឡេងធម្មជាតិ ដោយឥតគិតថ្លៃ។"
)


def build_ui() -> gr.Blocks:
    preset_names = preset_choices()
    default_preset = "reading" if "reading" in PRESETS else NO_PRESET
    d_style, d_cfg, d_steps, d_pause = on_preset_change(default_preset)

    with gr.Blocks(title="VoxCPM2 Khmer TTS") as demo:
        gr.Markdown(
            "# 🎙️ VoxCPM2 Khmer TTS Studio\n"
            "បង្កើតសំឡេង AI ខ្មែរ · Clone សំឡេង · ផលិតវីដេអូ — ដំណើរការលើកុំព្យូទ័រផ្ទាល់ ឥតគិតថ្លៃ API",
            elem_id="title",
        )

        # Shared settings
        with gr.Accordion("⚙️ ការកំណត់ Model (Settings)", open=False):
            with gr.Row():
                model_id = gr.Dropdown(
                    MODEL_CHOICES, value=MODEL_CHOICES[0], allow_custom_value=True,
                    label="Model", info="ravuthz/VoxCPM2-khmer = Model ហ្វឹកហាត់សម្រាប់ខ្មែរ (ទាញយកលើកដំបូង)",
                )
                device = gr.Radio(
                    ["auto", "cuda", "cpu"], value="auto", label="ឧបករណ៍ (Device)",
                    info="auto = ប្រើ GPU បើមាន",
                )
                optimize = gr.Checkbox(
                    value=False, label="torch.compile (លឿនជាង តែលើកដំបូងយឺត)",
                )

        with gr.Tabs():
            # ---------------- Tab 1: TTS + cloning
            with gr.Tab("🗣️ អក្សរ → សំឡេង"):
                with gr.Row():
                    with gr.Column(scale=3):
                        text = gr.Textbox(
                            label="អត្ថបទខ្មែរ (Khmer text)", lines=8, value=EXAMPLE_TEXT,
                            placeholder="វាយ ឬបិទភ្ជាប់អត្ថបទខ្មែរនៅទីនេះ...",
                        )
                        text_file = gr.File(
                            label="ឬ Upload ឯកសារ .txt (UTF-8)", file_types=[".txt"], type="filepath",
                        )
                        gr.Markdown("💡 *សរសេរលេខជាអក្សរ ឧ. `ពីរពាន់ម្ភៃប្រាំមួយ` ជំនួស `2026`*")
                    with gr.Column(scale=2):
                        preset = gr.Dropdown(
                            preset_names, value=default_preset, label="🎨 ប្រភេទសំឡេង / ស្ទីល (Preset)",
                            info="អានអត្ថបទ · ព័ត៌មាន · ជូនដំណឹង · ព្រមាន · ផ្លូវការ · អញ្ជើញ · ពិធីករ ...",
                        )
                        sample_btn = gr.Button("📝 ដាក់អត្ថបទគំរូសម្រាប់ស្ទីលនេះ", size="sm")
                        style = gr.Textbox(
                            label="ការពិពណ៌នាសំឡេង (Style, ជាភាសាអង់គ្លេស)", value=d_style, lines=3,
                        )
                        with gr.Accordion("🎤 Clone សំឡេង (ស្រេចចិត្ត)", open=False):
                            ref_audio = gr.Audio(
                                label="សំណាកសំឡេង 5–15 វិនាទី (Upload ឬ ថតផ្ទាល់)",
                                sources=["upload", "microphone"], type="filepath",
                            )
                            ref_text = gr.Textbox(
                                label="អត្ថបទដែលនិយាយក្នុងសំណាក (ស្រេចចិត្ត ជួយឱ្យដូចជាងមុន)", lines=2,
                            )
                            gr.Markdown("*ពេល Clone គួរជ្រើស Preset = (គ្មាន) ហើយលុប Style ចោល*")
                        with gr.Accordion("🔧 កម្រិតខ្ពស់", open=False):
                            cfg = gr.Slider(1.0, 4.0, value=d_cfg, step=0.1, label="CFG (ភាពស្របតាមអត្ថបទ)")
                            steps = gr.Slider(4, 30, value=d_steps, step=1, label="Steps (គុណភាព ↔ ល្បឿន)")
                            pause_ms = gr.Slider(0, 1000, value=d_pause, step=20, label="ពេលឈប់រវាងប្រយោគ (ms)")
                gen_btn = gr.Button("🎙️ បង្កើតសំឡេង", variant="primary", size="lg")
                with gr.Row():
                    audio_out = gr.Audio(label="លទ្ធផល", type="filepath", interactive=False)
                    with gr.Column():
                        file_out = gr.File(label="⬇️ ទាញយក WAV")
                        info_out = gr.Textbox(label="ស្ថានភាព", lines=2, interactive=False)

                preset.change(on_preset_change, preset, [style, cfg, steps, pause_ms])
                sample_btn.click(load_sample, preset, [text, text_file])
                gen_btn.click(
                    do_tts,
                    [text, text_file, preset, style, ref_audio, ref_text,
                     model_id, device, optimize, cfg, steps, pause_ms],
                    [audio_out, file_out, info_out],
                    concurrency_limit=1, concurrency_id="model",
                )

            # ---------------- Tab 2: Video
            with gr.Tab("🎬 ផលិតវីដេអូ"):
                gr.Markdown(
                    "**របៀប:** សរសេរអត្ថបទម្តង Scene មួយ ដោយ **ដកបន្ទាត់ទទេ** រវាង Scene។ "
                    "Upload រូបភាព/វីដេអូ (តម្រៀបតាមឈ្មោះឯកសារ ឧ. `1.png, 2.png...`) — Scene ទី១ ប្រើឯកសារទី១ ។ល។ "
                    "បើគ្មានរូបភាព នឹងប្រើផ្ទៃខាងក្រោយពណ៌ងងឹត។"
                )
                with gr.Row():
                    with gr.Column(scale=3):
                        scenes_text = gr.Textbox(label="អត្ថបទ Scenes", lines=12, value=EXAMPLE_SCENES)
                        media_files = gr.File(
                            label="រូបភាព / វីដេអូ សម្រាប់ Scenes",
                            file_count="multiple", type="filepath",
                            file_types=sorted(IMAGE_EXTS | VIDEO_EXTS),
                        )
                    with gr.Column(scale=2):
                        v_preset = gr.Dropdown(preset_names, value=default_preset, label="🎨 ស្ទីលសំឡេង")
                        resolution = gr.Radio(list(RESOLUTIONS), value=list(RESOLUTIONS)[0], label="📐 ទំហំវីដេអូ")
                        ken_burns = gr.Checkbox(value=True, label="Zoom រូបភាពបន្តិចៗ (Ken Burns)")
                        burn_subs = gr.Checkbox(value=False, label="ដាក់ Subtitle លើវីដេអូ (Burn-in)")
                        scene_pause = gr.Slider(0, 2000, value=400, step=50, label="ពេលឈប់ក្រោយ Scene (ms)")
                        with gr.Accordion("🎵 តន្ត្រីផ្ទៃខាងក្រោយ & Clone សំឡេង", open=False):
                            bgm_file = gr.Audio(label="តន្ត្រី (BGM)", sources=["upload"], type="filepath")
                            bgm_volume = gr.Slider(0.0, 1.0, value=0.12, step=0.01, label="កម្រិតសំឡេង BGM")
                            v_ref_audio = gr.Audio(
                                label="សំណាកសំឡេងសម្រាប់ Clone", sources=["upload", "microphone"], type="filepath",
                            )
                            v_ref_text = gr.Textbox(label="អត្ថបទក្នុងសំណាក (ស្រេចចិត្ត)", lines=2)
                vid_btn = gr.Button("🎬 ផលិតវីដេអូ", variant="primary", size="lg")
                with gr.Row():
                    video_out = gr.Video(label="វីដេអូ", interactive=False)
                    with gr.Column():
                        vid_files = gr.File(label="⬇️ ទាញយក MP4 + SRT", file_count="multiple")
                        vid_info = gr.Textbox(label="ស្ថានភាព", lines=2, interactive=False)

                vid_btn.click(
                    do_video,
                    [scenes_text, media_files, v_preset, v_ref_audio, v_ref_text, resolution,
                     ken_burns, burn_subs, bgm_file, bgm_volume, scene_pause,
                     model_id, device, optimize],
                    [video_out, vid_files, vid_info],
                    concurrency_limit=1, concurrency_id="model",
                )

            # ---------------- Tab 3: AI Studio
            with gr.Tab("🧠 AI Studio (Script · Scenes · Characters · Voices)"):
                gr.Markdown("**បង្កើតស្គ្រីបដោយ AI → កែសម្រួល → Render វីដេអូ**")
                cfg = load_llm_config()
                default_model = cfg.get("model", "deepseek-coder-v2-lite")
                llm_model = gr.Dropdown(
                    choices=fetch_llm_models(),
                    value=default_model,
                    label="AI Model",
                    info="រាយការណ៍ពី LM Studio server — បើមើលមិនឃើញ model, កែ server_url ក្នុង llm_config.json"
                )
                server_url = gr.Textbox(
                    value=get_llm_base_url(),
                    label="LM Studio Server URL",
                    info="ឧ. http://127.0.0.1:1235"
                )
                refresh_models_btn = gr.Button("🔄 Refresh Models", size="sm")
                prompt = gr.Textbox(
                    label="Prompt សម្រាប់ស្គ្រីប",
                    value="បង្កើតស្គ្រីបវីដេអូខ្លី 30 វិនាទី អំពីគ្រូ និងសិស្ស funny សរសេរជាភាសាខ្មែរ",
                    lines=4
                )
                gen_script_btn = gr.Button("📝 បង្កើតស្គ្រីប", variant="primary")
                render_btn = gr.Button("🎬 Render វីដេអូពី Storyboard", variant="secondary")
                script_out = gr.Code(label="Story JSON", language="json")
                ai_info = gr.Textbox(label="ស្ថានភាព", lines=2, interactive=False)
                ai_video_out = gr.Video(label="វីដេអូ", interactive=False)
                ai_files_out = gr.File(label="⬇️ ទាញយក MP4 + SRT", file_count="multiple")
                gr.Markdown("**របៀប:** ជ្រើស AI Model → ចុច 📝 បង្កើតស្គ្រីប → ចុច 🎬 Render វីដេអូពី Storyboard។ Storyboard រក្សាទុកនៅ `outputs/ai_storyboard.json`")

                gen_script_btn.click(
                    generate_storyboard_with_llm, [llm_model, prompt], [script_out, ai_info],
                )
                def _save_model(m):
                    cfg = load_llm_config(); cfg["model"] = m; save_llm_config(cfg)
                llm_model.change(_save_model, llm_model, None)
                def _save_url(u):
                    cfg = load_llm_config(); cfg["server_url"] = u.rstrip("/"); save_llm_config(cfg)
                    return gr.update(choices=fetch_llm_models())
                server_url.change(_save_url, server_url, llm_model)
                refresh_models_btn.click(lambda: gr.update(choices=fetch_llm_models()), None, llm_model)
                render_btn.click(
                    render_from_ai_storyboard,
                    [model_id, device, optimize, resolution, burn_subs, bgm_file, bgm_volume],
                    [ai_video_out, ai_files_out, ai_info],
                    concurrency_limit=1, concurrency_id="model",
                )

            # ---------------- Tab 4: Help
            with gr.Tab("❓ ជំនួយ"):
                gr.Markdown(
                    f"""
### គន្លឹះ
* **លើកដំបូង** ការផ្ទុក Model អាចចំណាយពេល ១–៣ នាទី។ ក្រោយមកលឿនជាង ព្រោះ Model ត្រូវបានរក្សាក្នុង Memory។
* **GPU 4 GB** បើអស់ VRAM កម្មវិធីនឹងប្តូរទៅ CPU ដោយស្វ័យប្រវត្តិ ឬជ្រើស Device = `cpu`។
* **Clone សំឡេង:** ប្រើសំឡេងស្អាត គ្មានសំឡេងរំខាន ៥–១៥ វិនាទី។
* **ប្រភេទសំឡេង:** ជ្រើសតាមប្រភេទឯកសារ — 📖 អានអត្ថបទ, 📰 ព័ត៌មាន, 📢 លិខិតជូនដំណឹង, ⚠️ លិខិតព្រមាន, 🏛️ ទម្រង់ផ្លូវការ, 💌 លិខិតអញ្ជើញ, 🎤 ពិធីករ។ ចុច **📝 ដាក់អត្ថបទគំរូ** ដើម្បីសាកល្បង។ បន្ថែម/កែស្ទីលបានក្នុង `resources/voice_presets.json`។
* **ឯកសារលទ្ធផល** ទាំងអស់រក្សាទុកក្នុង: `{OUTPUT_DIR}`
"""
                )
    return demo


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="VoxCPM2 Khmer TTS web UI")
    ap.add_argument("--port", type=int, default=7860)
    ap.add_argument("--share", action="store_true", help="Create a public gradio.live link")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    build_ui().queue().launch(
        server_name="127.0.0.1",
        server_port=a.port,
        share=a.share,
        inbrowser=not a.no_browser,
        css=CSS,
        theme=gr.themes.Soft(primary_hue="indigo"),
        allowed_paths=[str(OUTPUT_DIR)],
    )
