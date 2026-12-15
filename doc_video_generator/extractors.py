"""
Real-data extractors for:
1. Local Project Directory (scans files, README, configs, code structure, endpoints/components)
2. Local or Public URL (uses Playwright to load pages, capture screenshots, extract DOM content)

Only facts that actually exist in the source are returned. Secret files are never
read or listed, and the URL extractor only performs GET navigation (it never
submits a form or clicks a dangerous action).
"""

from __future__ import annotations

import html as _html
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse


class ExtractionCancelled(Exception):
    """Raised when the caller cancels a long-running extraction."""


ProgressCb = Callable[[int, str], None]
CancelCb = Callable[[], bool]


@dataclass
class ExtractedSection:
    title: str
    content: str
    screenshot_path: Optional[str] = None
    source: str = ""
    kind: str = "page"
    headings: List[str] = field(default_factory=list)
    actions: List[str] = field(default_factory=list)
    fields: List[str] = field(default_factory=list)


@dataclass
class ExtractedProjectData:
    source_type: str
    source_value: str
    title: str
    summary: str
    tech_stack: List[str] = field(default_factory=list)
    key_files: List[str] = field(default_factory=list)
    features: List[str] = field(default_factory=list)
    sections: List[ExtractedSection] = field(default_factory=list)
    screenshots: List[str] = field(default_factory=list)
    raw_stats: dict = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)


# Directories that never contain useful product facts (or are huge/unsafe).
IGNORE_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".ssh",
    ".venv",
    ".idea",
    ".vscode",
    ".cache",
    ".next",
    ".nuxt",
    ".tox",
    ".mypy_cache",
    ".pytest_cache",
    "node_modules",
    "__pycache__",
    "venv",
    "env",
    "dist",
    "build",
    "outputs",
    "vendor",
    "target",
    "bin",
    "obj",
    "coverage",
    "storage",
    "bower_components",
    "generated_outputs",
    "models",
    "secrets",
    "credentials",
}

# Names (or name fragments) that must never be read, listed or counted.
_SECRET_NAME_PATTERNS = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"^\.env",
        r"\.pem$",
        r"\.key$",
        r"\.p12$",
        r"\.pfx$",
        r"\.keystore$",
        r"\.jks$",
        r"^id_rsa",
        r"^id_dsa",
        r"^id_ed25519",
        r"credentials",
        r"secret",
        r"^auth_state\.json$",
    )
)


def _is_secret_file(name: str) -> bool:
    return any(pattern.search(name) for pattern in _SECRET_NAME_PATTERNS)


def _emit(progress_cb: Optional[ProgressCb], pct: int, msg: str) -> None:
    if progress_cb is None:
        return
    pct = max(0, min(100, int(pct)))
    try:
        progress_cb(pct, str(msg))
    except Exception:
        # A presentation callback must never corrupt data extraction.
        pass


def _check_cancel(cancel_cb: Optional[CancelCb]) -> None:
    if cancel_cb is not None and cancel_cb():
        raise ExtractionCancelled("Extraction was cancelled by the user.")


def _read_text(path: Path, max_bytes: int = 250_000) -> str:
    try:
        with path.open("rb") as handle:
            raw = handle.read(max_bytes)
    except (OSError, ValueError):
        return ""
    return raw.decode("utf-8", errors="ignore")


def _load_json(path: Path) -> dict:
    text = _read_text(path)
    if not text:
        return {}
    try:
        value = json.loads(text)
    except (ValueError, TypeError):
        return {}
    return value if isinstance(value, dict) else {}


# ---------------------------------------------------------------------------
# README / Markdown helpers
# ---------------------------------------------------------------------------

_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_MD_LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_MD_REF_LINK_RE = re.compile(r"\[([^\]]*)\]\[[^\]]*\]")
_HTML_TAG_RE = re.compile(r"<[^>]*>")
_REF_DEF_RE = re.compile(r"^\s*\[[^\]]+\]:\s+\S+")

_GENERIC_README_TITLES = {
    "overview",
    "introduction",
    "about",
    "contents",
    "table of contents",
    "features",
    "feature list",
    "key features",
    "requirements",
    "prerequisites",
    "installation",
    "install",
    "getting started",
    "quick start",
    "usage",
    "how to use",
    "configuration",
    "config",
    "environment variables",
    "api",
    "api reference",
    "documentation",
    "docs",
    "screenshots",
    "demo",
    "examples",
    "testing",
    "tests",
    "contributing",
    "license",
    "changelog",
    "roadmap",
    "faq",
    "credits",
    "acknowledgements",
    "authors",
}


def _clean_inline(text: str) -> str:
    """Strip Markdown decoration while keeping the visible words."""
    if not text:
        return ""
    text = _html.unescape(text)
    # Images/badges first: a linked badge becomes an empty link, then disappears.
    text = _MD_IMAGE_RE.sub("", text)
    text = _MD_LINK_RE.sub(r"\1", text)
    text = _MD_REF_LINK_RE.sub(r"\1", text)
    text = _HTML_TAG_RE.sub("", text)
    text = _html.unescape(text)

    for _ in range(3):
        text = re.sub(r"\*\*([^*\n]+)\*\*", r"\1", text)
        text = re.sub(r"__([^_\n]+)__", r"\1", text)
        text = re.sub(r"~~([^~\n]+)~~", r"\1", text)
        text = re.sub(r"\*([^*\n]+)\*", r"\1", text)
        text = re.sub(r"(?<![\w])_([^_\n]+)_(?![\w])", r"\1", text)
        text = re.sub(r"`([^`\n]+)`", r"\1", text)

    text = text.replace("**", "").replace("~~", "").replace("`", "")
    text = text.replace("|", " ")
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    return text.strip()


def _clean_markdown_body(text: str) -> str:
    """Clean body text, keeping fenced code untouched and collapsing blanks."""
    lines: List[str] = []
    in_fence = False
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        stripped = raw.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            continue
        if in_fence:
            lines.append(raw.rstrip())
            continue
        if _REF_DEF_RE.match(raw):
            continue
        # Markdown table separator row.
        if "|" in raw and "-" in raw and re.fullmatch(r"\s*\|?[\s:|\-]+\|?\s*", raw):
            continue
        lines.append(_clean_inline(raw))

    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()

    result: List[str] = []
    previous_blank = False
    for line in lines:
        if not line:
            if result and not previous_blank:
                result.append("")
            previous_blank = True
        else:
            result.append(line)
            previous_blank = False
    return "\n".join(result).strip()


def _parse_readme_sections(text: str) -> List[Tuple[str, str]]:
    """Split a README on headings that are outside fenced code blocks."""
    parsed: List[Tuple[str, str]] = []
    title = "Overview"
    body_lines: List[str] = []
    in_fence = False

    def flush() -> None:
        body = _clean_markdown_body("\n".join(body_lines))
        if body:
            parsed.append((title, body))

    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        stripped = raw.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            body_lines.append(raw)
            continue
        if not in_fence:
            match = re.match(r"^(#{1,6})\s+(.+?)\s*$", stripped)
            if match:
                flush()
                heading = _clean_inline(match.group(2))
                heading = re.sub(r"\s+#+\s*$", "", heading).strip()
                title = heading[:120] or "Section"
                body_lines = []
                continue
        body_lines.append(raw)
    flush()
    return [(heading, content) for heading, content in parsed if content]


def _merge_tiny_sections(
    sections: Sequence[Tuple[str, str]], min_chars: int = 40
) -> List[Tuple[str, str]]:
    """Merge sections whose body is shorter than ``min_chars``."""
    merged: List[Tuple[str, str]] = []
    pending = ""
    for title, content in sections:
        content = (content or "").strip()
        if pending:
            content = (pending + "\n" + content).strip()
            pending = ""
        if not content:
            continue
        if len(content) < min_chars:
            if merged:
                previous_title, previous_content = merged[-1]
                merged[-1] = (previous_title, (previous_content + "\n" + content).strip())
            else:
                pending = content
            continue
        merged.append((title, content))

    if pending:
        if merged:
            previous_title, previous_content = merged[-1]
            merged[-1] = (previous_title, (previous_content + "\n" + pending).strip())
        else:
            merged.append(("Overview", pending))
    return merged


def _summarize_text(text: str, limit: int = 300) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text[:limit].strip()


def _readme_features(sections: Sequence[Tuple[str, str]]) -> List[str]:
    features: List[str] = []
    seen = set()

    def add(value: str) -> None:
        value = value.strip(" -:\t")
        if 2 <= len(value) <= 140 and value.lower() not in seen:
            seen.add(value.lower())
            features.append(value)

    # Bullet lists inside a "Features" style section are the strongest signal.
    for title, content in sections:
        key = title.strip().strip(":").lower()
        if key not in {"feature", "features", "key features", "feature list", "highlights"}:
            continue
        for line in content.splitlines():
            match = re.match(r"^(?:[-*\u2022+]|\d+[.)])\s+(.+)$", line.strip())
            if match:
                add(match.group(1))

    if len(features) < 2:
        for title, _content in sections:
            key = title.strip().strip(":").lower()
            if key and key not in _GENERIC_README_TITLES:
                add(title)
    return features[:10]


# ---------------------------------------------------------------------------
# Project file helpers
# ---------------------------------------------------------------------------


def _first_file(file_list: Sequence[str], *names: str) -> Optional[str]:
    """Return the first matching path; os.walk puts root files first."""
    wanted = {name.lower() for name in names}
    for rel_path in file_list:
        if Path(rel_path).name.lower() in wanted:
            return rel_path
    return None


def _find_dockerfile(file_list: Sequence[str]) -> Optional[str]:
    for rel_path in file_list:
        if Path(rel_path).name.lower() == "dockerfile":
            return rel_path
    for rel_path in file_list:
        if Path(rel_path).name.lower().startswith("dockerfile."):
            return rel_path
    return None


def _dep_name(raw: str) -> str:
    raw = raw.strip().strip("\"'")
    raw = raw.split(";", 1)[0].strip()
    match = re.match(r"([A-Za-z0-9_.@/\-]+)", raw)
    return match.group(1).lower() if match else ""


def _toml_dep_names(text: str) -> List[str]:
    """Best-effort dependency names from pyproject.toml / Cargo.toml."""
    names: List[str] = []
    section = ""
    in_array = False

    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        header = re.match(r"^\[([^\]]+)\]$", line)
        if header:
            section = header.group(1).strip().lower()
            in_array = False
            continue

        dep_section = "dependencies" in section
        is_project_deps = bool(re.match(r"^dependencies\s*=", line, re.IGNORECASE))
        if dep_section or is_project_deps:
            array_start = re.match(
                r"^[A-Za-z0-9_.@/\-]+\s*=\s*\[(.*)$", line
            )
            if array_start:
                rest = array_start.group(1)
                for quoted in re.findall(r"[\"']([^\"']+)[\"']", rest):
                    name = _dep_name(quoted)
                    if name:
                        names.append(name)
                in_array = "]" not in rest
                continue

        if in_array:
            for quoted in re.findall(r"[\"']([^\"']+)[\"']", line):
                name = _dep_name(quoted)
                if name:
                    names.append(name)
            if "]" in line:
                in_array = False
            continue

        if dep_section:
            key_match = re.match(r"^([A-Za-z0-9_.@/\-]+)\s*=", line)
            if key_match:
                name = _dep_name(key_match.group(1))
                if name:
                    names.append(name)
    return names


_JS_DEP_LABELS = {
    "next": "Next.js",
    "react": "React",
    "react-dom": "React",
    "vue": "Vue.js",
    "nuxt": "Nuxt.js",
    "nuxt3": "Nuxt.js",
    "@angular/core": "Angular",
    "svelte": "Svelte",
    "express": "Express",
    "fastify": "Fastify",
    "@nestjs/core": "NestJS",
    "tailwindcss": "Tailwind CSS",
    "bootstrap": "Bootstrap",
    "jquery": "jQuery",
    "typescript": "TypeScript",
    "vite": "Vite",
}

_PY_DEP_LABELS = {
    "fastapi": "FastAPI",
    "django": "Django",
    "flask": "Flask",
    "starlette": "Starlette",
    "sqlalchemy": "SQLAlchemy",
    "pydantic": "Pydantic",
    "uvicorn": "Uvicorn",
    "gunicorn": "Gunicorn",
    "celery": "Celery",
    "alembic": "Alembic",
    "pytest": "pytest",
}

_PHP_DEP_LABELS = {
    "laravel/framework": "Laravel",
    "symfony/framework-bundle": "Symfony",
    "livewire/livewire": "Livewire",
    "inertiajs/inertia-laravel": "Inertia.js",
    "slim/slim": "Slim",
}

_CARGO_DEP_LABELS = {
    "actix-web": "Actix Web",
    "axum": "Axum",
    "rocket": "Rocket",
    "tokio": "Tokio",
    "serde": "Serde",
    "diesel": "Diesel",
}


def _pubspec_has_flutter(text: str) -> bool:
    in_dependencies = False
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        if re.match(r"^[A-Za-z0-9_]+\s*:\s*$", line):
            in_dependencies = line.strip() in {"dependencies:", "dev_dependencies:"}
            continue
        if in_dependencies and re.match(r"^\s+flutter\s*:", line):
            return True
    return False


def _detect_tech(root: Path, file_list: Sequence[str]) -> Tuple[List[str], dict]:
    """Detect real technologies from dependency manifests and source files."""
    tech: List[str] = []
    seen = set()
    package_data: dict = {}

    def add(label: str) -> None:
        label = (label or "").strip()
        if label and label.lower() not in seen:
            seen.add(label.lower())
            tech.append(label)

    # Node / JavaScript ecosystem
    package_rel = _first_file(file_list, "package.json")
    if package_rel:
        package_data = _load_json(root / package_rel)
        add("Node.js")
        dependencies = set()
        for key in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
            value = package_data.get(key)
            if isinstance(value, dict):
                dependencies.update(str(name).lower() for name in value)
        for dependency, label in _JS_DEP_LABELS.items():
            if dependency in dependencies:
                add(label)
    if _first_file(file_list, "tsconfig.json"):
        add("TypeScript")

    # Python
    requirements_rel = _first_file(file_list, "requirements.txt")
    if requirements_rel:
        add("Python")
        requirements_text = _read_text(root / requirements_rel)
        for raw in requirements_text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line or line.startswith("-"):
                continue
            name = _dep_name(line)
            if name in _PY_DEP_LABELS:
                add(_PY_DEP_LABELS[name])

    pyproject_rel = _first_file(file_list, "pyproject.toml")
    if pyproject_rel:
        add("Python")
        pyproject_text = _read_text(root / pyproject_rel)
        for name in _toml_dep_names(pyproject_text):
            if name in _PY_DEP_LABELS:
                add(_PY_DEP_LABELS[name])

    # PHP / Laravel
    composer_rel = _first_file(file_list, "composer.json")
    if composer_rel:
        add("PHP")
        composer_data = _load_json(root / composer_rel)
        php_dependencies = set()
        for key in ("require", "require-dev"):
            value = composer_data.get(key)
            if isinstance(value, dict):
                php_dependencies.update(str(name).lower() for name in value)
        for dependency, label in _PHP_DEP_LABELS.items():
            if dependency in php_dependencies:
                add(label)

    # Dart / Flutter
    pubspec_rel = _first_file(file_list, "pubspec.yaml")
    if pubspec_rel:
        add("Dart")
        if _pubspec_has_flutter(_read_text(root / pubspec_rel)):
            add("Flutter")

    # Go
    go_mod_rel = _first_file(file_list, "go.mod")
    if go_mod_rel:
        add("Go")
        go_text = _read_text(root / go_mod_rel)
        for marker, label in (
            ("github.com/gin-gonic/gin", "Gin"),
            ("github.com/labstack/echo", "Echo"),
            ("github.com/gofiber/fiber", "Fiber"),
            ("gorm.io/gorm", "GORM"),
        ):
            if marker in go_text:
                add(label)

    # Rust
    cargo_rel = _first_file(file_list, "Cargo.toml")
    if cargo_rel:
        add("Rust")
        cargo_deps = set(_toml_dep_names(_read_text(root / cargo_rel)))
        for dependency, label in _CARGO_DEP_LABELS.items():
            if dependency in cargo_deps:
                add(label)

    # Java / Maven
    pom_rel = _first_file(file_list, "pom.xml")
    if pom_rel:
        add("Java")
        add("Maven")
        pom_text = _read_text(root / pom_rel)
        if re.search(r"<artifactId>\s*spring-boot", pom_text, re.IGNORECASE):
            add("Spring Boot")
        if "quarkus" in pom_text.lower():
            add("Quarkus")

    # Docker base image (real instruction, not a guess)
    docker_rel = _find_dockerfile(file_list)
    if docker_rel:
        add("Docker")
        docker_text = _read_text(root / docker_rel)
        from_match = re.search(r"(?im)^\s*FROM\s+([^\s]+)", docker_text)
        if from_match:
            image = from_match.group(1).lower()
            if "python" in image:
                add("Python")
            elif "node" in image:
                add("Node.js")
            elif "php" in image:
                add("PHP")
            elif any(part in image for part in ("openjdk", "temurin", "maven", "gradle")):
                add("Java")
            elif image.startswith("golang") or "/go:" in image:
                add("Go")
            elif "rust" in image:
                add("Rust")

    # Languages that are genuinely present as source files.
    extensions = {Path(rel_path).suffix.lower() for rel_path in file_list}
    for extension, label in (
        (".py", "Python"),
        (".php", "PHP"),
        (".dart", "Dart"),
        (".go", "Go"),
        (".rs", "Rust"),
        (".java", "Java"),
        (".cs", "C#"),
        (".rb", "Ruby"),
        (".kt", "Kotlin"),
        (".swift", "Swift"),
        (".ts", "TypeScript"),
        (".tsx", "TypeScript"),
        (".js", "JavaScript"),
        (".jsx", "JavaScript"),
    ):
        if extension in extensions:
            add(label)
    if extensions & {".html", ".htm", ".css", ".scss"}:
        add("HTML/CSS")

    return tech, package_data


# ---------------------------------------------------------------------------
# Route / endpoint discovery
# ---------------------------------------------------------------------------

CODE_EXTENSIONS = {
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".php",
    ".vue",
    ".go",
    ".rb",
    ".java",
    ".kt",
    ".cs",
    ".rs",
}

_VERSION_SEGMENT_RE = re.compile(r"^(?:v|version)[-_]?\d+(?:\.\d+)*$", re.IGNORECASE)

_PY_METHOD_DECORATOR_RE = re.compile(
    r"@\s*[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\.(get|post|put|patch|delete|options|head)\s*"
    r"\(\s*['\"]([^'\"]+)['\"]",
    re.IGNORECASE,
)
_PY_ROUTE_DECORATOR_RE = re.compile(
    r"@\s*[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\.route\s*"
    r"\(\s*['\"]([^'\"]+)['\"]([^)]*)",
    re.IGNORECASE | re.DOTALL,
)
_METHODS_ARG_RE = re.compile(r"methods\s*=\s*\[([^\]]*)\]", re.IGNORECASE)
_PHP_STRING = r"(?:'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\")"
# Comments and strings are matched first, so braces and "Route::" inside them are not seen.
_PHP_TOKEN_RE = re.compile(r"//[^\n]*|/\*.*?\*/|" + _PHP_STRING + r"|Route::|[{};]", re.DOTALL)
_LARAVEL_VERB_RE = re.compile(
    r"Route::(get|post|put|patch|delete|options|head|view|any|resource|apiResource)\s*"
    r"\(\s*['\"]([^'\"]*)['\"]",
    re.IGNORECASE,
)
_LARAVEL_PREFIX_RE = re.compile(
    r"(?:prefix\(|['\"]prefix['\"]\s*=>)\s*(?:config\(\s*['\"][^'\"]*['\"]\s*,\s*)?['\"]([^'\"]+)['\"]"
)
_LARAVEL_LIMITED_RE = re.compile(r"->\s*(?:only|except)\s*\(")


def _laravel_routes(text: str) -> List[Tuple[str, str]]:
    """(method, full path) pairs, with the prefixes of the surrounding groups.

    RESOURCE is a full list/add/edit/delete set; PAGES is one cut down by only()/except().
    """
    out: List[Tuple[str, str]] = []
    stack: List[str] = []
    start: Optional[int] = None
    for token in _PHP_TOKEN_RE.finditer(text):
        value = token.group(0)
        if value == "Route::":
            if start is None:
                start = token.start()
            verb = _LARAVEL_VERB_RE.match(text, token.start())
            if verb:
                method = {"VIEW": "GET", "ANY": "GET", "APIRESOURCE": "RESOURCE"}.get(
                    verb.group(1).upper(), verb.group(1).upper()
                )
                if method == "RESOURCE" and _LARAVEL_LIMITED_RE.search(
                    text[verb.end() : text.find(";", verb.end())]
                ):
                    method = "PAGES"
                parts = [part.strip("/") for part in (*stack, verb.group(2))]
                out.append((method, "/" + "/".join(part for part in parts if part)))
        elif value == "{":
            prefix = None
            if start is not None:
                head = text[start : token.start()]
                if "group(" in head:
                    prefix = _LARAVEL_PREFIX_RE.search(head)
            stack.append(prefix.group(1) if prefix else "")
            start = None
        elif value == "}":
            if stack:
                stack.pop()
            start = None
        elif value == ";":
            start = None
    return out


_EXPRESS_ROUTE_RE = re.compile(
    r"\b(?:app|router)\.(get|post|put|patch|delete|options|head|all)\s*"
    r"\(\s*['\"`]([^'\"`]+)['\"`]",
    re.IGNORECASE,
)


def _meaningful_route_segment(path: str) -> str:
    cleaned = path.split("?", 1)[0].split("#", 1)[0]
    for raw_segment in cleaned.strip("/").split("/"):
        segment = raw_segment.strip()
        if not segment:
            continue
        lowered = segment.lower()
        if lowered == "api":
            continue
        if _VERSION_SEGMENT_RE.match(lowered):
            continue
        if segment.startswith(("{", ":", "<")) or (
            segment.startswith("[") and segment.endswith("]")
        ):
            continue
        return _clean_inline(segment) or segment
    return "root"


def _candidate_code_lines(text: str) -> str:
    """Drop full-line comments so commented-out routes are not reported."""
    active: List[str] = []
    in_block_comment = False
    for raw in text.splitlines():
        stripped = raw.strip()
        if in_block_comment:
            if "*/" in stripped:
                in_block_comment = False
            continue
        if stripped.startswith("/*"):
            if "*/" not in stripped:
                in_block_comment = True
            continue
        if stripped.startswith(("#", "//", "*")):
            continue
        active.append(raw)
    return "\n".join(active)


# Background calls and setup pages: real addresses, but not something a reader opens.
_HELPER_SEGMENT_RE = re.compile(
    r"^(?:get|check|delete|update|toggle|save|post|store|set|test|attach|load|fetch|validate|mark|sync)[-_]"
    r"|ajax|^(?:install|webhooks?|_debugbar|sanctum|broadcasting|root|up|health|cron)$",
    re.IGNORECASE,
)
MAX_ROUTE_SECTIONS = 24


def _rank_route_groups(groups: Dict[str, list]) -> List[str]:
    """Biggest product areas first; helper addresses only when there is nothing else."""

    def weight(segment: str) -> int:
        return sum(5 if method in ("RESOURCE", "PAGES") else 2 if method == "GET" and "{" not in path else 1
                   for method, path, _files in groups[segment])

    useful = [name for name in groups if not _HELPER_SEGMENT_RE.search(name)] or list(groups)
    return sorted(useful, key=lambda name: (-weight(name), name))


def _segment_title(segment: str) -> str:
    words = re.sub(r"[-_]+", " ", segment).strip()
    return words[:1].upper() + words[1:]


def _scan_routes(
    root: Path,
    file_list: Sequence[str],
    cancel_cb: Optional[CancelCb] = None,
    max_files: int = 4000,
) -> Tuple[List[Tuple[str, str, str]], int]:
    """Return (method, path, file) route facts and the set of scanned files."""
    found: Dict[Tuple[str, str], set] = {}
    scanned = 0

    # Files that normally declare routes go first, so a big project cannot push them out.
    ordered = sorted(
        file_list, key=lambda name: not re.search(r"route|urls|controller|server|main|app\.", name, re.I)
    )
    for rel_path in ordered:
        if scanned >= max_files:
            break
        if Path(rel_path).suffix.lower() not in CODE_EXTENSIONS:
            continue
        if rel_path.lower().endswith(".min.js") or rel_path.startswith("public/"):
            continue  # built browser files: calls in them are not routes
        _check_cancel(cancel_cb)
        text = _read_text(root / rel_path, 250_000)
        if not text:
            continue
        scanned += 1
        code = _candidate_code_lines(text)

        def add(method: str, path: str) -> None:
            method = (method or "").strip().upper()
            path = (path or "").strip()
            if not method or not path.startswith(("/", "~/")):
                return
            found.setdefault((method, path), set()).add(rel_path)

        for match in _PY_METHOD_DECORATOR_RE.finditer(code):
            add(match.group(1), match.group(2))

        for match in _PY_ROUTE_DECORATOR_RE.finditer(code):
            methods_match = _METHODS_ARG_RE.search(match.group(2))
            if methods_match:
                methods = [
                    item.strip().strip("\"'").upper()
                    for item in methods_match.group(1).split(",")
                    if item.strip()
                ]
            else:
                methods = ["GET"]
            for method in methods or ["GET"]:
                add(method, match.group(1))

        if rel_path.lower().endswith(".php"):
            for method, path in _laravel_routes(text):
                add(method, path)

        for match in _EXPRESS_ROUTE_RE.finditer(code):
            add(match.group(1), match.group(2))

    routes = [
        (method, path, ", ".join(sorted(files)))
        for (method, path), files in found.items()
    ]
    routes.sort(key=lambda item: (item[0], item[1], item[2]))
    return routes, scanned


# ---------------------------------------------------------------------------
# Directory extraction
# ---------------------------------------------------------------------------


def extract_from_directory(
    dir_path: str,
    max_files: int = 20000,
    *,
    progress_cb: Optional[ProgressCb] = None,
    cancel_cb: Optional[CancelCb] = None,
) -> ExtractedProjectData:
    """Scan a local project directory and extract only real, observable facts."""
    root = Path(dir_path).resolve()
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"Directory not found: {dir_path}")

    limit = max(1, int(max_files))
    file_list: List[str] = []
    ext_counts: Dict[str, int] = {}
    truncated = False

    _check_cancel(cancel_cb)
    _emit(progress_cb, 1, "🔎 កំពុងស្កេនឯកសារគម្រោង...")

    class _StopWalk(Exception):
        pass

    last_pct = 1
    try:
        for current_root, dirs, files in os.walk(root):
            dirs[:] = sorted(
                (
                    name
                    for name in dirs
                    if name not in IGNORE_DIRS and not name.startswith(".")
                ),
                key=lambda value: (value.lower(), value),
            )
            rel_dir = Path(current_root).relative_to(root)
            for filename in sorted(files, key=lambda value: (value.lower(), value)):
                _check_cancel(cancel_cb)
                if _is_secret_file(filename):
                    continue
                if len(file_list) >= limit:
                    truncated = True
                    raise _StopWalk

                rel_path = (
                    filename
                    if rel_dir == Path(".")
                    else (rel_dir / filename).as_posix()
                )
                file_list.append(rel_path)
                extension = (Path(filename).suffix or "").lower()
                ext_counts[extension] = ext_counts.get(extension, 0) + 1

                if len(file_list) % 50 == 0 or len(file_list) == limit:
                    pct = 5 + int(20 * len(file_list) / limit)
                    if pct > last_pct:
                        last_pct = pct
                        _emit(
                            progress_cb,
                            pct,
                            f"🔎 បានស្កេន {len(file_list)} ឯកសារ",
                        )
    except _StopWalk:
        pass

    _check_cancel(cancel_cb)
    _emit(progress_cb, 28, f"🔎 បានស្កេន {len(file_list)} ឯកសារ")

    # README: only the first (root-most) README is used.
    readme_rel = _first_file(
        file_list,
        "readme.md",
        "readme.markdown",
        "readme.txt",
        "readme.rst",
        "readme",
    )
    readme_text = _read_text(root / readme_rel, 500_000) if readme_rel else ""
    raw_readme_sections = _parse_readme_sections(readme_text) if readme_text else []
    merged_readme_sections = _merge_tiny_sections(raw_readme_sections)[:12]
    readme_sections = [
        ExtractedSection(
            title=title,
            content=content[:2500],
            source=readme_rel or "",
            kind="readme",
        )
        for title, content in merged_readme_sections
    ]

    _check_cancel(cancel_cb)
    _emit(progress_cb, 42, "🧩 កំពុងរកបច្ចេកវិទ្យា...")
    tech_stack, package_data = _detect_tech(root, file_list)

    _check_cancel(cancel_cb)
    _emit(progress_cb, 58, "🧭 កំពុងរកផ្លូវ (Routes)...")
    routes, _route_files_scanned = _scan_routes(root, file_list, cancel_cb)

    grouped_routes: Dict[str, List[Tuple[str, str, str]]] = {}
    for method, path, source_files in routes:
        segment = _meaningful_route_segment(path)
        grouped_routes.setdefault(segment, []).append((method, path, source_files))

    ranked = _rank_route_groups(grouped_routes)
    route_sections: List[ExtractedSection] = []
    for segment in ranked[:MAX_ROUTE_SECTIONS]:
        items = grouped_routes[segment]
        lines = [
            f"- {method} {path}" + (f" ({files})" if files else "")
            for method, path, files in items
        ]
        source_files = sorted(
            {
                file_name
                for _method, _path, files in items
                for file_name in (files.split(", ") if files else [])
            }
        )
        route_sections.append(
            ExtractedSection(
                title=_segment_title(segment),
                content=("Detected endpoints:\n" + "\n".join(lines))[:4000],
                source=source_files[0] if source_files else segment,
                kind="routes",
            )
        )

    # A README's own feature list wins; its plain headings ("License") do not beat real modules.
    features = _readme_features(merged_readme_sections)
    if len(ranked) >= 6 and set(features) <= {title for title, _body in merged_readme_sections}:
        features = []
    for segment in ranked:
        label = _segment_title(segment)
        if label.lower() not in {item.lower() for item in features}:
            features.append(label)
        if len(features) >= 12:
            break

    if not features:
        top_directories = sorted(
            {rel_path.split("/", 1)[0] for rel_path in file_list if "/" in rel_path}
        )
        features = [f"Module: {name}" for name in top_directories[:8]]

    sections: List[ExtractedSection] = list(readme_sections) + route_sections
    if not readme_sections:
        key_files = file_list[:25]
        structure_body = (
            "Key files:\n" + "\n".join(f"- {rel_path}" for rel_path in key_files)
            if key_files
            else "No readable project files were found."
        )
        sections.insert(
            0,
            ExtractedSection(
                title="Project Structure",
                content=structure_body,
                source=str(root),
                kind="structure",
            ),
        )

    title_value = package_data.get("name")
    title = str(title_value) if title_value else root.name
    description = package_data.get("description")
    summary = _summarize_text(description) if isinstance(description, str) else ""
    if not summary and readme_sections:
        summary = _summarize_text(readme_sections[0].content, 300)
    if not summary:
        summary = f"Local project at {root}"

    warnings: List[str] = []
    if truncated:
        warnings.append(
            f"គម្រោងនេះធំណាស់៖ បានអានតែ {limit:,} ឯកសារដំបូង (file limit)។ "
            "ដើម្បីបានលទ្ធផលពេញលេញ សូមជ្រើស Folder តូចជាងនេះ។"
        )

    _check_cancel(cancel_cb)
    _emit(progress_cb, 95, "📝 កំពុងរៀបចំសេចក្តីសង្ខេប...")

    data = ExtractedProjectData(
        source_type="directory",
        source_value=str(root),
        title=title,
        summary=summary,
        tech_stack=tech_stack[:20],
        key_files=file_list[:30],
        features=features[:12],
        sections=sections,
        screenshots=[],
        raw_stats={
            "total_files_scanned": len(file_list),
            "extensions": dict(sorted(ext_counts.items())),
            "routes_found": len(routes),
            "truncated": bool(truncated),
        },
        warnings=warnings,
    )
    _emit(progress_cb, 100, "✅ វិភាគរួចរាល់")
    return data


# ---------------------------------------------------------------------------
# URL extraction helpers
# ---------------------------------------------------------------------------

_NETWORKIDLE_TIMEOUT_MS = 5000
_SETTLE_DELAY_MS = 400
_FIRST_PAGE_TIMEOUT_MS = 30000
_OTHER_PAGE_TIMEOUT_MS = 20000

_PAGE_EXTENSIONS = {
    ".html",
    ".htm",
    ".shtml",
    ".xhtml",
    ".php",
    ".asp",
    ".aspx",
    ".jsp",
    ".jspx",
    ".cgi",
    ".pl",
    ".do",
    ".action",
}

_FORBIDDEN_LINK_WORDS = (
    "logout",
    "log-out",
    "log_out",
    "signout",
    "sign-out",
    "sign_out",
    "delete",
    "destroy",
    "remove",
    "cancel",
    "export",
    "download",
    "print",
    "clear",
    "reset",
    "backup",
    "restore",
    "impersonate",
    "លុប",
    "ចាកចេញ",
    "បោះបង់",
)

_LOGIN_WARNING = (
    "ទំព័រនេះត្រូវការចូលគណនី។ សូមបើកជម្រើសចូលដោយដៃ (interactive login) "
    "ដើម្បីឃើញខ្លឹមសារពេញលេញ។ "
    "This page requires sign-in. Enable interactive login to capture the full content."
)

_PAGE_TEXT_JS = r"""
() => {
  for (const selector of ['main', '[role="main"]', 'article', '#content', '.content-wrapper']) {
    for (const element of document.querySelectorAll(selector)) {
      const text = (element.innerText || element.textContent || '').trim();
      if (text.length > 80) return text;
    }
  }
  if (!document.body) return '';
  const clone = document.body.cloneNode(true);
  clone.querySelectorAll(
    'nav, aside, header, footer, script, style, noscript, [aria-hidden="true"]'
  ).forEach(node => node.remove());
  clone.querySelectorAll(
    'p, div, section, article, li, tr, h1, h2, h3, h4, h5, h6, ul, ol, table, form, fieldset'
  ).forEach(node => node.appendChild(document.createTextNode('\n')));
  clone.querySelectorAll('br').forEach(node => {
    node.replaceWith(document.createTextNode('\n'));
  });
  return clone.textContent || '';
}
"""

_PAGE_DATA_JS = r"""
() => {
  const norm = value => (value || '').replace(/\s+/g, ' ').trim();
  const isVisible = element => {
    if (!element) return false;
    const style = window.getComputedStyle(element);
    if (style.display === 'none' || style.visibility === 'hidden' || style.visibility === 'collapse') {
      return false;
    }
    if (style.opacity === '0') return false;
    const rect = element.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  };
  const unique = values => {
    const result = [];
    const seen = new Set();
    for (const value of values) {
      const cleaned = norm(value);
      if (!cleaned || seen.has(cleaned.toLowerCase())) continue;
      seen.add(cleaned.toLowerCase());
      result.push(cleaned);
    }
    return result;
  };

  const headings = unique(
    Array.from(document.querySelectorAll('h1, h2, h3'))
      .filter(isVisible)
      .map(element => element.innerText || element.textContent || '')
  ).slice(0, 12);

  const h1 = unique(
    Array.from(document.querySelectorAll('h1'))
      .filter(isVisible)
      .map(element => element.innerText || element.textContent || '')
  )[0] || '';

  const actions = unique(
    Array.from(document.querySelectorAll(
      'button, [role="button"], input[type="submit"], input[type="button"], a.btn, a.button'
    ))
      .filter(element => isVisible(element) && !element.disabled)
      .map(element => element.innerText || element.value || element.getAttribute('aria-label') || '')
  ).filter(value => value.length < 40).slice(0, 25);

  const fields = [];
  const fieldSeen = new Set();
  for (const element of document.querySelectorAll('input, select, textarea')) {
    if (!isVisible(element)) continue;
    const type = (element.getAttribute('type') || '').toLowerCase();
    if (['hidden', 'submit', 'button', 'reset', 'image'].includes(type)) continue;

    let label = '';
    if (element.labels && element.labels.length) {
      label = norm(Array.from(element.labels).map(node => node.innerText || '').join(' '));
    }
    if (!label) label = norm(element.getAttribute('aria-label'));
    if (!label) {
      const ids = (element.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean);
      label = norm(ids.map(id => {
        const node = document.getElementById(id);
        return node ? (node.innerText || '') : '';
      }).join(' '));
    }
    if (!label) label = norm(element.getAttribute('placeholder'));
    // Never read element.value: form values can contain private data.
    if (label && !fieldSeen.has(label.toLowerCase())) {
      fieldSeen.add(label.toLowerCase());
      fields.push(label);
    }
  }

  const passwordVisible = Array.from(document.querySelectorAll('input[type="password"]'))
    .some(isVisible);

  return {
    headings: headings,
    h1: h1,
    actions: actions,
    fields: fields.slice(0, 25),
    passwordVisible: passwordVisible
  };
}
"""

_TECH_JS = r"""
() => {
  const tech = [];
  const add = label => {
    if (label && !tech.includes(label)) tech.push(label);
  };
  const has = selector => !!document.querySelector(selector);

  if (window.__NEXT_DATA__ || has('#__next') || has('script[src*="/_next/"]')) {
    add('Next.js (React)');
  }
  if (has('[data-reactroot]') || has('[data-reactid]')) add('React');
  if (window.__NUXT__ || has('#__nuxt') || has('script[src*="/_nuxt/"]')) {
    add('Nuxt.js (Vue)');
  }
  if (has('[data-v-app]') || window.__VUE__) add('Vue.js');
  let vueScoped = false;
  for (const element of document.querySelectorAll('*')) {
    for (const attribute of element.attributes) {
      if (attribute.name.startsWith('data-v-') && attribute.name.length > 7) {
        vueScoped = true;
        break;
      }
    }
    if (vueScoped) break;
  }
  if (vueScoped) add('Vue.js');
  if (has('[ng-version]')) add('Angular');
  if (has('[data-svelte-h]')) add('Svelte');
  if (window.jQuery) add('jQuery');
  if (window.Livewire || has('script[src*="/livewire/"]')) add('Livewire');
  if (has('script[src*="/@vite/client"]')) add('Vite');

  const generator = document.querySelector('meta[name="generator"]');
  if (generator) add((generator.getAttribute('content') || '').trim());
  return tech;
}
"""

_LINKS_JS = r"""
elements => elements.map(anchor => ({
  href: anchor.href,
  text: (anchor.innerText || anchor.textContent || '').trim(),
  download: anchor.hasAttribute('download')
}))
"""


def _origin(url: str):
    try:
        parsed = urlparse(url)
    except ValueError:
        return None
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    if scheme not in {"http", "https"} or not host:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    if port is None:
        port = 443 if scheme == "https" else 80
    return scheme, host, port


def _strip_fragment(url: str) -> str:
    try:
        return urlparse(url)._replace(fragment="").geturl()
    except ValueError:
        return url


def _page_key(url: str):
    origin = _origin(url)
    if origin is None:
        return None
    try:
        path = urlparse(url).path or "/"
    except ValueError:
        path = "/"
    path = path.rstrip("/") or "/"
    return origin + (path,)


def _url_path(url: str) -> str:
    try:
        return urlparse(url).path or "/"
    except ValueError:
        return url


def _short_error(exc: BaseException) -> str:
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(exc))
    text = re.sub(r"\s+", " ", text).strip()
    return (text or exc.__class__.__name__)[:220]


def _clean_page_label(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def _title_without_site_suffix(title: str, host: str = "") -> str:
    title = _clean_page_label(title)
    if not title:
        return ""
    parts = [
        part.strip()
        for part in re.split(r"\s+[|•·]\s+|\s+[—–]\s+|\s+-\s+|\s+::\s+", title)
        if part.strip()
    ]
    if len(parts) < 2:
        return title
    host_tokens = {
        token
        for token in re.split(r"[.\-_\s]+", (host or "").lower())
        if len(token) >= 3 and not token.isdigit()
    }
    last = parts[-1].lower()
    first = parts[0].lower()
    if any(token in last for token in host_tokens):
        return " - ".join(parts[:-1])
    if any(token in first for token in host_tokens):
        return " - ".join(parts[1:])
    return parts[0]


def _site_name(page_title: str, heading: str) -> str:
    """"Dashboard - Angkor POS" + heading "Dashboard" -> "Angkor POS"."""
    parts = [p.strip() for p in re.split(r"\s+[|•·—–:-]+\s+", _clean_page_label(page_title)) if p.strip()]
    others = [p for p in parts if p.lower() != heading.lower()]
    return (others[-1] if len(parts) > 1 and others else " - ".join(parts)) or heading


def _clean_page_text(text: str) -> str:
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00a0", " ")
    output: List[str] = []
    seen = set()
    blank_pending = False
    for raw in text.split("\n"):
        line = re.sub(r"[ \t\u200b\u200c\u200d\ufeff]+", " ", raw).strip()
        if not line:
            blank_pending = True
            continue
        if line in seen:
            continue
        seen.add(line)
        if output and blank_pending:
            output.append("")
        output.append(line)
        blank_pending = False
    return "\n".join(output).strip()


def _unique_strings(values, limit: int, max_length: Optional[int] = None) -> List[str]:
    result: List[str] = []
    seen = set()
    if not isinstance(values, list):
        return result
    for value in values:
        if not isinstance(value, str):
            continue
        cleaned = _clean_page_label(value)
        if not cleaned:
            continue
        if max_length is not None and len(cleaned) >= max_length:
            continue
        key = cleaned.lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(cleaned)
        if len(result) >= limit:
            break
    return result


def _settle_page(page) -> None:
    try:
        page.wait_for_load_state("networkidle", timeout=_NETWORKIDLE_TIMEOUT_MS)
    except Exception as exc:
        is_timeout = exc.__class__.__name__.lower().endswith("timeout") or (
            "timeout" in str(exc).lower()
        )
        if not is_timeout:
            raise
    page.wait_for_timeout(_SETTLE_DELAY_MS)


def _should_skip_link(href: str, text: str, has_download: bool, start_origin) -> bool:
    if has_download:
        return True
    if _origin(href) != start_origin:
        return True
    try:
        parsed = urlparse(href)
    except ValueError:
        return True
    haystack = " ".join((parsed.path.lower(), (text or "").lower(), parsed.query.lower()))
    if any(word in haystack for word in _FORBIDDEN_LINK_WORDS):
        return True
    suffix = Path(parsed.path).suffix.lower()
    if suffix and suffix not in _PAGE_EXTENSIONS:
        return True
    return False


# ---------------------------------------------------------------------------
# URL extraction
# ---------------------------------------------------------------------------


def extract_from_url(
    url: str,
    output_dir: str,
    max_pages: int = 15,
    interactive_login: bool = False,
    wait_for_login_fn=None,
    auth_state_path: Optional[str] = None,
    *,
    progress_cb: Optional[ProgressCb] = None,
    cancel_cb: Optional[CancelCb] = None,
) -> ExtractedProjectData:
    """Load a local or public URL with Playwright (GET navigation only)."""
    from playwright.sync_api import sync_playwright

    url = (url or "").strip()
    if not url:
        raise ValueError("A URL is required.")
    parsed = urlparse(url)
    if not parsed.scheme:
        url = "http://" + url
        parsed = urlparse(url)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"Only http(s) URLs are supported: {url}")
    start_origin = _origin(url)
    if start_origin is None:
        raise ValueError(f"Only http(s) URLs are supported: {url}")
    try:
        max_pages = max(1, int(max_pages))
    except (TypeError, ValueError):
        max_pages = 15

    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    _check_cancel(cancel_cb)
    _emit(progress_cb, 2, f"🌐 កំពុងបើក {url}")

    screenshots: List[str] = []
    sections: List[ExtractedSection] = []
    features: List[str] = []
    feature_keys = set()
    warnings: List[str] = []
    captured_keys = set()
    queued_keys = set()
    pending: List[Tuple[str, str]] = []
    attempted = 0
    queue_index = 0
    last_progress = 2
    host = parsed.hostname or ""
    first_title = ""

    tech_stack: List[str] = ["Web Application", parsed.scheme.upper()]
    tech_seen = {item.lower() for item in tech_stack}

    def add_tech(label: str) -> None:
        label = _clean_page_label(label)
        if label and label.lower() not in tech_seen:
            tech_seen.add(label.lower())
            tech_stack.append(label)

    def add_feature(label: str) -> None:
        cleaned = _clean_page_label(label)
        key = cleaned.lower()
        if cleaned and key not in feature_keys and len(features) < 10:
            feature_keys.add(key)
            features.append(cleaned)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=not interactive_login)
        try:
            context_kwargs = {"viewport": {"width": 1280, "height": 720}}
            if auth_state_path and not interactive_login and Path(auth_state_path).is_file():
                context_kwargs["storage_state"] = str(auth_state_path)

            context = browser.new_context(**context_kwargs)
            page = context.new_page()

            _check_cancel(cancel_cb)
            try:
                response = page.goto(
                    url,
                    wait_until="domcontentloaded",
                    timeout=_FIRST_PAGE_TIMEOUT_MS,
                )
            except Exception as exc:
                raise RuntimeError(
                    f"Could not open {url}: {_short_error(exc)}"
                ) from exc
            if response is not None and response.status >= 400:
                raise RuntimeError(
                    f"Could not open {url}: HTTP {response.status}."
                )

            if interactive_login:
                _emit(progress_cb, 10, "🔐 កំពុងរង់ចាំ Login...")
                try:
                    _settle_page(page)
                except Exception as exc:
                    raise RuntimeError(
                        f"Could not load {url}: {_short_error(exc)}"
                    ) from exc
                if _origin(_strip_fragment(page.url)) != start_origin:
                    raise RuntimeError(
                        f"Could not capture {url}: it redirected to a different site."
                    )
                try:
                    if wait_for_login_fn is not None:
                        wait_for_login_fn()
                    else:
                        page.wait_for_timeout(45000)
                except Exception as exc:
                    if page.is_closed():
                        raise RuntimeError(
                            "The browser page was closed before login finished. "
                            "Keep the browser window open until login is complete."
                        ) from exc
                    raise RuntimeError(
                        f"Login did not complete: {_short_error(exc)}"
                    ) from exc
                if page.is_closed():
                    raise RuntimeError(
                        "The browser page was closed before login finished. "
                        "Keep the browser window open until login is complete."
                    )
                if auth_state_path:
                    try:
                        state_file = Path(auth_state_path)
                        state_file.parent.mkdir(parents=True, exist_ok=True)
                        context.storage_state(path=str(state_file))
                    except Exception as exc:
                        warnings.append(
                            f"Could not save the login session: {_short_error(exc)}"
                        )

            _check_cancel(cancel_cb)

            def capture(
                target_url: str,
                nav_label: str = "",
                first: bool = False,
                navigate: bool = True,
            ) -> bool:
                nonlocal attempted, last_progress, first_title
                attempted += 1
                _check_cancel(cancel_cb)

                current_response = None
                if navigate:
                    try:
                        current_response = page.goto(
                            target_url,
                            wait_until="domcontentloaded",
                            timeout=(
                                _FIRST_PAGE_TIMEOUT_MS
                                if first
                                else _OTHER_PAGE_TIMEOUT_MS
                            ),
                        )
                    except Exception as exc:
                        reason = _short_error(exc)
                        if first:
                            raise RuntimeError(
                                f"Could not open {target_url}: {reason}"
                            ) from exc
                        warnings.append(
                            f"Skipped page {_url_path(target_url)}: {reason}"
                        )
                        return False

                try:
                    _settle_page(page)
                except Exception as exc:
                    reason = _short_error(exc)
                    if first:
                        raise RuntimeError(
                            f"Could not read {target_url}: {reason}"
                        ) from exc
                    warnings.append(
                        f"Skipped page {_url_path(target_url)}: {reason}"
                    )
                    return False

                if page.is_closed():
                    reason = "the browser page was closed"
                    if first:
                        raise RuntimeError(f"Could not read {target_url}: {reason}.")
                    warnings.append(
                        f"Skipped page {_url_path(target_url)}: {reason}."
                    )
                    return False

                final_url = _strip_fragment(page.url)
                if _origin(final_url) != start_origin:
                    reason = f"redirected to a different site ({final_url})"
                    if first:
                        raise RuntimeError(
                            f"Could not capture {target_url}: it {reason}."
                        )
                    warnings.append(
                        f"Skipped page {_url_path(target_url)}: {reason}."
                    )
                    return False

                if current_response is not None and current_response.status >= 400:
                    reason = f"HTTP {current_response.status}"
                    if first:
                        raise RuntimeError(
                            f"Could not open {target_url}: {reason}."
                        )
                    warnings.append(
                        f"Skipped page {_url_path(target_url)}: {reason}."
                    )
                    return False

                key = _page_key(final_url)
                if key is None or key in captured_keys:
                    return False

                try:
                    page_data = page.evaluate(_PAGE_DATA_JS) or {}
                    page_text = _clean_page_text(
                        page.evaluate(_PAGE_TEXT_JS) or ""
                    )[:4000]
                    page_title = page.title() or ""
                    page_tech_values = page.evaluate(_TECH_JS) or []
                except Exception as exc:
                    reason = _short_error(exc)
                    if first:
                        raise RuntimeError(
                            f"Could not read {target_url}: {reason}"
                        ) from exc
                    warnings.append(
                        f"Skipped page {_url_path(target_url)}: {reason}"
                    )
                    return False

                if not isinstance(page_data, dict):
                    page_data = {}
                headings = _unique_strings(
                    page_data.get("headings"), 12, max_length=200
                )
                h1 = _clean_page_label(str(page_data.get("h1") or ""))[:120]
                actions = _unique_strings(
                    page_data.get("actions"), 25, max_length=40
                )
                fields = _unique_strings(page_data.get("fields"), 25)

                cleaned_title = _title_without_site_suffix(page_title, host)
                if h1:
                    section_title = h1
                elif cleaned_title and cleaned_title.lower() != host.lower():
                    section_title = cleaned_title
                elif nav_label:
                    section_title = _clean_inline(nav_label)
                else:
                    section_title = cleaned_title
                if not section_title:
                    section_title = _url_path(final_url)
                section_title = section_title[:120] or "Page"

                screenshot_path: Optional[str] = None
                index_value = len(sections) + 1
                filename = (
                    "screen_1_home.png"
                    if index_value == 1
                    else f"screen_{index_value}.png"
                )
                try:
                    page.screenshot(
                        path=str(out_path / filename), full_page=False
                    )
                    screenshot_path = str(out_path / filename)
                    screenshots.append(screenshot_path)
                except Exception as exc:
                    warnings.append(
                        f"Screenshot failed for {_url_path(final_url)}: "
                        f"{_short_error(exc)}"
                    )

                sections.append(
                    ExtractedSection(
                        title=section_title,
                        content=page_text,
                        screenshot_path=screenshot_path,
                        source=final_url,
                        headings=headings,
                        actions=actions,
                        fields=fields,
                    )
                )
                captured_keys.add(key)
                if first:
                    first_title = page_title

                for heading in headings:
                    add_feature(heading)

                for label in _unique_strings(page_tech_values, 20):
                    add_tech(label)
                try:
                    cookie_names = {
                        str(cookie.get("name", "")).lower()
                        for cookie in context.cookies()
                        if isinstance(cookie, dict)
                    }
                except Exception:
                    cookie_names = set()
                if "laravel_session" in cookie_names:
                    add_tech("Laravel (PHP)")
                if "phpsessid" in cookie_names:
                    add_tech("PHP")

                if not interactive_login and page_data.get("passwordVisible"):
                    if _LOGIN_WARNING not in warnings:
                        warnings.append(_LOGIN_WARNING)

                try:
                    raw_links = page.eval_on_selector_all("a[href]", _LINKS_JS)
                except Exception:
                    raw_links = []
                for item in raw_links:
                    if not isinstance(item, dict):
                        continue
                    href = item.get("href")
                    if not isinstance(href, str) or not href:
                        continue
                    text = str(item.get("text") or "")
                    if _should_skip_link(
                        href, text, bool(item.get("download")), start_origin
                    ):
                        continue
                    href = _strip_fragment(href)
                    link_key = _page_key(href)
                    if (
                        link_key is None
                        or link_key in captured_keys
                        or link_key in queued_keys
                    ):
                        continue
                    queued_keys.add(link_key)
                    pending.append((href, text))

                pct = min(92, 20 + int(70 * len(sections) / max_pages))
                if pct > last_progress:
                    last_progress = pct
                    _emit(
                        progress_cb,
                        pct,
                        f"📸 បានថត {len(sections)} ទំព័រ៖ {section_title}",
                    )
                return True

            capture(url, "", first=True, navigate=False)
            if not sections:
                raise RuntimeError(f"Could not capture any readable page from {url}.")

            max_attempts = max(50, max_pages * 6)
            while (
                len(sections) < max_pages
                and queue_index < len(pending)
                and attempted < max_attempts
            ):
                _check_cancel(cancel_cb)
                target_url, nav_label = pending[queue_index]
                queue_index += 1
                capture(target_url, nav_label, first=False, navigate=True)

            truncated = queue_index < len(pending)
        finally:
            try:
                browser.close()
            except Exception:
                pass

    title_value = _site_name(first_title, sections[0].title) or parsed.netloc or url
    summary = (
        _summarize_text(sections[0].content, 350)
        if sections and sections[0].content
        else f"Web application at {url}"
    )
    _emit(progress_cb, 100, "✅ វិភាគរួចរាល់")
    return ExtractedProjectData(
        source_type="url",
        source_value=url,
        title=title_value,
        summary=summary,
        tech_stack=tech_stack[:20],
        key_files=[],
        features=features[:10],
        sections=sections,
        screenshots=screenshots,
        raw_stats={
            "pages_captured": len(sections),
            "pages_attempted": attempted,
            "max_pages": max_pages,
            "truncated": bool(truncated),
        },
        warnings=warnings,
    )
