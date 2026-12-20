# 🎙️ VoxCPM2 Khmer TTS & Video Kit (ឥតគិតថ្លៃ API ១០០%)

កញ្ចប់ Script និងការណែនាំសម្រាប់ដំឡើង **VoxCPM2** លើកុំព្យូទ័រ Windows ផ្ទាល់ ដើម្បីផលិត **សំឡេង AI ខ្មែរកម្រិត 48 kHz** និង **Voice Cloning** ដោយ **គ្មានថ្លៃ API (0 API Cost)**។

---

## 💻 ១. តម្រូវការ Spec កុំព្យូទ័រ (Windows 10 / 11)

| កម្រិត | GPU | RAM | ទំហំ SSD ទំនេរ |
| :--- | :--- | :--- | :--- |
| **ណែនាំ (លឿនបំផុត)** | NVIDIA RTX **8 GB VRAM+** | **16 GB+** | **15 GB+** |
| **ម៉ាស៊ីនធម្មតា (រត់បាន)** | NVIDIA **4 GB VRAM** (ឧ. RTX 3050) ឬ **CPU Mode / GGUF Q8_0** | **8–16 GB** | **15 GB+** |

---

## 📦 ២. ប្រភព Model Open-Source (ហ្វ្រី ១០០%)

* **Base Model:** [openbmb/VoxCPM2](https://huggingface.co/openbmb/VoxCPM2)
* **Khmer Fine-tune Model:** [ravuthz/VoxCPM2-khmer](https://huggingface.co/ravuthz/VoxCPM2-khmer)
* **GGUF Quantized (សម្រាប់ GPU 4 GB / CPU):** សូមអាន [references/low_vram_gguf_guide.md](references/low_vram_gguf_guide.md)

---

## 🚀 ៣. របៀបដំឡើងពីដំបូង (Windows PowerShell)

### ជំហានទី ១៖ ទាញយក Code នេះ
ចុចប៊ូតុង **Code → Download ZIP** (រួច Extract) ឬបើក Terminal រត់៖
```powershell
git clone https://github.com/chomroeun123/voxcpm2-khmer-tts-.git
cd voxcpm2-khmer-tts-
```

### ជំហានទី ២៖ ដំឡើង Python 3.11 + PyTorch + VoxCPM2 ដោយស្វ័យប្រវត្តិ
Script ខាងក្រោមនឹងដំឡើង `uv`, Python `3.11` (ដាច់ដោយឡែក មិនប៉ះពាល់ប្រព័ន្ធ), PyTorch និង `voxcpm` ទៅក្នុង `%USERPROFILE%\voxcpm2-khmer`៖
សម្រាប់ GPU NVIDIA វាប្រើ PyTorch CUDA 12.8 ដែលគាំទ្រ RTX 50-series ផងដែរ។
```powershell
powershell -ExecutionPolicy Bypass -File ".\scripts\install_voxcpm2.ps1"
```

*(ជម្រើសបន្ថែម៖)*
* បើម៉ាស៊ីន **គ្មាន GPU NVIDIA** (ប្រើ CPU សុទ្ធ)៖
  ```powershell
  powershell -ExecutionPolicy Bypass -File ".\scripts\install_voxcpm2.ps1" -CpuOnly
  ```
* បើចង់ទាញ Model ភាសាខ្មែរ `ravuthz/VoxCPM2-khmer` ទុកជាស្រេចពេលដំឡើង៖
  ```powershell
  powershell -ExecutionPolicy Bypass -File ".\scripts\install_voxcpm2.ps1" -ModelId "ravuthz/VoxCPM2-khmer" -DownloadModel
  ```

### ជំហានទី ៣៖ ដំឡើង FFmpeg (សម្រាប់កាត់តវីដេអូ)
```powershell
winget install Gyan.FFmpeg
```

---

## 🖥️ ៤. ប្រើតាម Interface (ងាយស្រួលបំផុត) — កម្មវិធីតែមួយ Port តែមួយ
**ចុចពីរដងលើ `start_studio.bat`** (ឬ `start_ui.bat` ក៏បើកកម្មវិធីដដែល) — Browser បើក `http://127.0.0.1:7870`។
TTS និងការកាត់តវីដេអូនៅក្នុងកម្មវិធីតែមួយ (មិនបាច់បើក 7860 + 7870 ទៀតទេ · Model ផ្ទុកតែម្តង មិនស៊ី GPU ពីរដង)៖
* 🎙 **សំឡេង AI** (ផ្ទាំងខាងឆ្វេង) — វាយ ឬបើកអត្ថបទពី `.txt` → បង្កើតសំឡេង → ស្តាប់ / ⬇ ទាញយក WAV · ដាក់លើ Timeline ត្រង់ Playhead (ឬទុកក្នុង Media)
* 🎤 **Clone សំឡេង** — ថតពី Microphone ផ្ទាល់ ឬ Upload សំណាក ៥–១៥ វិនាទី
* 🗨 **អក្សរ → សំឡេងលើ Timeline** — Right-click លើ Clip អក្សរ/Subtitle → *បង្កើតសំឡេងពីអក្សរ* · Right-click លើឈ្មោះ Track អក្សរ → *Dub Track ទាំងមូល* (ឧ. ពី `.srt`, បង្រួមល្បឿនឱ្យសមពេលអូតូ)
* 🔄 **កែអត្ថបទ → បង្កើតឡើងវិញ** — ជ្រើស Clip សំឡេង AI ក្នុង Effect Controls (Subtitle ដែលភ្ជាប់ក៏ប្តូរតាម)
* 📄 **ឯកសារ → វីដេអូ** — Word / PowerPoint / `.txt` (បន្ទាត់ទទេ = Scene ថ្មី) → វីដេអូពេញលេញ

*(កម្មវិធី Gradio ចាស់ `scripts/app.py` នៅតែមាន បើត្រូវការ៖ `python scripts\app.py` → Port 7860)*

---

## 🎬 ៤.១ Khmer Video Studio — កម្មវិធីកាត់តវីដេអូពេញលេញ (ស្រដៀង Premiere)
**ចុចពីរដងលើ `start_studio.bat`** — Browser នឹងបើក `http://127.0.0.1:7870`

| ផ្នែក | មុខងារ |
| :--- | :--- |
| **Timeline** | Track ច្រើន (Video V1–V3, Audio Voice/Music/SFX, Text) · អូស/ទាញ · Trim គែម · Razor (C) · Split (S) · Ripple delete · Snap · Marker · Copy/Paste · Undo/Redo · Zoom |
| **Monitor** | Preview ផ្ទាល់ · អូស/ពង្រីក/បង្វិលរូបលើអេក្រង់ · Safe margins · Loop |
| **Effect Controls** | Position/Scale/Rotation · Crop · Flip · Fit/Fill/Blur fill · Opacity · Fade · Speed (0.25×–4×) |
| **Keyframes** | ⏱ Stopwatch + ◆ Keyframe ច្រើនចំណុចសម្រាប់ Position, Scale, Rotation, Opacity · Ease in/out · អូសលើ Monitor = បង្កើត Keyframe · Ken Burns |
| **Green screen** | Chroma Key (បៃតង/ខៀវ/ពណ៌ណាក៏បាន) · 🎯 យកពណ៌ពី Monitor · Similarity / Blend · Spill suppression |
| **Subtitle ពីសំឡេង** | Speech-to-text ខ្មែរ (Whisper ខ្មែរ `seanghay/whisper-small-khmer-v2` / `whisper-medium-khmer`) → Subtitle មានពេលវេលាអូតូ |
| **Audio meter** | Meter L/R (dBFS) ជាមួយ Peak hold ពេល Play |
| **Color / Looks** | Brightness, Contrast, Saturation, Hue, B&W, Sepia, Blur, Vignette + Looks ១២ ប្រភេទ |
| **Transitions** | Cross Dissolve · Dip to Black · Zoom · Slide ←→↑↓ |
| **អក្សរខ្មែរ** | Title, Subtitle, Lower third, Muol, Call to action ... ពុម្ពអក្សរ Kantumruy Pro / Khmer OS (Shaping ត្រឹមត្រូវ) |
| **សំឡេង AI** | VoxCPM2 TTS + Clone សំឡេង → ដាក់លើ Timeline ស្វ័យប្រវត្តិ + Subtitle តាមប្រយោគ |
| **Audio** | Volume (dB) · Fade · Auto ducking ភ្លេង · Loudness normalize -14 LUFS · Noise reduction · Detach audio |
| **📄 ឯកសារ → វីដេអូ** | Word (.docx) ឬ PowerPoint (.pptx) → វីដេអូ ដោយស្វ័យប្រវត្តិ (សូមមើល ៤.២ ខាងក្រោម) |
| **✨ Caption មានចលនា** | Karaoke · Highlight ពាក្យកំពុងអាន · លេចម្តងមួយពាក្យ — កាត់តាមព្យាង្គខ្មែរ · ដាក់បានលើ Text clip ណាក៏បាន (Effect Controls → ចលនា Caption) |
| **Import / Export** | វីដេអូ/រូបភាព/សំឡេង/SRT · Proxy អូតូសម្រាប់ AVI/MKV/HEVC · Export MP4 (GPU NVENC ឬ CPU), MP3, WAV, SRT · កំណត់ In/Out (I / O, លុប Ctrl+Shift+X) ដើម្បី Export តែចន្លោះ |

គម្រោង និង Media រក្សាទុកក្នុង `projects/` (Auto-save)។ ចុច **⌨️ Shortcuts** ក្នុងកម្មវិធីដើម្បីមើល Keyboard shortcuts ទាំងអស់។

### ៤.២ 📄 ឯកសារ → វីដេអូ (Word / PowerPoint)
ចុចប៊ូតុង **📄 ឯកសារ → វីដេអូ** ក្នុង Studio → ជ្រើសឯកសារ → ជ្រើសទំហំ (16:9 / 9:16 / 1:1), សំឡេង, ស្ទីល Caption → **🎬 បង្កើតវីដេអូ**។
លទ្ធផលជា **គម្រោងថ្មីដែលកែបានទាំងអស់** នៅលើ Timeline (V1 = Slide/រូបភាព, A1 = សំឡេង AI, T1 = Caption, T2 = ចំណងជើង, A2 = ភ្លេង) រួចចុច **Export**។

| ឯកសារ | រូបភាព | អត្ថបទដែល AI អាន |
| :--- | :--- | :--- |
| **PowerPoint (.pptx)** | Slide នីមួយៗ Export ជា PNG ដោយ Microsoft PowerPoint (ពុម្ពអក្សរខ្មែរដូចដើម) · បើគ្មាន PowerPoint ប្រើផ្ទៃក្រោយ + ចំណងជើងជំនួស · Slide ដែលលាក់ (Hidden) មិនយកទេ | **Speaker Notes** ជាមុន · បើគ្មាន អានអក្សរលើ Slide |
| **Word (.docx)** | រូបភាពក្នុងផ្នែកនីមួយៗ (ចែកពេលគ្នា) · ផ្នែកគ្មានរូប = ផ្ទៃក្រោយពណ៌ + ចំណងជើង | **Heading** នីមួយៗ = Scene មួយ · អានចំណងជើង + កថាខណ្ឌ (តារាងក៏អានដែរ) |

* លេខត្រូវបានអានជាពាក្យខ្មែរដោយស្វ័យប្រវត្តិ (`2026` → ពីរពាន់ម្ភៃប្រាំមួយ, `100%` → មួយរយភាគរយ) ប៉ុន្តែ Caption នៅតែបង្ហាញលេខដដែល
* ឯកសារ `.ppt` / `.doc` ចាស់ៗ៖ សូម **Save As** ជា `.pptx` / `.docx` ជាមុនសិន
* Clone សំឡេង និងភ្លេងផ្ទៃក្រោយ (Loop + Ducking អូតូ) អាចដាក់ក្នុងផ្ទាំងដដែល
* ជ្រើស **អ្នកអាន** (ឧ. 👩 សុភា, 👨 វិចិត្រ) ដើម្បីឱ្យឯកសារទាំងមូលអានដោយសំឡេងតែមួយ

### ៤.៣ 🎞 Template Library (Template វីដេអូ ៨២ + Template ផ្ទាល់ខ្លួន)
ចុច **🎞 Templates** → ជ្រើស Template → Import វីដេអូ/រូប/ភ្លេង → AI វិភាគ និងដាក់ Footage តាមឈុត → ប្ដូរ → **✨ បង្កើតវីដេអូ**។

* **៦ ប្រភេទ × ១០ Template** (កំប្លែង · កម្សាន្ត · អនុស្សាវរីយ៍ · សប្បាយ · សកម្មភាព/Cinematic · អាជីវកម្ម) · Template នីមួយៗមាន **៣ Variation**
* **AI វិភាគ Media**: ចលនា · សំឡេងខ្លាំង (សើច/ប្រតិកម្ម) · ការកាត់ឈុត · PNG ថ្លា (Logo) · ចង្វាក់ភ្លេង (BPM) → **ណែនាំ Template ជាពិន្ទុ + ហេតុផល** (មិនដាក់អូតូ)
* **តារាងដាក់ Footage**: ឈុតនីមួយៗបង្ហាញ ហេតុផល និងពិន្ទុ · ប្ដូរ Footage ដោយដៃបាន · បើគ្មាន Media សម → **រំលង** (មិនបង្កើតរូបក្លែងក្លាយ)
* **ប្ដូរ**: អក្សរ (ចំណងជើង/CTA/...) · ភ្លេង · ទម្រង់ 16:9/9:16/1:1/4:5 · រយៈពេល · ល្បឿនកាត់ · Transition · ចលនា · ពណ៌ · Font · SFX · Overlay · Beat sync
* **ពិនិត្យគុណភាព** មុនបង្កើត (Footage ខ្វះ/ប្រើឡើងវិញ, ទម្រង់មិនត្រូវ, Font ខ្វះ...)
* លទ្ធផលជា **Clip ធម្មតាលើ Timeline** — កែបានទាំងអស់ · Undo បាន · ប្ដូរ Variation = ជំនួសតែ Clip របស់ Template
* **▶ មើលគំរូ** ជាមួយកាត SAMPLE (មិនចាំបាច់មាន Footage) · **My Templates**: 💾 រក្សាទុក Timeline ជា Template · ប្ដូរឈ្មោះ · Collection · ចម្លង · លុប · ★ · Export/Import `.json` (គ្មាន Path ឯកសារ)
* ឯកសារ: `resources/templates/` (Template ផ្ទាល់ខ្លួន + ស្ថិតិប្រើ)

### ៤.៤ 👤 អ្នកអាន (ប្រុស/ស្រី) · ប្រភេទសំឡេង · ច្រើនសំឡេងក្នុងពេលតែមួយ
ក្នុងផ្ទាំង **🎙 សំឡេង AI**:

* **👤 អ្នកអាន**: ៨ នាក់ (👩 សុភា · ចន្ធី · ស្រីពៅ · យាយម៉ាលី | 👨 ដារ៉ា · វិចិត្រ · អាពៅ · តាសុខ) — ច្រោះ **ស្រី / ប្រុស** · ចុច ▶ ស្ដាប់
* **🎭 ប្រភេទសំឡេង**: អានអត្ថបទ · ព័ត៌មាន · ពន្យល់មេរៀន · និទានរឿង · **សង្ខេបរបាយការណ៍** · **អានរបាយការណ៍** · លិខិតជូនដំណឹង/ព្រមាន/អញ្ជើញ · ផ្លូវការ · ពិធីករ · ភាពយន្តឯកសារ · ពាណិជ្ជកម្ម · Podcast · សមាធិ · Reels (កែ/បន្ថែមក្នុង `resources/voice_presets.json`)
* **☝ តែមួយ / ✋ ច្រើន**: ជ្រើសអ្នកអានច្រើននាក់ និង/ឬ ប្រភេទច្រើន → បង្កើត **គ្រប់ការផ្សំ** (អតិបរមា ១៦) ដើម្បីប្រៀបធៀប
* **🎭 រឿងច្រើនតួ**: សរសេរ `យាយ: ...` / `ចៅ៖ ...` → តួនីមួយៗអានដោយអ្នកអានរបស់ខ្លួន → ឯកសារសំឡេងមួយ + Subtitle
* **⚙ គ្រប់គ្រងអ្នកអាន**: បន្ថែមអ្នកអានថ្មី (ឈ្មោះ · ភេទ · អាយុ · លក្ខណៈសំឡេង) · **🔒 Lock** = សំឡេងដូចគ្នាគ្រប់ពេល (🎲 សាកថ្មី បើមិនពេញចិត្ត) · **🎤 ប្រើសំឡេងពិតរបស់ខ្លួនឯង** (wav/mp3 ៥–១៥s)
* ⚠ អ្នកអានដែលមិនទាន់ Lock ប្រើការពិពណ៌នា → សំឡេងអាចប្រែប្រួលបន្តិចរាល់ពេល · Lock ដើម្បីឱ្យដូចគ្នា
* ឯកសារ: `resources/voice_library.json` (អ្នកអានដើម) · `resources/voices/` (អ្នកអានរបស់អ្នក + សំឡេង Lock)

### ៤.៥ 🌐 បកប្រែវីដេអូ (Auto Caption + បកប្រែ + បញ្ចូលសំឡេង AI)
ចុច **🌐 បកប្រែវីដេអូ** (ឬ Right-click លើ Clip វីដេអូ → 🌐 បកប្រែវីដេអូនេះ) → **⬆ Upload វីដេអូ** → ជ្រើសភាសា → **🌐 ចាប់ផ្តើម**។

1. **ស្ដាប់ និងសរសេរ** (Whisper) — **ស្គាល់ភាសាអូតូ** · វីដេអូខ្មែរប្រើ Whisper ខ្មែរ
2. **បកប្រែ** (Meta NLLB-200 · ក្រៅបណ្ដាញ · ឥតគិតថ្លៃ) ទៅ **២០ ភាសា** (ខ្មែរ · អង់គ្លេស · ចិន · ថៃ · វៀតណាម · កូរ៉េ · ជប៉ុន · ឡាវ · ...) — ជ្រើសច្រើនភាសាក្នុងពេលតែមួយបាន
3. **តារាងពិនិត្យ**: កែអត្ថបទដើម/បកប្រែផ្ទាល់ · 🔄 បកប្រែជួរណាមួយឡើងវិញ · ▶ ស្ដាប់ឈុតនោះ · ⬇ ទាញយក `.srt` គ្រប់ភាសា
4. **ដាក់លើ Timeline** (Undo បាន):
   * **Caption** ភាសាណាមួយ (+ **ពីរភាសា** បន្ទាត់ទីពីរពណ៌លឿងខាងលើ) · ចលនា Karaoke/Highlight
   * **🎙 Dubbing**: សំឡេង AI ខ្មែរ (ឬភាសាផ្សេង) ដោយ **អ្នកអាន** ដែលជ្រើស
     * **🎭 រក្សាអារម្មណ៍សំឡេងដើម**: AI ស្ដាប់ប្រយោគនីមួយៗ (សប្បាយ · រំភើប · ខឹង · ស្ងប់ · សោកសៅ · ធម្មតា) → សំឡេង AI និយាយតាមអារម្មណ៍នោះ · កែបានក្នុងតារាង
     * **✂ ប្រយោគវែងពេក → និយាយខ្លីជាងមុន**: បើសំឡេងវែងជាងពេល >25% → AI (Qwen2.5) សរសេរប្រយោគដើមឱ្យខ្លី (រក្សាអត្ថន័យ) រួចបកប្រែម្តងទៀត · វែងតិចតួច → និយាយលឿនបន្តិច · នៅតែវែង → បង្រួមល្បឿន (≤1.5×)
     * ⚠ ការស្គាល់អារម្មណ៍ត្រូវ ~65% ("សោកសៅ" ខ្សោយ) · ប្រយោគខ្មែរ/ឡាវ/ភូមា មិនបង្រួមដោយ AI (តែលឿនបន្តិច)
   * **សំឡេងដើម**: 🎵 **លុបសំឡេងនិយាយ ទុកភ្លេង/Effect** (AI HDemucs) · បន្ថយ 15% · បិទ · ទុកដដែល
* **👥 បែងចែកអ្នកនិយាយច្រើននាក់** (ជម្រើស "ចំនួនអ្នកនិយាយ": AI រាប់អូតូ · ១ នាក់ · ២–៦ នាក់):
   * AI ស្គាល់ "ស្នាមសំឡេង" (WavLM) → កាត់ប្រយោគនៅពេលប្តូរអ្នកនិយាយ · ទាយភេទ (♀/♂) តាមកម្ពស់សំឡេង
   * ក្នុងតារាង: **ដាក់ឈ្មោះ** តួនីមួយៗ · ប្តូរភេទ · ▶ ស្ដាប់ · **កែអ្នកនិយាយតាមជួរ** បើ AI ចាត់ខុស
   * **សំឡេង AI ផ្ទាល់ខ្លួន**: តួនីមួយៗបានសំឡេងបណ្ណាល័យផ្សេងគ្នា (តាមភេទ · អូតូ) ឬ **🎤 សំឡេងដើមរបស់គាត់** (Clone ពីវីដេអូ ~10 វិនាទី · លុបភ្លេងចេញ → និយាយភាសាថ្មីដោយសំឡេងដដែល)
   * Caption **ពណ៌តាមអ្នកនិយាយ** · ជម្រើស **"ឈ្មោះ: ..."** មុនប្រយោគ (ក៏មានក្នុង .srt)
   * ⚠ ដឹងចំនួនច្បាស់ → ជ្រើសលេខ (ត្រឹមត្រូវជាងអូតូ) · សំឡេងភេទដូចគ្នា ហើយស្រដៀងគ្នាខ្លាំង AI អាចច្រឡំ → កែក្នុងតារាង · មិនគាំទ្រការនិយាយជាន់គ្នា
* **🌐 បកប្រែ Track ទាំងមូល**: Right-click លើឈ្មោះ Track អក្សរ (ឧ. Subtitle .srt) → Track ថ្មីជាភាសាផ្សេង
* គុណភាពបកប្រែ: NLLB 1.3B (ណែនាំ) · 600M (លឿន) · 3.3B (ល្អបំផុត · ទាញយក ~17GB លើកដំបូង)
* ⚠ ការបកប្រែដោយម៉ាស៊ីនអាចខុសខ្លះ (ឈ្មោះ ពាក្យបច្ចេកទេស ពណ៌...) — សូមពិនិត្យក្នុងតារាងមុនដាក់ · Model NLLB សម្រាប់ប្រើមិនមែនពាណិជ្ជកម្ម (CC-BY-NC) · Model អារម្មណ៍ (audeering) CC-BY-NC-SA

### ៤.៦ 📐 Auto Reframe (16:9 → 9:16 / 1:1 / 4:5)
ចុច **📐 Reframe** (ឬ Right-click លើ Clip) → ជ្រើសទម្រង់ → AI រកមនុស្ស/មុខ (RT-DETR + ViTPose) និងការប្តូរឈុត → កាមេរ៉ាតាមមុខដោយរលូន (Keyframe កែបាន)។
* របៀប: **រលូន** (ឈរនឹង ហើយរំកិលពេលចាំបាច់) · **តាមជាប់** · **កណ្តាល**
* លំនាំដើម = **គម្រោងថ្មី** (គម្រោងដើមនៅដដែល) · Caption/អក្សរ ផ្លាស់ទីតាមទម្រង់ថ្មី

### ៤.៧ 🎵 បណ្ណាល័យភ្លេង & Sound Effect (ឥតគិតថ្លៃ · ក្រៅបណ្ដាញ)
ចុច **🎵 ភ្លេង/SFX** → **⬇ ទាញយកកញ្ចប់ចាប់ផ្តើម** (ម្តងគត់ · ពី Wikimedia Commons) → ប្រើបានពេលគ្មានអ៊ីនធឺណិត។
* ស្វែងរកតាម **អារម្មណ៍** (ស្វាហាប់ · ស្ងប់ · សោកសៅ · មនោសញ្ចេតនា · Trailer · តានតឹង · ធុរកិច្ច...) ឬ **ប្រភេទ SFX** (Whoosh · Pop · Boom · Ding · ទះដៃ · សើច ...) · ▶ ស្ដាប់ · ★ ចូលចិត្ត · ✎ កែ Tag
* AI ស្ដាប់ភ្លេង (Tempo · Major/Minor · ស្គរ) ដើម្បីដាក់ Tag អារម្មណ៍ · **🌐 ស្វែងរកបន្ថែម** ពី Wikimedia · ⬆ បន្ថែមឯកសារផ្ទាល់ខ្លួន
* **Template ជ្រើសភ្លេងអូតូ** តាមអារម្មណ៍ Template ("🎵 AI ជ្រើសពីបណ្ណាល័យ") · SFX របស់ Template ប្រើសំឡេងពិតពីបណ្ណាល័យ បើមាន
* អាជ្ញាប័ណ្ណ: តែ **CC0 / Public domain / CC BY** · ⚠ CC BY (ឧ. Kevin MacLeod) ត្រូវដាក់ **Credit** ក្នុងការពិពណ៌នាវីដេអូ — ផ្ទាំង Export បង្ហាញ Credit + 📋 Copy
* ឯកសារ: `resources/audio_library/`

### ៤.៨ ✂ កាត់ Highlight អូតូ (វីដេអូវែង → វីដេអូខ្លី 30–60 វិនាទី)
ចុច **✂ Highlight** → ជ្រើសវីដេអូវែង → ចំនួន · រយៈពេល · ភាសា Caption · ទម្រង់ (9:16 = Auto Reframe) → **✂ រកឈុតល្អៗ**។
* AI ស្ដាប់ (Whisper) + វាស់ថាមពលសំឡេង/អារម្មណ៍ + ចលនារូបភាព + **🧠 Qwen អានអត្ថបទ** រកឈុតដែលគួរឱ្យចាប់អារម្មណ៍ → កាត់ត្រង់ប្រយោគពេញ (មិនកាត់កណ្តាលពាក្យ) + ចំណងជើង
* ពិនិត្យ ▶ · កែចំណងជើង · ដកឈុតមិនចង់បាន → **✨ បង្កើត** = គម្រោងថ្មីមួយក្នុងមួយឈុត (Caption + ចំណងជើង ៣ វិនាទីដំបូង) · ជម្រើស **Export MP4 ភ្លាមៗ**
* ⚠ AI អានអត្ថបទល្អសម្រាប់វីដេអូនិយាយភាសាអង់គ្លេស/ចិន/ភាសាធំៗ · វីដេអូខ្មែរ ប្រើតែថាមពលសំឡេង/ចលនា · លើកដំបូងទាញយក Qwen ~6GB

### ៤.៩ ✨ Caption Style (TikTok / Reels / Shorts)
Right-click លើឈ្មោះ Track អក្សរ → **✨ Caption Style** (ឬប៊ូតុងក្នុង Inspector របស់ Caption) → ជ្រើសស្ទីល → **✨ ដាក់ស្ទីល** (Undo បាន)។
* ស្ទីល ៦: **TikTok Pop** (ពាក្យកំពុងអានធំ + លឿង) · **ប្រអប់ពណ៌** លើពាក្យកំពុងអាន · **Karaoke** · **លេចម្តងមួយពាក្យ** · **Neon** · **Subtitle ធម្មតា**
* **កាត់ជាឃ្លាខ្លីៗ** (១–២ ពាក្យ ឬ ៣–៤ ពាក្យ) តាមពេលនិយាយ · កាត់តែត្រង់ចុងពាក្យ (មិនកាត់កណ្តាលពាក្យខ្មែរ) · ទីតាំង ក្រោម / ពាក់កណ្តាលក្រោម / កណ្តាល · ទំហំអក្សរបង្រួមអូតូបើវែងពេក
* **🔢 លេខលេចធ្លោ** (២០២៦, 100%, $5 ពណ៌ Highlight ជានិច្ច)
* ✂ Highlight ដាក់ស្ទីលនេះឱ្យអូតូ (ជ្រើសបានក្នុងបញ្ជីលទ្ធផល)
* កាត់ពាក្យខ្មែរដោយ **khmer-nltk** (ក្នុង `.venv` · ដំឡើងថ្មី: `pip install khmer-nltk`) — បើគ្មាន Studio ប្រើវចនានុក្រមរបស់ Browser (ខ្សោយជាង)

### ៤.១០ 📦 Batch Export / Publish
ចុច **📦 Batch** (ខាងឆ្វេងប៊ូតុង Export) → ជ្រើសគម្រោង (☑ ទាំងអស់ · 📅 ថ្ងៃនេះ · 🔍 ស្វែងរក) → ជ្រើសទម្រង់ → **📦 ចាប់ផ្តើម**។
* ទម្រង់ច្រើនក្នុងពេលតែមួយ: **ដូចដើម · 9:16 · 1:1 · 4:5 · 16:9** — ទម្រង់តូចជាងដើម = **Auto Reframe** តាមមុខមនុស្ស · ធំជាង = ផ្ទៃក្រោយព្រិល · អក្សរវែងពេកបង្រួមអូតូ · គម្រោងដើមមិនប្តូរ
* **📝 AI សរសេរ** ចំណងជើង + ការពិពណ៌នា + Hashtag សម្រាប់ **TikTok · YouTube · Facebook** (📋 Copy) · បញ្ចូល **Credit** ភ្លេង CC BY អូតូ · រក្សាទុកក្នុង `exports/publish_*.txt`
* ⚠ វីដេអូខ្មែរ: AI អានតាមរយៈការបកប្រែអង់គ្លេស (NLLB) ហើយបកប្រែត្រឡប់ជាខ្មែរ — អាចមានពាក្យខុស (ឧ. "train" → "រថភ្លើង") សូមពិនិត្យ/កែមុនបង្ហោះ

### ៤.១១ 🖼 Thumbnail អូតូ
ចុច **🖼 Thumbnail** → AI មើលវីដេអូលើ Timeline ហើយជ្រើស **រូបភាពល្អបំផុត ៨** (ច្បាស់ · ពណ៌ស្រស់ · **មុខមនុស្សមើលមុខត្រង់** · ចែកពេញវីដេអូ) → សរសេរចំណងជើង → **💾 រក្សាទុក**។
* ទំហំ: **YouTube 1280×720** · **TikTok/Reels 1080×1920** · 1:1 — JPG ក្នុង `exports/` (≤2MB សម្រាប់ YouTube)
* ប្លង់ ៤: **អក្សរក្បែរមុខ** (អក្សរនៅម្ខាងដែលគ្មានមុខ) · ខាងក្រោម · ធំកណ្តាល · ផ្ទាំងពណ៌ខាងលើ · ពណ៌ ៥ · Font ខ្មែរ · Zoom · ពន្លឺ · បន្ទាត់តូច (ឧ. "ភាគ ១")
* ចំណងជើងខ្មែរចុះបន្ទាត់ត្រង់ចុងពាក្យ (khmer-nltk) · បន្ទាត់ចុងក្រោយពណ៌ Highlight · ⬆ ប្រើរូបផ្ទាល់ខ្លួនក៏បាន

### ៤.១២ ✍ Text → វីដេអូ (AI សរសេរ Script)
ចុច **✍ Text → វីដេអូ** → វាយប្រធានបទ (ខ្មែរ ឬ English) → ជ្រើសរយៈពេល (30 វិនាទី – 5 នាទី) · ស្ទីល (អប់រំ · គន្លឹះ · ព័ត៌មាន · រឿងនិទាន · ផ្សព្វផ្សាយលក់ · លើកទឹកចិត្ត · កំប្លែង) → **✍ AI សរសេរ Script** → ពិនិត្យ/កែ Script → **🎬 បង្កើតវីដេអូ** (សំឡេង AI ខ្មែរ + Caption មានចលនា + ភ្លេងពីបណ្ណាល័យតាមស្ទីល → គម្រោងថ្មីដែលកែបាន)។
* AI (Qwen2.5-3B) សរសេរជាអង់គ្លេស រួច NLLB បកប្រែជាខ្មែរ។ ប្រយោគនីមួយៗត្រូវបានបកប្រែច្រើនរបៀប ហើយត្រួតពិនិត្យដោយ **បកប្រែត្រឡប់ទៅអង់គ្លេស**។ ប្រយោគដែលនៅតែខុស AI សរសេរឡើងវិញជាពាក្យសាមញ្ញ ឬបកប្រែតាមឃ្លា។ ប្រយោគដែលនៅមិនប្រាកដ មានសញ្ញា **⚠** ឱ្យពិនិត្យ។
* ប្រធានបទខ្មែរ: Studio បង្ហាញ **"AI យល់ប្រធានបទថា …"** ជាអង់គ្លេស។ ប្រសិនបើខុស (ឧ. ម្ហូបអាម៉ុក → "chicken dish") សូមកែ រួចចុច 🔄
* **💡 គំនិតវីដេអូ** នៅក្រោមប្រអប់ប្រធានបទ — **🔥 Trending ឡើងមុន** (ផ្សព្វផ្សាយលក់ + កំប្លែង នៅខាងលើ) រួចមានជម្រើសតាមប្រភេទ: លក់ · កំប្លែង · អប់រំ · គន្លឹះ · ព័ត៌មាន · រឿង · លើកទឹកចិត្ត។ ចុចមួយ = បំពេញប្រធានបទ + ជ្រើសស្ទីល Script ស្វ័យប្រវត្តិ។ កែ/បន្ថែមបានក្នុង `resources/topic_ideas.json` (Trend ជាការវាយតម្លៃតាមរដូវកាល — **មិនមែន**ទិន្នន័យផ្ទាល់ពី TikTok/Facebook ទេ)
* ឈ្មោះខ្មែរ (អង្គរវត្ត, ភ្នំពេញ, ទន្លេសាប, អាម៉ុក, ខ្ទិះដូង …) មាន Glossary ក្នុង `scriptgen.py` → `GLOSSARY` (បន្ថែមបាន)
* **🖼 រូបថតពិតតាម Scene** (បើកជាស្រាប់): AI សរសេរពាក្យស្វែងរករូបភាព (English) សម្រាប់ Scene នីមួយៗ (កែបានក្នុង "🔍 ពាក្យស្វែងរករូបភាព") → Studio ទាញរូបថតពី **Wikimedia Commons** (តែ CC0 / Public domain / CC BY · រំលងផែនទី Logo ដ្យាក្រាម) → ដាក់លើ V1 ជាមួយ Ken Burns។ Credit CC BY បង្ហាញក្នុង Export និង Batch Publish ដោយស្វ័យប្រវត្តិ។ រូបរក្សាទុកក្នុង `resources/stock_images/` (ប្រើក្រៅបណ្ដាញបាន)
* ⚠ Script ជា **សេចក្តីព្រាង**: AI តូចនេះអាចសរសេរព័ត៌មានមិនត្រឹមត្រូវ ឬពាក្យខ្មែរចម្លែក។ សូមអាន និងកែមុនបង្កើតវីដេអូ។ Scene ដែលរករូបមិនឃើញ ប្រើផ្ទៃក្រោយពណ៌ · រូបថត Wikimedia ខ្លះចាស់ ឬមិនស្អាតដូចរូប Stock បង់ប្រាក់ — ប្តូរបានដោយអូសរូប/វីដេអូរបស់អ្នកដាក់លើ V1

> 💡 GPU: មុខងារ AI ច្រើនប្រើ Model ច្រើន — Studio ដោះ Model ដែលលែងប្រើចេញពី GPU ដោយស្វ័យប្រវត្តិ ប៉ុន្តែកុំបើក Studio ពីរ ឬកម្មវិធី AI ផ្សេង ក្នុងពេលបង្កើតសំឡេង (GPU អាចពេញ)

---

### ៤.១៣ 📖 វចនានុក្រមសំឡេង (របៀបអានពាក្យបាលី / ពាក្យពិសេស)
ពាក្យខ្លះសរសេរមួយបែប តែអានមួយបែប (ឧ. **អត្តាហិ អត្តនោនាថោ** → អាន “អត្តណោ នៀថោ”)។ នៅផ្ទាំង **🎙 សំឡេង AI** ចុច **📖 វចនានុក្រមសំឡេង**:
* វាយ **សរសេរ → អានថា** → ＋ → **💾 រក្សាទុក**។ សំឡេង AI ថ្មីៗទាំងអស់នឹងអានតាមនេះ (🎙 · ឯកសារ/Text → វីដេអូ · Dub · Command `khmer_tts.py`)
* **ពាក្យអន្តរជាតិ / ខ្ចី** (Facebook · TikTok · WiFi · AI · Online · iPhone …) — AI អានជា**សំឡេងខ្មែរ** (ហ្វេសប៊ុក · ធីកតុក · វៃហ្វាយ · អេអាយ) មិនប្តូរទៅសំឡេងអង់គ្លេសកណ្តាលប្រយោគ · អក្សរកាត់ (CEO · GDP · USB · 5G) អានមួយតួមួយតួជាខ្មែរ
* **វេយ្យាករណ៍ / អក្ខរាវិរុទ្ធខ្មែរ** — កែកំហុសទូទៅ (សំរាប់ → សម្រាប់ · អោយ → ឱ្យ · ស្រលាញ់ → ស្រឡាញ់ · ថ្ងៃ …) និងសម្អាត zero-width · ដកឃ្លាមុនសញ្ញា · សញ្ញាស្ទួន មុនពេល AI អាន
* ឯកសារ: `resources/foreign_words.json` (ពាក្យអន្តរជាតិ — បន្ថែមបាន) · `resources/khmer_grammar.json` (កំហុសអក្ខរាវិរុទ្ធ + Regex) · កូដ `scripts/khmer_norm.py`
* URL · Email · ឈ្មោះឯកសារ · ឯកតា (5km · 10kg · 20m) **មិនប្តូរ** — `khprosody` អាន ឬលុបពេលក្រោយ
* អត្ថបទ**អង់គ្លេសសុទ្ធ** (Dub ភាសាអង់គ្លេស) មិនប្តូរទេ — តែអត្ថបទខ្មែរលាយអង់គ្លេស ពាក្យអង់គ្លេសក្លាយជាសំឡេងខ្មែរ
* **Caption/Subtitle នៅតែបង្ហាញអក្សរដើម** — មានតែសំឡេងប៉ុណ្ណោះដែលអានតាមរបៀបអាន
* ប្រអប់ **សាកល្បង** បង្ហាញភ្លាមៗនូវអ្វីដែល AI នឹងអាន (ពាក្យដែលប្តូរមានពណ៌លឿង) · **🔊 សាកស្តាប់** · 🔊 លើពាក្យនីមួយៗ
* **បញ្ចូលច្រើន**: មួយបន្ទាត់មួយពាក្យ `សរសេរ = អានថា # កំណត់ចំណាំ`
* **ច្បាប់វេយ្យាករណ៍ (Regex)** សម្រាប់ច្បាប់ទូទៅ ឧ. `នោ(?=\s|$)` → `ណោ` — សូមសាកល្បងមុន ព្រោះច្បាប់អាចប្តូរពាក្យច្រើនពេក
* រក្សាទុកក្នុង `resources/pronunciation.json` (⬇ Export ដើម្បីចែករំលែក)
* ⚠ ពាក្យខ្លីពេក (១–២ តួ) អាចប្តូរនៅក្នុងពាក្យផ្សេងទៀតដែរ ព្រោះខ្មែរមិនដកឃ្លារវាងពាក្យ — ប្រើពាក្យពេញ

### ៤.១៤ 🔥 Template Trending & 🗓 ពិធីបុណ្យ
នៅក្នុង **🎞 Templates** ទំព័រដើម:
* **🗓 ខាងមុខ**: ពិធីបុណ្យ/ថ្ងៃលក់ដែលជិតមកដល់ (ចូលឆ្នាំខ្មែរ · ភ្ជុំបិណ្ឌ · អុំទូក · ចូលឆ្នាំចិន · Valentine · ៨ មីនា · ១ មិថុនា · 11.11 · Black Friday · 12.12 · ណូអែល · ឆ្នាំសកល) ជាមួយការរាប់ថយក្រោយ → ចុចដើម្បីមើល Template របស់វា
* **🔥 Trending ឥឡូវនេះ**: ទម្រង់វីដេអូពេញនិយម (POV · មុន/ក្រោយ · គន្លឹះ ៣ យ៉ាង · Top 5 · មួយថ្ងៃរបស់ខ្ញុំ · Photo Dump · និទានរឿង · ការរំពឹងទុក vs ការពិត · Unboxing · ម្ហូប ៣០ វិនាទី · Glow Up · GRWM) + ពិធីបុណ្យដែលជិតមកដល់ + Template ដែលអ្នកប្រើញឹកញាប់
* Template ថ្មី ២២ (ប្រភេទ **Trending · Social** និង **ពិធីបុណ្យ & រដូវកាល**, 9:16)
* ⚠ **មិនមែនទិន្នន័យផ្ទាល់ពី TikTok/Facebook ទេ** (មិនមាន API ឥតគិតថ្លៃ)។ Trend ជាការវាយតម្លៃទម្រង់ (ធ្វើបច្ចុប្បន្នភាព 2026-12)។ ថ្ងៃភ្ជុំបិណ្ឌ/អុំទូក (ចន្ទគតិ) ជា **ថ្ងៃប្រហែល** (~)។ កែ/បន្ថែមបានក្នុង `resources/templates/trends.json`:
  `{"updated": "2027-01", "weights": {"trend.pov": 95}, "events": [{"id": "pchum_ben", "dates": {"2026": "10-09"}}]}`

### ៤.១៥ 🇰🇭 បណ្ណាល័យ Khmer ពេញលេញ (ស្វែងរកជាខ្មែរ · រូបថត · Font · វចនានុក្រម)
* **ស្វែងរកជាខ្មែរគ្រប់បណ្ណាល័យ**: 🎵 ភ្លេង/SFX (ឧ. `ភ្លេងសប្បាយ`, `ទះដៃ`, `ភ្លៀង`) · 🖼 រូបថត · 🎞 Template (ឧ. `ចូលឆ្នាំ`) — ពាក្យខ្មែរបកជាអង់គ្លេសអូតូ (វចនានុក្រម `khsearch.py` ~៣៥០ ពាក្យ + NLLB សម្រាប់ពាក្យផ្សេង)
* **🖼 រូបថត** (ប៊ូតុងលើ): ស្វែងរកជាខ្មែរ/English · ប្រភេទរហ័ស (ប្រាសាទអង្គរវត្ត · ម្ហូបខ្មែរ · វាលស្រែ · អុំទូក · រាំអប្សរា …) · ＋ Media ឬ ＋ Timeline (ត្រង់ Playhead + Zoom បន្តិច) · ផ្ទាំង **📁 បានទាញយក** ប្រើក្រៅបណ្ដាញ
  * ប្រភព Wikimedia Commons តែ **CC0 / Public domain / CC BY** (មិនយក CC BY-SA/NC) · Credit ដាក់ក្នុង Media អូតូ — សូមដាក់ Credit ក្នុង Description ពេល Upload បើជា CC BY
* **🔤 Font** (ប៊ូតុងលើ ឬ 🔤 ក្បែរ Font ក្នុង Inspector): Font ខ្មែរ Unicode **ទាំងអស់** ដែលមានក្នុងកុំព្យូទ័រ (ឧ. ២៨០) បង្ហាញក្នុង Caption · Title · Thumbnail · Template (`ក ·` = Font ខ្មែរ, `Aa ·` = Latin)
  * មើលគំរូជាមួយអក្សរផ្ទាល់ខ្លួន · ស្វែងរក · ចុចលើ Font = ប្រើលើ Clip ដែលបានជ្រើស
  * **⬇ Google (ឥតគិតថ្លៃ)**: Font ខ្មែរ ២៥ ពី Google Fonts (SIL OFL — ប្រើពាណិជ្ជកម្មបាន) → ដំឡើងសម្រាប់អ្នកប្រើនេះ (មិនត្រូវការ Admin)
  * Font ខ្មែរចាស់ (Limon / ABC) មិនមែន Unicode → មិនបង្ហាញ · បញ្ជី Font រក្សាទុកក្នុង `resources/font_cache.json`
* **📚 វចនានុក្រមខ្មែរ ៨១,០០០ ពាក្យ** (ICU, Unicode License — `resources/dict/khmerdict.txt`): ក្នុង **📖 វចនានុក្រមសំឡេង** ប្រអប់សាកល្បងបង្ហាញការកាត់ពាក្យ + ពាក្យមិនស្គាល់ (គូសបន្ទាត់ក្រហម) ជាមួយ **ពាក្យស្រដៀង** (ចុចដើម្បីជំនួស) · **＋ របៀបអាន** (ពាក្យបាលី) · **✓ ត្រឹមត្រូវ** (ចងចាំក្នុង `resources/dict/user_words.txt`)
  * ⚠ វចនានុក្រម ICU ធ្វើសម្រាប់កាត់ពាក្យ មានអក្ខរាវិរុទ្ធប្រែប្រួលខ្លះ (ឧ. `ស្រលាញ់`, `ថ្ងែ`) ដូច្នេះមិនអាចចាប់កំហុសគ្រប់ពាក្យទេ — ជាជំនួយ មិនមែនអ្នកកែតាមវចនានុក្រមសម្ដេចជួនណាតទេ

### ៤.១៦ 🎼 សំនៀងខ្មែរ (ការលើកដាក់សំឡេង · ចង្វាក់ · ការឈប់)
នៅផ្ទាំង **🎙 សំឡេង AI** → **🎼 សំនៀងខ្មែរ** (បើកស្រាប់):
* **អានមួយប្រយោគពេញក្នុងមួយដង្ហើម** — ពីមុនអត្ថបទត្រូវបានកាត់ជាដុំ ៤៥ តួ (តាម Subtitle) ដូច្នេះ AI “បញ្ចប់ប្រយោគ” (សំឡេងចុះ) នៅកណ្ដាលប្រយោគ ហើយពេលខ្លះកាត់កណ្ដាលពាក្យ (សតវត្ស|រ៍)។ ឥឡូវ Subtitle នៅតែខ្លី តែសំឡេងអានប្រយោគពេញ
* ប្រយោគវែងពេក (>១៦០ តួ) កាត់តែត្រង់ **ឃ្លាធម្មជាតិ** (ដកឃ្លា · ក្បៀស · មុន ហើយ / ប៉ុន្តែ / ដើម្បី / ដោយសារ …) ហើយបន្ត **សំនៀងមិនទាន់ចប់** (,)
* **ឈប់តាមវណ្ណយុត្តិ**: ឃ្លា (ខ្លី) < ប្រយោគ (។ ? !) < កថាខណ្ឌ (បន្ទាត់ទទេ · វែង) — តាម “ឈប់រវាងប្រយោគ ms”
* **អានត្រឹមត្រូវ**: ៗ អានពាក្យពីរដង (ផ្សេងៗ → ផ្សេង ផ្សេង) · ។ល។ → ល៉ៈ · ព.ស. / គ.ស. · ថ្ងៃ ១០/១២/២០២៦ → ថ្ងៃទីដប់ ខែធ្នូ ឆ្នាំ… · ម៉ោង ៧:៣០ · $15 / ៛ → ដុល្លារ / រៀល · km kg · តើ… ឬ …មែនទេ → **សំនៀងសំណួរ** (?) · លុប Emoji / Link
* **ពិនិត្យ Take អូតូ**: Take ដែលលឿនពេក (លេបពាក្យ) យឺតពេក ឬមានស្ងាត់វែង → បង្កើតម្ដងទៀតអូតូ
* **👂 AI ស្ដាប់ពិនិត្យ** (២ ឬ ៣ ដង): បង្កើតច្រើន Take ហើយ Whisper ខ្មែរ ស្ដាប់ ជ្រើសយក Take ច្បាស់បំផុត (យឺតជាង ~២–៣ ដង)
* មើលជាមុន: **📖 វចនានុក្រមសំឡេង** → ប្រអប់សាកល្បងបង្ហាញ “🎼 មួយបន្ទាត់ = មួយដង្ហើម” + ពេលឈប់
* ឧទាហរណ៍ A/B: `examples/prosody_ab/` (A = របៀបចាស់ ៤៥ តួ · B = 🎼 · C = 🎼 + 👂 ២ ដង)
* ⚠ Model VoxCPM2 ខ្លួនឯងសម្រេចសំនៀងក្នុងប្រយោគ — មុខងារនេះផ្តល់អត្ថបទ/ឃ្លា/ការឈប់ត្រឹមត្រូវ មិនអាចកែកម្ពស់សំឡេងពាក្យនីមួយៗដោយផ្ទាល់បានទេ

### ៤.១៧ 📚 សូរសំឡេងតាមវចនានុក្រម · សំឡេងអ / សំឡេងអូ
ពាក្យបាលី/សំស្រ្កឹតជាច្រើន សរសេរមួយបែប អានមួយបែប ឧ. **កញ្ចនា** អាន “កាន់-ចាក់-**ណា**” (ណា = **សំឡេងអ**) មិនមែន “នៀ” (នា = សំឡេងអូ)។
* វចនានុក្រមសូរសំឡេង **Google Khmer lexicon ៦៩,០០០ ពាក្យ** (CC BY 4.0 — `resources/dict/google_km_lexicon.tsv`) → `scripts/khphon.py` សរសេរការអានឡើងវិញជាអក្សរខ្មែរ មួយព្យាង្គម្ដង ដោយជ្រើស **ព្យញ្ជនៈត្រឹមត្រូវតាមសំឡេង** (អ: ក ច ត **ណ** ប៉ ម៉ … · អូ: គ ជ ទ **ន** ព ម …)
* ក្នុង **📖 វចនានុក្រមសំឡេង**:
  * ប្រអប់សាកល្បង → **📚 សូរសំឡេងតាមវចនានុក្រម**: ពាក្យនីមួយៗ → ព្យាង្គ (ពណ៌លឿង = សំឡេងអ · ពណ៌បៃតង = សំឡេងអូ) · 🔊 ស្តាប់ · **＋ ប្រើ**
  * ពេលវាយពាក្យថ្មី → “📚 វចនានុក្រម: …” **ប្រើ**
  * ប៊ូតុង **ព្យាង្គ** នៅក្រោមប្រអប់ “អានថា” → ចុចដើម្បីប្តូរ **អ ↔ អូ** (ន ↔ ណ · ម ↔ ម៉ · ព ↔ ប៉ · ស ↔ ស៊ …)
* មានស្រាប់: `កញ្ចនា` / `កញ្ចានា` → `កាន់ចាក់ណា` · ឧទាហរណ៍សំឡេង: `examples/pronunciation/`
* ⚠ ការអានតាមវចនានុក្រមជា **យោបល់** (មិនអនុវត្តអូតូ) — ពាក្យធម្មតាខ្លះ វចនានុក្រមសរសេរតាមសូរ (ឧ. ថ្ងៃ → ត្ងៃ) ដូច្នេះសូមស្តាប់ 🔊 មុនប្រើ

### ៤.១៨ 🤖 AI Video Studio — វេទិកាផលិតវីដេអូ AI ពេញលេញ (ថ្មី)

បើក **`http://127.0.0.1:7870/ai-studio`** (ឬចុចប៊ូតុង **🤖 AI Video Studio** នៅរបារខាងលើរបស់ Editor)។
នេះជា Hub ថ្មីដែលប្រើ API ពិត (`/api/video-studio`) និងរក្សាទុកគម្រោងក្នុង `studio_data/` — **មិនមែនគំរូ Mock** ទេ។

| ផ្នែក | មុខងារ |
| :--- | :--- |
| 📊 Dashboard | ស្ថិតិគម្រោង · Job កំពុងរត់ · Storage · Render ថ្មីៗ |
| 🗂 Projects | ស្វែងរក (title/description/tags) · Filter តាម Tag · Sort · **Export .zip** · **Import .zip** · Duplicate/Archive |
| ✍️ Story → Video | បង្កើត Script (Qwen/NLLB) · Scene · Character · Storyboard · Build ទៅ Timeline ពិត · Render · **Autosave + Restore points** |
| ✂️ Auto Editor | Upload វីដេអូ (រក្សាឯកសារដើម) · Transcribe (Whisper) · Caption · Assemble · Render |
| 🌐 Translator & Dubbing | ចិន → ខ្មែរ · បកប្រែ NLLB · បំបែកសំឡេង (HDemucs) · TTS VoxCPM2 · Mix ដោយរក្សាតន្ត្រី/SFX |
| 🎞 Storyboard | រូបភាព Stock (Wikimedia · មាន License) · Upload · AI Image (OpenAI Key ឬ **Local Stable Diffusion**) · Approve |
| 🗣 Voices | សំឡេងខ្មែរ ១២+ · Preset · ភ្ជាប់សំឡេងតាម Character |
| 📝 Subtitles | កែអក្សរ · Export **SRT / VTT / ASS** |
| 🏷 Media / Audio / Timeline / Render / History | បណ្ណាល័យ និងប្រវត្តិ Job ពិត |
| ▶️ Render Queue | ដាក់ Render ច្រើនគម្រោងចូលជួរ · រត់ម្តងមួយ · Cancel/Remove · នៅរឹងទៅវិញក្រោយ Restart (`studio_data/queue.json`) |
| 🔌 Providers | Local Qwen/NLLB/VoxCPM/Whisper/Demucs · OpenAI-compatible (LLM/Image) · **Local Stable Diffusion (A1111 `/sdapi`)** — Key ត្រូវ **Encrypt** |

**លំហូរការងារសំខាន់ៗ**
* **Story → Video:** បង្កើតគម្រោង → បញ្ចូលអត្ថបទ/ឯកសារ → Generate Script → Plan Storyboard → ជ្រើសរូប → Approve → **Build** → បើកក្នុង Editor → Render។
* **Auto Editor:** Upload → Transcribe → កែ Caption → Assemble → Render។
* **Dubbing ចិន → ខ្មែរ:** Upload → Translate → កែអត្ថបទ → **Separate** (ចាំបាច់ ដើម្បីរក្សាតន្ត្រី/SFX) → Dub → Assemble → Render។
* **គ្រប់គ្រង & បម្រុងទុក:** Projects → ស្វែងរក/Filter Tag → **⬇ Export** បានជា `.zip` (project + media) → **⬆ Import bundle** ដើម្បីស្តារជាគម្រោងថ្មី។
* **Autosave & Restore points:** រាល់ការកែ Script/Build/Render មាន checkpoint ស្វ័យប្រវត្តិ (ស្តុករហូត ៤០ ចុងក្រោយ) — ស្តារវិញបានពី Script ឬ Render page (ស្ថានភាពមុនស្តារក៏រក្សាទុកដែរ)។
* **Render Queue:** Render page → **➕ Add to queue** → ជួររត់ម្តងមួយ; មើល/បោះបង់នៅ Settings → Render queue។

**ចំណាំសុចរិតភាព (មិនបង្កើតលទ្ធផលក្លែងក្លាយ)**
* បើ Provider មិនមាន (ឧ. Image Gen មិនបានកំណត់) → បង្ហាញ error ច្បាស់ ឬប្រើ Stock/Upload ជំនួស។
* **Local Stable Diffusion (`local-sd`)** ត្រូវការ Automatic1111 ដែលបើកជាមួយ `--api`; បើ URL មិនទាន់កំណត់ ឬ Server មិនឆ្លើយ → រាយជា **unavailable** ដោយត្រង់ៗ (មិនបង្កើតរូបក្លែង)។
* Batch Image Generation ត្រូវការ `confirm=true` ដើម្បីការពារការចំណាយ។
* បើមិនបាន **Separate** ទេ ការបិទសំឡេងដើមនឹងត្រូវបដិសេធ (409) — ដើម្បីកុំឱ្យសំឡេងចិននៅសល់ក្នុង Mix។
* **មិនមាន** Video Generation Provider ក្នុង Repo នេះទេ — UI បង្ហាញដោយត្រង់ៗ។

**ឯកសារបច្ចេកទេស:** [PROJECT_ANALYSIS.md](PROJECT_ANALYSIS.md) · [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) · [DATABASE_DESIGN.md](DATABASE_DESIGN.md) · [API_SPECIFICATION.md](API_SPECIFICATION.md) · [IMPLEMENTATION_ROADMAP.md](IMPLEMENTATION_ROADMAP.md) · [AI_PROVIDER_CONFIGURATION.md](AI_PROVIDER_CONFIGURATION.md) · [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md)

**តេស្ត:** `python scripts\studio\test_aistudio_hub.py` (និង `test_aistudio_p0.py`, `test_scriptgen_parse.py`, `test_captions.py`, … )

### ៤.១៩ 🎬 Director Bridge — បញ្ជាការកាត់តវីដេអូពី Terminal ឬពី Bionic (AI)
`scripts/studio/director.py` គឺជា bridge បញ្ជាការកាត់ត (director control) តាម REST API របស់ Studio (--port 7870)។ គ្រប់ការកែទាំងអស់ជា **គម្រោង editorពិត** — បើក `http://127.0.0.1:7870` ដើម្បីមើល/កែទៀតបាន។ ចាប់ផ្តើម៖
```powershell
python scripts\studio\director.py up        # បើក Server នៅក្រោយការ (background)
python scripts\studio\director.py status    # ស្ថានភាព · NVENC · fonts · presets · projects
python scripts\studio\director.py down      # បិទ Server
```

**បញ្ជាកាត់ត (real edit process):**

| បញ្ជា | មុខងារ |
| :--- | :--- |
| `director projects` | រាយគម្រោង editor |
| `director new "ឈ្មោះ" [--w --h --fps]` | បង្កើតគម្រោងថ្មី |
| `director show [latest]` | មើល Timeline ទាំងមូល (tracks · clips · ពេលវេលា) |
| `director add [latest] file.mp4 file.png --track V1 [--start S]` | Upload ឯកសារ + ដាក់ clip (ripple តាមគ្នា) |
| `director tts [latest] --text "..." [--voice --preset --style] [--subs]` | បង្កើតសំឡេង AI ខ្មែរ → clip A1 + subtitles T1 (`--subs` ប្រើ segments ពី VoxCPM2) |
| `director text [latest] --text "..." --track T2 [--start --dur --size --color --font]` | បន្ថែម ចំណងជើង/អក្សរ |
| `director clip [latest] list\|del\|move\|trim\|split ...` | កាត់ត timeline: មើល · លុប (`--ripple`) · ផ្លាស់ · កាត់គែម · ប្រសាទ |
| `director export [latest] [--filename --format] [--wait]` | Render MP4/MP3/WAV/SRT (job នៅក្រោយការ · `--wait` រង់ចាំលទ្ធផល) |
| `director jobs` / `director job <id> --wait` | ស្ថានភាព job |

**ឧទាហរណ៍ផលិតវីដេអូពេញលេញមួយពី shell:**
```powershell
python scripts\studio\director.py new "រឿងរបស់ខ្ញុំ"
python scripts\studio\director.py add latest intro.jpg bgm.mp3 --track V1
python scripts\studio\director.py tts latest --text "អត្ថបទខ្មែររបស់អ្នក" --subs
python scripts\studio\director.py export latest --wait
```
> 💡 **Bionic (AI agent)** អាចប្រើ bridge នេះជា «director control panel» — ពោលគឺលោកអ្នកនិយាយតាម chat (ខ្មែរ/អង់គ្លេស) ហើយ Bionic បញ្ជាការកាត់តទាំងមូលតាម `director.py`: បង្កើតគម្រោង · បញ្ចូលឯកសារ · សរសេរ script · បង្កើតសំឡេង · ដាក់ timeline · render។ បើក project ក្នុង browser ដើម្បីមើលលទ្ធផលត្រង់ៗ (refresh tab បន្ទាប់ពី director កែ)។

### ៤.២០ 🌐 ការអានតាមភាសាឆ្លាត (អានតាមភាសាដើម — ខ្មែរ + អង់គ្លេស + ផ្សេងៗ)
VoxCPM2 អានភាសាបាន **៣០ ភាសាដោយផ្ទាល់** (ខ្មែរ · អង់គ្លេស · ថៃ · ឡាវ · វៀតណាម · ចិន · កូរ៉េ · ជប៉ុន …) ដោយមិនត្រូវការសញ្ញាភាសាទេ។ មុខងារថ្មី **`scripts/langmix.py`** ស្គាល់ភាសាក្នុងអត្ថបទលាយ ហើយអានតាមភាសានីមួយៗ។ ជ្រើសពីផ្ទាំង **🎙 សំឡេង AI** (🌐 ភាសាក្នុងអត្ថបទ) ឬពី terminal/director៖

| ម៉ូដ | របៀបអាន |
| :--- | :--- |
| 🤖 **auto** (លំនាំដើម · ឆ្លាតវៃ) | ពាក្យខ្ចី La-tin **តែមួយ** (Facebook · WiFi · CEO) → អានជាសំឡេងខ្មែរ (វចនានុក្រម `foreign_words.json`) · ឃ្លា/ពាក្យអង់គ្លេស **ច្រើន** → អានជាអង់គ្លេសដើម · ភាសាផ្សេង (ថៃ ចិន វៀត…) → អានតាមភាសាដើម · លេខក្នុងប្រយោគខ្មែរ → ពាក្យខ្មែរ តែលេខក្នុងប្រយោគអង់គ្លេសនៅដដែល (អានជាអង់គ្លេស) |
| 🌍 **native** | គ្រប់ភាសារក្សាអក្សរដើមទាំងអស់ — model អានតាមភាសានីមួយៗ |
| 🇰🇭 **khmer** (បុរាណ) | ពាក្យ La-tin ទាំងអស់អានជាសំឡេងខ្មែរ |

* 🔀 **អានភាសានីមួយៗដាច់ពីគ្នា** (`lang_split` · checkbox ក្នុងផ្ទាំង 🎙): ប្រយោគលាយភាសា (Hello តើអ្នក…) ត្រូវបានបំបែកជាភាគី (ខ្មែរ/អង់គ្លេស/…) ដោយ `langmix.voice_pieces()` ហើយផលិតសំឡេងដាច់ៗពីគ្នាដោយសំឡេងដដែល — អង់គ្លេសស្តាប់ជាអង់គ្លេស ខ្មែរជាខ្មែរ (យឺតជាងបន្តិច)
* ឧបករណ៍ត្រួតពិនិត្យ: `python scripts\studio\director.py detect --text "..."` (offline — បង្ហាញភាសា + អ្វីដែលសំឡេងនឹងអានក្នុងម៉ូដទាំង ៣) · API: `POST /api/lang-detect` · `lang_mode` ក្នុង body របស់ `/api/projects/{pid}/tts` · `--lang-mode auto|native|khmer` ក្នុង `director tts`
* Caption/Subtitle **នៅតែបង្ហាញអក្សរដើម** — មានតែសំឡេងប៉ុណ្ណោះដែលអានតាមភាសា
* តេស្ត: `python scripts\test_langmix.py` (28 tests)

## 🎤 ៥. របៀបប្រើប្រាស់តាម Command

### A. បង្កើតសំឡេង AI ខ្មែរធម្មតា (Text-to-Speech)
```powershell
& "$env:USERPROFILE\voxcpm2-khmer\.venv\Scripts\python.exe" `
  ".\scripts\khmer_tts.py" `
  --text "សួស្តីអ្នកទាំងអស់គ្នា! នេះជាសំឡេងខ្មែរដែលផលិតលើកុំព្យូទ័រផ្ទាល់។" `
  --style "Warm, clear professional Khmer narrator, steady pace" `
  --output "output.wav"
```

### B. Clone សំឡេងខ្លួនឯង (ប្រើសំណាកសំឡេង ៥–១៥ វិនាទី)
ថតសំឡេងស្អាតគ្មានសំឡេងរំខានប្រវែង **5–15 វិនាទី** (ឧ. `narrator_ref.wav`) រួច Run៖
```powershell
& "$env:USERPROFILE\voxcpm2-khmer\.venv\Scripts\python.exe" `
  ".\scripts\khmer_tts.py" `
  --text-file "script_km.txt" `
  --reference-wav "narrator_ref.wav" `
  --output "cloned_khmer.wav"
```

### C. កាត់តវីដេអូ + Subtitle (`.srt`) ស្វ័យប្រវត្តិ
សូមមើលគំរូក្នុង [examples/sample_storyboard.json](examples/sample_storyboard.json) រួច Run៖
```powershell
& "$env:USERPROFILE\voxcpm2-khmer\.venv\Scripts\python.exe" `
  ".\scripts\video_pipeline.py" `
  --storyboard ".\examples\sample_storyboard.json" `
  --output-dir ".\build_video" `
  --device auto
```

---

## 💡 គន្លឹះសំខាន់សម្រាប់ភាសាខ្មែរ
1. **សរសេរលេខជាអក្សរខ្មែរ** ជំនួសលេខឡាតាំង (ឧ. សរសេរ `ពីរពាន់ម្ភៃប្រាំមួយ` ជំនួស `2026`, `មួយរយភាគរយ` ជំនួស `100%`) ដើម្បីឱ្យ AI អានច្បាស់គ្រប់ពាក្យ។
2. **ម៉ាស៊ីនមាន GPU 4 GB VRAM** បើ Run CUDA ធម្មតាអស់ VRAM សូមប្រើ `--device cpu --no-optimize` ឬប្រើ `GGUF Q8_0` តាម [references/low_vram_gguf_guide.md](references/low_vram_gguf_guide.md)។

---

## 📁 រចនាសម្ព័ន្ធឯកសារ
* `scripts/install_voxcpm2.ps1` — Script ដំឡើង `uv`, Python `3.11`, PyTorch និង VoxCPM2
* `start_ui.bat` — បើក Khmer Video Studio ដដែល (ផ្លូវកាត់) · `scripts/app.py` — កម្មវិធី Gradio ចាស់ (Port 7860, ស្រេចចិត្ត)
* `start_studio.bat` / `scripts/studio/` — Khmer Video Studio (`server.py` = FastAPI, `render.py` = Timeline → FFmpeg, `docvideo.py` = Word/PowerPoint → វីដេអូ, `templates.py` = Template Library (៨២ Template · វិភាគ Media · ដាក់ Footage · QC), `translate.py` = បកប្រែវីដេអូ (ស្គាល់ភាសា · NLLB · បំបែកសំឡេង · អ្នកនិយាយ), `dubfit.py` = អារម្មណ៍ + ប្រយោគខ្លី (Qwen), `reframe.py` = Auto Reframe, `audiolib.py` = បណ្ណាល័យភ្លេង/SFX, `highlights.py` = កាត់ Highlight, `publish.py` = ចំណងជើង/Hashtag AI, `thumbs.py` = រើសរូប Thumbnail, `scriptgen.py` = AI សរសេរ Script (Text → វីដេអូ), `stock.py` = រូបថតឥតគិតថ្លៃ (Wikimedia), `khsearch.py` = ស្វែងរកជាខ្មែរ, `fonts.py` = Font ខ្មែរ, `../lexicon.py` = វចនានុក្រមសំឡេង, `../khmer_norm.py` = សំឡេងខ្មែរដើម (ពាក្យអន្តរជាតិ + វេយ្យាករណ៍), `../khdict.py` = វចនានុក្រមខ្មែរ (កាត់ពាក្យ · អក្ខរាវិរុទ្ធ), `../khprosody.py` = 🎼 សំនៀងខ្មែរ (ឃ្លា · ការឈប់ · ការអាន), `../khphon.py` = 📚 សូរសំឡេងតាមវចនានុក្រម (អ/អូ), `static/` = UI (`templates.js`, `voices.js`, `translate.js`, `reframe.js`, `audiolib.js`, `highlights.js`, `capstyle.js` = Caption Style, `batch.js` = Batch Export, `thumbnail.js` = Thumbnail, `stockphotos.js` = 🖼 រូបថត, `fonts.js` = 🔤 Font, `lexicon.js` = 📖), `test_*.py` = Tests)
* `scripts/khmer_tts.py` — បម្លែងអក្សរខ្មែរទៅជា WAV 48 kHz & Voice Cloning
* `scripts/video_pipeline.py` — ផ្គុំវីដេអូ + សំឡេង + Subtitle `.srt` ដោយស្វ័យប្រវត្តិ
* `resources/voice_presets.json` — ប្រភេទសំឡេង ១៦ (`storyteller`, `news_anchor`, `teacher`, `report_summary`, `report_reading`, ...)
* `resources/voice_library.json` — អ្នកអាន (ប្រុស/ស្រី · អាយុ · លក្ខណៈសំឡេង) · `resources/voices/` — អ្នកអានរបស់អ្នក + សំឡេង Lock
* `examples/sample_storyboard.json` — គំរូ Storyboard JSON សម្រាប់ `video_pipeline.py`
* `references/low_vram_gguf_guide.md` — ការណែនាំប្រើ `GGUF Q8_0` សម្រាប់ GPU 4 GB ឬ CPU
#   v o x c p m - k h m e r s t u d i o 
 
 