"""
Real-data extractors for:
1. Local Project Directory (scans files, README, configs, code structure, endpoints/components)
2. Local or Public URL (uses Playwright to load page, capture screenshots, extract DOM text, headings, links, forms/buttons)
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional
from urllib.parse import urlparse


IGNORE_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    "dist",
    "build",
    ".next",
    ".cache",
    "outputs",
    ".idea",
    ".vscode",
}

TEXT_EXTENSIONS = {
    ".md", ".txt", ".py", ".js", ".ts", ".tsx", ".jsx",
    ".json", ".yaml", ".yml", ".toml", ".html", ".css",
    ".sql", ".sh", ".bat", ".env.example",
}


@dataclass
class ExtractedSection:
    title: str
    content: str
    screenshot_path: Optional[str] = None
    source: str = ""


@dataclass
class ExtractedProjectData:
    source_type: str  # "directory" or "url"
    source_value: str
    title: str
    summary: str
    tech_stack: List[str] = field(default_factory=list)
    key_files: List[str] = field(default_factory=list)
    features: List[str] = field(default_factory=list)
    sections: List[ExtractedSection] = field(default_factory=list)
    screenshots: List[str] = field(default_factory=list)
    raw_stats: dict = field(default_factory=dict)


def extract_from_directory(dir_path: str, max_files: int = 200) -> ExtractedProjectData:
    """Scan a local project directory and extract real facts."""
    root = Path(dir_path).resolve()
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"Directory not found: {dir_path}")

    file_list: List[str] = []
    ext_counts: dict[str, int] = {}
    readme_text = ""
    package_info: dict = {}
    tech_stack: List[str] = []
    features: List[str] = []
    sections: List[ExtractedSection] = []

    for current_root, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in IGNORE_DIRS and not d.startswith(".")]
        rel_dir = Path(current_root).relative_to(root)
        for fname in files:
            if len(file_list) >= max_files:
                break
            fpath = Path(current_root) / fname
            rel_path = str(rel_dir / fname) if str(rel_dir) != "." else fname
            file_list.append(rel_path)

            ext = fpath.suffix.lower()
            ext_counts[ext] = ext_counts.get(ext, 0) + 1

            lower_name = fname.lower()
            if lower_name in ("readme.md", "readme.txt") and not readme_text:
                try:
                    readme_text = fpath.read_text(encoding="utf-8", errors="ignore")[:6000]
                except Exception:
                    pass
            elif lower_name == "package.json" and not package_info:
                try:
                    package_info = json.loads(fpath.read_text(encoding="utf-8", errors="ignore"))
                except Exception:
                    pass
            elif lower_name == "requirements.txt":
                tech_stack.append("Python")
                try:
                    reqs = [
                        line.strip().split("==")[0].split(">=")[0]
                        for line in fpath.read_text(encoding="utf-8", errors="ignore").splitlines()
                        if line.strip() and not line.strip().startswith("#")
                    ]
                    tech_stack.extend(reqs[:12])
                except Exception:
                    pass

    # Detect tech stack from extensions and package.json
    if ".py" in ext_counts and "Python" not in tech_stack:
        tech_stack.append("Python")
    if ".ts" in ext_counts or ".tsx" in ext_counts:
        tech_stack.append("TypeScript")
    if ".js" in ext_counts or ".jsx" in ext_counts:
        tech_stack.append("JavaScript")
    if ".html" in ext_counts:
        tech_stack.append("HTML/CSS")

    if package_info:
        deps = list((package_info.get("dependencies") or {}).keys())
        tech_stack.extend(deps[:10])

    # Deduplicate tech stack preserving order
    seen = set()
    tech_stack = [t for t in tech_stack if not (t.lower() in seen or seen.add(t.lower()))]

    # Parse README headings as real features/sections
    if readme_text:
        current_title = "Project Overview"
        current_lines: List[str] = []
        for line in readme_text.splitlines():
            if line.startswith("#"):
                if current_lines:
                    body = "\n".join(current_lines).strip()
                    if body:
                        sections.append(ExtractedSection(title=current_title, content=body[:1200], source="README.md"))
                current_title = line.lstrip("#").strip()
                if current_title and len(current_title) < 80:
                    features.append(current_title)
                current_lines = []
            else:
                current_lines.append(line)
        if current_lines:
            body = "\n".join(current_lines).strip()
            if body:
                sections.append(ExtractedSection(title=current_title, content=body[:1200], source="README.md"))

    if not sections:
        sections.append(
            ExtractedSection(
                title="Project Structure",
                content="Key files:\n" + "\n".join(f"- {f}" for f in file_list[:25]),
                source=str(root),
            )
        )

    # Top-level folders as features if README had none
    if not features:
        top_dirs = sorted({p.split(os.sep)[0] for p in file_list if os.sep in p})
        features = [f"Module: {d}" for d in top_dirs[:8]]

    # Discover real routes / pages / business modules from code files
    import re
    route_hits: dict[str, list[str]] = {}
    route_pattern = re.compile(
        r"""(?:@(?:app|router)\.(?:get|post|put|delete)|Route::(?:get|post)|path\s*:\s*|href\s*=\s*)['"](/[a-zA-Z0-9_\-/]+)['"]"""
    )
    for rel_path in file_list[:120]:
        fpath = root / rel_path
        if fpath.suffix.lower() not in {".py", ".js", ".ts", ".tsx", ".jsx", ".php", ".vue", ".html"}:
            continue
        try:
            text = fpath.read_text(encoding="utf-8", errors="ignore")[:8000]
        except Exception:
            continue
        for match in route_pattern.findall(text):
            seg = match.strip("/").split("/")[0]
            if seg and seg not in {"api", "static", "assets", "css", "js"}:
                route_hits.setdefault(seg, []).append(f"{match} ({rel_path})")

    for seg, hits in list(route_hits.items())[:10]:
        label = f"Feature / Module: {seg}"
        if label not in features:
            features.append(label)
        sections.append(
            ExtractedSection(
                title=label,
                content="Detected routes/endpoints:\n" + "\n".join(f"- {h}" for h in dict.fromkeys(hits[:6])),
                source=seg,
            )
        )

    title = package_info.get("name") or root.name
    summary = (
        package_info.get("description")
        or (sections[0].content[:300] if sections else f"Local project at {root}")
    )

    return ExtractedProjectData(
        source_type="directory",
        source_value=str(root),
        title=title,
        summary=summary,
        tech_stack=tech_stack[:15],
        key_files=file_list[:30],
        features=features[:12],
        sections=sections[:10],
        screenshots=[],
        raw_stats={"total_files_scanned": len(file_list), "extensions": ext_counts},
    )


def extract_from_url(
    url: str,
    output_dir: str,
    max_pages: int = 15,
    interactive_login: bool = False,
    wait_for_login_fn=None,
    auth_state_path: Optional[str] = None,
) -> ExtractedProjectData:
    """Load a local or public URL using Playwright, capture real screenshots and DOM content."""
    from playwright.sync_api import sync_playwright

    parsed = urlparse(url)
    if not parsed.scheme:
        url = "http://" + url
        parsed = urlparse(url)

    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    screenshots: List[str] = []
    sections: List[ExtractedSection] = []
    features: List[str] = []
    page_title = parsed.netloc or url
    summary = ""

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not interactive_login)
        context_kwargs = {"viewport": {"width": 1280, "height": 720}}
        if auth_state_path and Path(auth_state_path).exists() and not interactive_login:
            context_kwargs["storage_state"] = auth_state_path
        if interactive_login:
            rec_dir = out_path / "live_recording"
            rec_dir.mkdir(parents=True, exist_ok=True)
            context_kwargs["record_video_dir"] = str(rec_dir)
            context_kwargs["record_video_size"] = {"width": 1280, "height": 720}
        context = browser.new_context(**context_kwargs)
        page = context.new_page()

        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        if interactive_login:
            if wait_for_login_fn is not None:
                wait_for_login_fn()
            else:
                page.wait_for_timeout(45000)
            if auth_state_path:
                Path(auth_state_path).parent.mkdir(parents=True, exist_ok=True)
                context.storage_state(path=auth_state_path)
        else:
            page.wait_for_timeout(1500)

        page_title = page.title() or parsed.netloc or url
        shot_main = str(out_path / "screen_1_home.png")
        page.screenshot(path=shot_main, full_page=False)
        screenshots.append(shot_main)

        # Detect real web frameworks & technologies from DOM/HTML
        detected_tech = ["Web Application", parsed.scheme.upper()]
        html_sample = page.content()[:25000].lower()
        if "csrf-token" in html_sample or "laravel" in html_sample or "livewire" in html_sample:
            detected_tech.append("Laravel (PHP)")
        if "livewire" in html_sample:
            detected_tech.append("Livewire")
        if "__next_data__" in html_sample or "_next/static" in html_sample:
            detected_tech.append("Next.js (React)")
        elif "react" in html_sample or "data-reactroot" in html_sample:
            detected_tech.append("React")
        if "nuxt" in html_sample or "__nuxt" in html_sample:
            detected_tech.append("Nuxt.js (Vue)")
        elif "vue" in html_sample or "v-bind" in html_sample:
            detected_tech.append("Vue.js")
        if "tailwind" in html_sample:
            detected_tech.append("Tailwind CSS")
        if "bootstrap" in html_sample:
            detected_tech.append("Bootstrap")
        if "jquery" in html_sample:
            detected_tech.append("jQuery")

        # Extract real visible text & headings
        headings = page.eval_on_selector_all(
            "h1, h2, h3",
            "els => els.map(e => e.innerText.trim()).filter(Boolean).slice(0, 12)",
        )
        buttons_links = page.eval_on_selector_all(
            "a, button",
            "els => els.map(e => e.innerText.trim()).filter(t => t && t.length < 50).slice(0, 15)",
        )
        body_text = page.inner_text("body")[:3000]
        summary = body_text[:350].replace("\n", " ").strip()

        sections.append(
            ExtractedSection(
                title=f"Main Page: {page_title}",
                content=body_text[:1200],
                screenshot_path=shot_main,
                source=url,
            )
        )

        features.extend(headings[:8])
        if buttons_links:
            sections.append(
                ExtractedSection(
                    title="Interactive Controls & Navigation",
                    content="Detected UI actions/links: " + ", ".join(dict.fromkeys(buttons_links)),
                    screenshot_path=shot_main,
                    source=url,
                )
            )

        # Prioritize sidebar / navigation menu links so all modules are discovered
        nav_hrefs = page.eval_on_selector_all(
            "nav a[href], aside a[href], .sidebar a[href], .main-sidebar a[href], [role='navigation'] a[href]",
            """els => els.map(e => ({href: e.href, text: (e.innerText || '').trim()}))
                .filter(x => x.href && x.href.startsWith(window.location.origin) && x.href !== window.location.href)""",
        )
        for item in nav_hrefs:
            if item["text"] and len(item["text"]) < 50:
                features.append(item["text"])

        other_hrefs = page.eval_on_selector_all(
            "a[href]",
            """els => els.map(e => e.href).filter(h => h && h.startsWith(window.location.origin) && h !== window.location.href)""",
        )
        internal_hrefs = [x["href"] for x in nav_hrefs] + other_hrefs
        visited = {url}
        idx = 2
        for href in dict.fromkeys(internal_hrefs):
            if idx > max_pages:
                break
            low = href.lower()
            if href in visited or any(k in low for k in ("logout", "signout", "sign-out", "delete", "destroy")):
                continue
            visited.add(href)
            try:
                page.goto(href, wait_until="domcontentloaded", timeout=15000)
                page.wait_for_timeout(1000)
                sub_title = page.title() or href
                shot_sub = str(out_path / f"screen_{idx}.png")
                page.screenshot(path=shot_sub, full_page=False)
                screenshots.append(shot_sub)
                sub_text = page.inner_text("body")[:1000]
                sections.append(
                    ExtractedSection(
                        title=f"Page: {sub_title}",
                        content=sub_text,
                        screenshot_path=shot_sub,
                        source=href,
                    )
                )
                idx += 1
            except Exception:
                continue

        browser.close()

    return ExtractedProjectData(
        source_type="url",
        source_value=url,
        title=page_title,
        summary=summary or f"Web application at {url}",
        tech_stack=list(dict.fromkeys(detected_tech)),
        key_files=[],
        features=list(dict.fromkeys(features))[:10],
        sections=sections,
        screenshots=screenshots,
        raw_stats={"pages_captured": len(screenshots)},
    )
