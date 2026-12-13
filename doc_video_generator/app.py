"""
FastAPI Web UI for browsing a project directory or URL (local/public)
and generating Word (.docx), PowerPoint (.pptx), and Tutorial Video (.mp4).
"""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import FastAPI, Form
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from cli import run_pipeline

app = FastAPI(title="Auto Doc, PPT & Video Generator")

BASE_OUT = Path(__file__).resolve().parent / "generated_outputs"
BASE_OUT.mkdir(parents=True, exist_ok=True)


HTML_PAGE = """<!DOCTYPE html>
<html lang="km">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Auto Doc, PPT & Video Generator</title>
  <style>
    body { font-family: 'Segoe UI', sans-serif; background: #f1f5f9; margin: 0; padding: 32px; color: #0f172a; }
    .card { max-width: 720px; margin: auto; background: #fff; padding: 28px 32px; border-radius: 14px; box-shadow: 0 8px 24px rgba(15,23,42,0.08); }
    h1 { margin-top: 0; color: #1e3a8a; font-size: 24px; }
    label { display: block; font-weight: 600; margin-top: 16px; margin-bottom: 6px; }
    input[type=text], select { width: 100%; padding: 10px 12px; border: 1px solid #cbd5e1; border-radius: 8px; font-size: 15px; box-sizing: border-box; }
    .checks { display: flex; gap: 18px; margin-top: 14px; flex-wrap: wrap; }
    .checks label { display: flex; align-items: center; gap: 6px; font-weight: 500; margin: 0; }
    button { margin-top: 22px; width: 100%; padding: 12px; background: #1e3a8a; color: #fff; border: none; border-radius: 8px; font-size: 16px; font-weight: 600; cursor: pointer; }
    button:disabled { background: #94a3b8; cursor: not-allowed; }
    #status { margin-top: 18px; padding: 12px; border-radius: 8px; display: none; }
    .ok { background: #dcfce7; color: #166534; }
    .err { background: #fee2e2; color: #991b1b; }
    .links a { display: inline-block; margin-right: 12px; margin-top: 8px; padding: 8px 14px; background: #2563eb; color: #fff; text-decoration: none; border-radius: 6px; font-size: 14px; }
  </style>
</head>
<body>
  <div class="card">
    <h1>បង្កើត Word, PowerPoint និង វីដេអូណែនាំ ដោយស្វ័យប្រវត្តិ</h1>
    <p>បញ្ចូលទីតាំង Project Directory ឬ URL (Local / Public) ដើម្បីទាញយកព័ត៌មានពិតៗ និងបង្កើតឯកសារ។</p>
    <form id="genForm">
      <label>ប្រភេទប្រភព (Source Type)</label>
      <select name="source_type" id="source_type">
        <option value="auto">Auto Detect (Directory ឬ URL)</option>
        <option value="directory">Local Project Directory</option>
        <option value="url">URL (Local ឬ Public)</option>
      </select>

      <label>ទីតាំង Directory ឬ URL</label>
      <input type="text" name="source" id="source" placeholder="ឧ. C:\\my-project ឬ http://localhost:3000 ឬ https://example.com" required />

      <label>ភាសា (Language)</label>
      <select name="language" id="language">
        <option value="km">ភាសាខ្មែរ (Khmer)</option>
        <option value="en">English</option>
      </select>

      <div class="checks">
        <label><input type="checkbox" name="make_word" checked /> Word (.docx)</label>
        <label><input type="checkbox" name="make_ppt" checked /> PowerPoint (.pptx)</label>
        <label><input type="checkbox" name="make_video" checked /> វីដេអូណែនាំ (.mp4)</label>
      </div>

      <button type="submit" id="submitBtn">ចាប់ផ្តើមបង្កើត (Generate)</button>
    </form>
    <div id="status"></div>
  </div>

  <script>
    const form = document.getElementById('genForm');
    const statusDiv = document.getElementById('status');
    const btn = document.getElementById('submitBtn');

    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      btn.disabled = true;
      btn.textContent = 'កំពុងដំណើរការ... សូមរង់ចាំ';
      statusDiv.style.display = 'none';

      const fd = new FormData(form);
      try {
        const res = await fetch('/generate', { method: 'POST', body: fd });
        const data = await res.json();
        statusDiv.style.display = 'block';
        if (!res.ok) {
          statusDiv.className = 'err';
          statusDiv.textContent = 'មានបញ្ហា: ' + (data.detail || 'Unknown error');
        } else {
          statusDiv.className = 'ok';
          let html = `<strong>បានបង្កើតជោគជ័យសម្រាប់: ${data.title}</strong><div class="links">`;
          for (const [k, url] of Object.entries(data.downloads)) {
            html += `<a href="${url}" target="_blank">ទាញយក ${k.toUpperCase()}</a>`;
          }
          html += '</div>';
          statusDiv.innerHTML = html;
        }
      } catch (err) {
        statusDiv.style.display = 'block';
        statusDiv.className = 'err';
        statusDiv.textContent = 'Error: ' + err.message;
      } finally {
        btn.disabled = false;
        btn.textContent = 'ចាប់ផ្តើមបង្កើត (Generate)';
      }
    });
  </script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return HTML_PAGE


@app.post("/generate")
def generate(
    source: str = Form(...),
    source_type: str = Form("auto"),
    language: str = Form("km"),
    make_word: bool = Form(False),
    make_ppt: bool = Form(False),
    make_video: bool = Form(False),
):
    job_id = uuid.uuid4().hex[:10]
    job_dir = BASE_OUT / job_id
    try:
        res = run_pipeline(
            source=source.strip(),
            source_type=source_type,
            output_dir=str(job_dir),
            language=language,
            make_word=make_word,
            make_ppt=make_ppt,
            make_video=make_video,
        )
        downloads = {
            k: f"/download/{job_id}/{Path(v).name}"
            for k, v in res["files"].items()
        }
        return {"job_id": job_id, "title": res["title"], "downloads": downloads}
    except Exception as exc:
        return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.get("/download/{job_id}/{filename}")
def download(job_id: str, filename: str):
    file_path = BASE_OUT / job_id / filename
    if not file_path.exists():
        return JSONResponse(status_code=404, content={"detail": "File not found"})
    return FileResponse(path=str(file_path), filename=filename)
