"""Plain-assert tests for extractors.py. Run with: python test_extractors.py"""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse

from extractors import (
    ExtractionCancelled,
    extract_from_directory,
    extract_from_url,
)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build_project(root: Path) -> None:
    write(
        root / "README.md",
        """# Demo Workspace

ROOT_README_MARKER A **test** project with [documentation](https://example.com),
![logo](logo.png), <span>HTML text</span>, and a table.

[![Build status](https://example.com/badge.svg)](https://ci.example.com)

| Name | Value |
| --- | --- |
| Alpha | Beta |

```bash
# This is code, not a heading
echo hello
```

## Features

- **Create** projects
- Export reports
- Manage team members

## Tiny

ok

## Usage

Run the application after installation. This paragraph is long enough to stay as its own section.

## Notes

Final notes for the demo workspace and its users.
""",
    )
    write(
        root / "docs" / "README.md",
        "# Nested Readme\n\nNESTED_README_MARKER should never be selected.\n",
    )

    # Secret files and their marker values must never appear in the result.
    write(root / ".env", "DB_PASSWORD=SUPER_SECRET_ENV_VALUE_123\n")
    write(root / ".env.local", "TOKEN=SUPER_SECRET_LOCAL_VALUE_123\n")
    write(root / "config" / "client_secret.json", '{"secret": "SUPER_SECRET_JSON_VALUE_123"}\n')
    write(root / "config" / "credentials.json", '{"password": "SUPER_CREDENTIALS_VALUE_123"}\n')
    write(root / "deploy.key", "SUPER_KEY_VALUE_123\n")
    write(root / "id_rsa", "SUPER_RSA_VALUE_123\n")
    write(root / "auth_state.json", '{"cookies": "SUPER_AUTH_STATE_VALUE_123"}\n')

    write(
        root / "package.json",
        """{
  "name": "demo-workspace",
  "description": "Demo project for tests",
  "dependencies": {"express": "^4.19.0", "react": "^18.2.0"}
}
""",
    )
    write(root / "requirements.txt", "fastapi==0.110.0\nuvicorn>=0.29\n")
    write(
        root / "pyproject.toml",
        """[project]
name = "demo-workspace"
dependencies = [
  "django>=5.0",
]
""",
    )
    write(
        root / "composer.json",
        '{"require": {"laravel/framework": "^11.0", "php": "^8.2"}}\n',
    )
    write(
        root / "pubspec.yaml",
        """name: demo_flutter
dependencies:
  flutter:
    sdk: flutter
""",
    )
    write(root / "Dockerfile", "FROM python:3.12-slim\nWORKDIR /app\n")

    write(
        root / "app" / "main.py",
        '''from fastapi import FastAPI

app = FastAPI()


@app.get("/api/v1/users")
def list_users():
    return []


@app.post("/api/v1/users")
def create_user():
    return {}


@app.route("/api/v1/products/<int:product_id>", methods=["PUT"])
def update_product(product_id):
    return {}
''',
    )
    write(
        root / "routes" / "web.php",
        """<?php
use Illuminate\\Support\\Facades\\Route;

Route::get('/api/v1/orders', [OrderController::class, 'index']);
Route::post('/api/orders', [OrderController::class, 'store']);
Route::resource('/api/v1/invoices', InvoiceController::class);
""",
    )
    write(
        root / "server.js",
        """const express = require('express');
const app = express();
const router = express.Router();

router.get('/api/v1/customers', (req, res) => res.json([]));
app.delete('/api/v1/customers/:id', (req, res) => res.json({}));
""",
    )
    write(
        root / "index.html",
        '<html><body><a href="/not-a-route">Not a route</a></body></html>\n',
    )

    write(
        root / "vendor" / "ignored.py",
        '@app.get("/vendor-route")\ndef ignored():\n    return None\n',
    )
    write(
        root / "node_modules" / "ignored.js",
        "app.get('/node-route', () => {});\n",
    )
    write(
        root / "storage" / "ignored.py",
        '@app.get("/storage-route")\ndef ignored():\n    return None\n',
    )


def test_directory_extraction() -> None:
    with TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        build_project(root)

        progress = []
        data = extract_from_directory(
            str(root), progress_cb=lambda pct, msg: progress.append((pct, msg))
        )

        assert data.source_type == "directory"
        assert data.title == "demo-workspace"
        assert data.summary == "Demo project for tests"

        tech = set(data.tech_stack)
        for expected in ("Laravel", "React", "Express", "FastAPI", "Django", "Flutter", "Docker"):
            assert expected in tech, f"missing tech: {expected} (got {data.tech_stack})"
        assert "Next.js" not in tech
        assert "Vue.js" not in tech

        readme_sections = [section for section in data.sections if section.kind == "readme"]
        assert readme_sections
        assert len(readme_sections) <= 12
        assert all(Path(section.source).name == "README.md" for section in readme_sections)
        assert any(section.title == "Demo Workspace" for section in readme_sections)
        assert not any("This is code, not a heading" in section.title for section in readme_sections)
        assert not any(section.title == "Tiny" for section in readme_sections)
        assert any("ok" in section.content for section in readme_sections)
        assert not any("NESTED_README_MARKER" in section.content for section in readme_sections)

        readme_text = "\n".join(section.content for section in readme_sections)
        for marker in ("ROOT_README_MARKER", "Create projects", "Export reports"):
            assert marker in readme_text
        for markdown in ("![", "](", "<span>", "**", "|"):
            assert markdown not in readme_text, f"markdown not cleaned: {markdown}"
        assert "Name Value" in readme_text
        assert "Create projects" in data.features

        route_text = "\n".join(
            section.content for section in data.sections if section.kind == "routes"
        )
        for needle in (
            "GET /api/v1/users",
            "POST /api/v1/users",
            "PUT /api/v1/products/<int:product_id>",
            "GET /api/v1/orders",
            "POST /api/orders",
            "RESOURCE /api/v1/invoices",
            "GET /api/v1/customers",
            "DELETE /api/v1/customers/:id",
        ):
            assert needle in route_text, f"missing route: {needle}"
        assert "/vendor-route" not in route_text
        assert "/node-route" not in route_text
        assert "/storage-route" not in route_text
        assert "/not-a-route" not in route_text

        # 12 visible files: seven secret files and three ignored directories
        # are never read, listed or counted.
        assert data.raw_stats["total_files_scanned"] == 12
        assert len(data.key_files) == 12
        assert data.raw_stats["routes_found"] >= 8
        assert data.raw_stats["truncated"] is False
        assert data.raw_stats["extensions"].get(".py", 0) >= 1

        dumped = repr(data)
        for marker in (
            "SUPER_SECRET_ENV_VALUE_123",
            "SUPER_SECRET_LOCAL_VALUE_123",
            "SUPER_SECRET_JSON_VALUE_123",
            "SUPER_CREDENTIALS_VALUE_123",
            "SUPER_KEY_VALUE_123",
            "SUPER_RSA_VALUE_123",
            "SUPER_AUTH_STATE_VALUE_123",
        ):
            assert marker not in dumped
        for secret_name in (".env", ".env.local", "client_secret.json", "credentials.json", "deploy.key", "id_rsa", "auth_state.json"):
            assert not any(secret_name in path for path in data.key_files)

        assert progress
        assert progress[-1][0] == 100
        assert all(a[0] <= b[0] for a, b in zip(progress, progress[1:]))

        try:
            extract_from_directory(str(root), cancel_cb=lambda: True)
        except ExtractionCancelled:
            pass
        else:
            raise AssertionError("expected ExtractionCancelled")


def test_file_limit() -> None:
    with TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        for index in range(20):
            write(root / f"file_{index:02d}.py", "# ordinary file\n")
        write(
            root / "zzz.py",
            '@app.get("/should-not-exist")\ndef handler():\n    return None\n',
        )
        write(root / ".env", "DB_PASSWORD=SHOULD_NOT_BE_READ\n")

        data = extract_from_directory(str(root), max_files=5)
        assert data.raw_stats["total_files_scanned"] == 5
        assert data.raw_stats["truncated"] is True
        assert len(data.key_files) == 5
        assert "should-not-exist" not in repr(data)
        assert any("file limit" in warning.lower() for warning in data.warnings)


def test_laravel_groups() -> None:
    from extractors import _laravel_routes

    found = _laravel_routes("""<?php
// Route::get('/off', 'X'); don't count this
Route::middleware(['auth'])->group(function () {
    Route::resource('products', ProductController::class);
    Route::resource('sells', SellController::class)->except(['show']);
    Route::get('contacts/{id}', function () { return 1; });
    Route::prefix('account')->group(function () {
        Route::get('/trial-balance', [A::class, 'x']);
    });
    Route::middleware('web')->prefix(config('x.prefix', 'loans'))->group(function () {
        Route::get('/', [A::class, 'x']);
    });
    Route::post('/after', [A::class, 'x']);
});
""")
    assert found == [
        ("RESOURCE", "/products"), ("PAGES", "/sells"), ("GET", "/contacts/{id}"),
        ("GET", "/account/trial-balance"), ("GET", "/loans"), ("POST", "/after"),
    ], found


def test_frameworks_need_real_dependencies() -> None:
    with TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        write(
            root / "README.md",
            "# Notes\n\nThis text mentions React, Laravel, FastAPI and Flutter, "
            "but there is no dependency manifest in this folder.\n",
        )
        data = extract_from_directory(str(root))
        lowered = {item.lower() for item in data.tech_stack}
        for label in ("react", "laravel", "fastapi", "flutter"):
            assert label not in lowered, f"guessed framework: {label}"


def _html(title: str, body: str) -> bytes:
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{title}</title></head><body>{body}</body></html>"
    ).encode("utf-8")


def _make_handler(requests, pages, redirects):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            parsed = urlparse(self.path)
            if parsed.path in redirects:
                self.send_response(302)
                self.send_header("Location", redirects[parsed.path])
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            body = pages.get(parsed.path)
            if body is None:
                body = _html("Not Found", "<main><h1>Not Found</h1></main>")
                self.send_response(404)
            else:
                self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return Handler


def _start_server(requests, pages, redirects):
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), _make_handler(requests, pages, redirects)
    )
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread, server.server_address[1]


def test_url_extraction() -> None:
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        print(f"SKIP URL test: Playwright is not installed ({exc})")
        return

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            browser.close()
    except Exception as exc:
        print(f"SKIP URL test: Chromium is not available ({exc})")
        return

    offsite_requests = []
    offsite_server, offsite_thread, offsite_port = _start_server(
        offsite_requests,
        {
            "/offsite": _html(
                "Offsite",
                "<main><h1>OFFSITE PAGE</h1><p>"
                + ("This off-site page must never become a section. " * 4)
                + "</p></main>",
            )
        },
        {},
    )

    main_requests = []
    index_body = """
<header>HEADER NOISE</header>
<nav>
  <a href="/logout">Logout</a>
  <a href="/page?x=1">Page One</a>
  <a href="/page?x=2">Page Two</a>
  <a href="/about">About</a>
  <a href="/redirect-offsite">Offsite</a>
  <a href="/file.pdf">PDF</a>
  <a href="/print-page">Print</a>
  <a href="/download-attr" download>Download</a>
</nav>
<main>
  <h1>Welcome</h1>
  <p>This is the main content of the test site and it is deliberately longer
     than eighty characters so that the main-element branch is used.</p>
  <form>
    <label for="username">Username</label>
    <input id="username" name="username" value="private-value-USER">
    <label for="password">Password</label>
    <input id="password" name="password" type="password" value="private-value-PASSWORD">
    <button type="button">Sign in</button>
    <button type="button" style="display:none">Hidden Action</button>
  </form>
</main>
<footer>FOOTER NOISE</footer>
"""
    main_server, main_thread, main_port = _start_server(
        main_requests,
        {
            "/": _html("Welcome | TestSite", index_body),
            "/page": _html(
                "Page One | TestSite",
                """<main>
<h1>Page One</h1>
<p>Repeated line for dedupe.</p>
<p>Repeated line for dedupe.</p>
<p>Unique page content that is long enough to keep this page.</p>
</main>""",
            ),
            "/about": _html(
                "About | TestSite",
                "<main><h1>About</h1><p>About page content that is long enough to be captured.</p></main>",
            ),
            "/logout": _html("Logout", "<main><h1>LOGOUT PAGE WAS VISITED</h1></main>"),
            "/print-page": _html("Print", "<main><h1>PRINT PAGE WAS VISITED</h1></main>"),
            "/download-attr": _html(
                "Download", "<main><h1>DOWNLOAD PAGE WAS VISITED</h1></main>"
            ),
            "/file.pdf": b"%PDF-1.4 fake pdf",
        },
        {
            "/redirect-offsite": f"http://127.0.0.1:{offsite_port}/offsite",
        },
    )

    try:
        with TemporaryDirectory() as output_dir:
            progress = []
            data = extract_from_url(
                f"http://127.0.0.1:{main_port}/",
                output_dir,
                max_pages=6,
                progress_cb=lambda pct, msg: progress.append((pct, msg)),
            )

            assert data.source_type == "url"
            assert len(data.sections) >= 3
            assert data.sections[0].title == "Welcome"
            assert data.raw_stats["pages_captured"] == len(data.sections)
            assert data.raw_stats["max_pages"] == 6
            assert len(data.screenshots) == len(data.sections)
            assert data.screenshots and all(Path(path).is_file() for path in data.screenshots)

            assert any("interactive login" in warning.lower() for warning in data.warnings)
            assert any(
                any("\u1780" <= char <= "\u17ff" for char in warning)
                for warning in data.warnings
            )

            first = data.sections[0]
            assert "Username" in first.fields
            assert "Password" in first.fields
            assert "Sign in" in first.actions
            assert "Hidden Action" not in first.actions
            assert "private-value-USER" not in repr(data)
            assert "private-value-PASSWORD" not in repr(data)
            assert "HEADER NOISE" not in first.content
            assert "FOOTER NOISE" not in first.content
            assert "deliberately longer" in first.content

            paths = [urlparse(section.source).path for section in data.sections]
            assert paths.count("/page") == 1
            assert "/about" in paths

            page_section = next(section for section in data.sections if section.source.endswith("/page?x=1"))
            assert page_section.content.count("Repeated line for dedupe.") == 1

            assert "/logout" not in main_requests
            assert "/print-page" not in main_requests
            assert "/download-attr" not in main_requests
            assert "/file.pdf" not in main_requests
            assert "/page?x=2" not in main_requests
            assert "/page?x=1" in main_requests

            section_text = "\n".join(
                section.title + "\n" + section.content for section in data.sections
            )
            assert "OFFSITE PAGE" not in section_text
            assert any(
                "redirected to a different site" in warning.lower()
                and "/redirect-offsite" in warning
                for warning in data.warnings
            )
            assert "React" not in data.tech_stack
            assert "Web Application" in data.tech_stack

            assert progress
            assert progress[-1][0] == 100
            assert all(a[0] <= b[0] for a, b in zip(progress, progress[1:]))
    finally:
        for server in (main_server, offsite_server):
            server.shutdown()
            server.server_close()


def main() -> None:
    test_directory_extraction()
    test_file_limit()
    test_laravel_groups()
    test_frameworks_need_real_dependencies()
    test_url_extraction()
    print("All extractor tests passed.")


if __name__ == "__main__":
    main()
