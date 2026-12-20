"""Capture readable website sections as video frames."""

import ipaddress
import json
import os
import re
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile
from time import monotonic
from urllib.parse import parse_qsl, unquote, urljoin, urlsplit
from uuid import uuid4


class WebsiteError(ValueError):
    pass


class Cancelled(Exception):
    pass


_BAD_URL = "តំណគេហទំព័រមិនត្រឹមត្រូវ។ (Invalid HTTP or HTTPS URL)"
_TIMEOUT = "គេហទំព័រចំណាយពេលយូរពេកក្នុងការផ្ទុក។ (Page timed out)"
_NON_HTML = "តំណនេះមិនមែនជាទំព័រ HTML ទេ។ (Not an HTML page)"
_NO_TEXT = "រកមិនឃើញអត្ថបទដែលអាចអានបាននៅលើទំព័រ។ (No readable text)"
_BOT = "គេហទំព័ររារាំងការចូលដោយស្វ័យប្រវត្តិ។ (Bot verification page)"


def normalize_url(raw: str) -> str:
    value = raw.strip()
    if not value or re.search(r"[\s\x00-\x1f\x7f\\]", value):
        raise WebsiteError(_BAD_URL)
    explicit = bool(re.match(r"^[a-z][a-z\d+.-]*://", value, re.I))
    try:
        parsed = urlsplit(value if explicit or value.startswith("//") else "//" + value)
        host = parsed.hostname
        parsed.port
        if (not host or parsed.username is not None or "%" in host or
                (explicit and parsed.scheme not in {"http", "https"})):
            raise ValueError
        if "[" in parsed.netloc and not re.fullmatch(r"\[[^\]]+\](?::\d+)?", parsed.netloc):
            raise ValueError
        if parsed.netloc.endswith(":"):
            raise ValueError
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
            labels = host.removesuffix(".").encode("idna").decode("ascii").split(".")
            if not all(re.fullmatch(r"(?!-)[a-z0-9-]{1,63}(?<!-)", label, re.I)
                       for label in labels) or labels[-1].isdigit():
                raise ValueError
        if not explicit:
            local = host.removesuffix(".") == "localhost" or host.removesuffix(".").endswith(".localhost")
            private = address is not None and (address.is_private or address.is_loopback)
            parsed = parsed._replace(scheme="http" if local or private else "https")
        return parsed.geturl()
    except ValueError as exc:
        raise WebsiteError(_BAD_URL) from exc


def _origin(url):
    parsed = urlsplit(url)
    port = parsed.port if parsed.port is not None else (443 if parsed.scheme == "https" else 80)
    return parsed.scheme, parsed.hostname, port


def _page_key(url):
    return _origin(url), urlsplit(url).path.rstrip("/"), urlsplit(url).query


_PAGE_SUFFIXES = {"", ".html", ".htm", ".shtml", ".xhtml", ".php", ".asp", ".aspx",
                  ".jsp", ".cgi", ".do", ".action"}
_UNSAFE_LINK = re.compile(
    r"\b(?:log\W*(?:in|out)|sign\W*(?:in|out|up)|delete|destroy|remove|"
    r"cart|basket|checkout|download|export|reset|unsubscribe|register)\b|លុប|ចាកចេញ|ចូលគណនី", re.I
)


def _links(items, final_url):
    seen = {_page_key(final_url)}
    targets = []
    for item in sorted(items, key=lambda item: not item["nav"]):
        try:
            if not item["url"].startswith(("http://", "https://")) or item["download"]:
                continue
            parsed = urlsplit(normalize_url(item["url"]))
            if _origin(parsed.geturl()) != _origin(final_url):
                continue
            path = unquote(parsed.path)
            words = unquote(f"{parsed.path} {parsed.query} {item['text']}").replace("_", " ")
            if PurePosixPath(path).suffix.lower() not in _PAGE_SUFFIXES or _UNSAFE_LINK.search(words):
                continue
            target = parsed._replace(fragment="").geturl()
            key = _page_key(target)
            if key not in seen:
                seen.add(key)
                targets.append(target)
        except ValueError:
            continue
    return targets


_VIEWPORTS = [(1280, 720), (540, 960), (900, 900), (864, 1080)]
_NOISE = ('nav, footer, aside, menu, form, button, iframe, script, style, noscript, template, '
          '[role="navigation"], [role="menu"], [role="button"], [aria-hidden="true"], figcaption, [role="note"], '
          'sup.reference, .mw-editsection, .mw-jump-link, .mw-redirectedfrom, #siteSub, #contentSub, #coordinates, '
          '.infobox, .navbox, .metadata, .toc, #siteNotice, .siteNotice, #centralNotice')
_CLUTTER = r"(?:^|[\s_-])(?:cookies?|consent|onetrust|cookielaw|cookiebot|share|sharing|social|related|ads?|advert\w*|comments?|disqus|chat|chatbot|livechat|intercom|crisp|zendesk|tawk|menu|sidebar)(?:$|[\s_-])"
_CSS = """
*, *::before, *::after {
  animation: none !important; transition: none !important;
  scroll-behavior: auto !important; scroll-snap-type: none !important;
}
.collapsible-block { display: block !important; content-visibility: visible !important; }
[data-website-capture-hidden] { display: none !important; }
"""
_INSPECT = r"""
() => {
    const meta = name => document.querySelector(`meta[${name}]`)?.content || '';
    return {
        title: document.title,
        description: meta('name="description"') || meta('property="og:description"'),
        site: meta('property="og:site_name"'),
        lang: document.documentElement.lang,
        bot: !!document.querySelector('#challenge-form, #cf-challenge-running, #px-captcha') ||
            /^(just a moment|attention required|verify (you are|that you are) human|checking your browser|robot check)\b/i.test(document.title.trim()) ||
            /^(verify (you are|that you are) human|checking your browser|enable javascript and cookies to continue)\b/i.test(document.body?.innerText.trim().slice(0, 200) || ''),
        links: [...document.querySelectorAll('a[href]')].slice(0, 3000).map(link => ({
            url: link.href, text: link.textContent.trim().slice(0, 200),
            nav: !!link.closest('nav, [role="navigation"], header') && !link.closest('footer, aside'),
            download: link.hasAttribute('download')
        }))
    };
}
"""
_HIDE = r"""
() => {
    const overlays = /cookie|consent|onetrust|cookielaw|chatbot|livechat|\bchat\b|intercom|crisp|zendesk|tawk/i;
    // sections that phone layouts fold away (Wikipedia); the site's script folds them after loading
    for (const folded of document.querySelectorAll('[hidden="until-found"]')) folded.removeAttribute('hidden');
    const all = document.body?.innerText.length || 1;
    const everything = [];
    const collect = root => { for (const element of root.querySelectorAll('*')) {
        everything.push(element);
        if (element.shadowRoot) collect(element.shadowRoot);  // banners are often web components
    } };
    if (document.body) collect(document.body);
    for (const element of everything) {
        // web apps often put the whole page in one fixed box
        if (element.querySelector('main, article') || (element.innerText || '').length > all / 2) continue;
        const {position} = getComputedStyle(element);
        const label = `${element.id} ${element.getAttribute('class') || ''} ${element.getAttribute('aria-label') || ''}`;
        if (position === 'fixed' || position === 'sticky' || overlays.test(label)) {
            element.setAttribute('data-website-capture-hidden', '');
            element.style.setProperty('display', 'none', 'important');
        }
    }
}
"""
_EXTRACT = r"""
({noise, clutter}) => {
    const pattern = new RegExp(clutter, 'i');
    const clean = value => value.replace(/\s+/g, ' ').trim();
    const excluded = element => {
        const style = getComputedStyle(element);
        return element.matches(noise) || element.hidden || style.display === 'none' ||
            style.opacity === '0' || style.contentVisibility === 'hidden' || (
                // a wrapper called "has-sidebar" holds the article, it is not the sidebar
                !element.matches('html, body, main, article') && !element.querySelector('main, article, h1') && pattern.test(
                    `${element.id} ${element.getAttribute('class') || ''} ${element.getAttribute('aria-label') || ''}`
                ));
    };
    const visible = element => getComputedStyle(element).visibility === 'visible';
    const top = element => element.getBoundingClientRect().top + scrollY;
    function read(root, fallback) {
        const events = [];
        let buffer = '', anchor = root;
        const flush = () => {
            if (clean(buffer)) events.push({kind: 'text', text: clean(buffer), y: top(anchor)});
            buffer = '';
        };
        const headingText = element => excluded(element) ? '' : [...element.childNodes].map(node =>
            node.nodeType === Node.TEXT_NODE ? (visible(element) ? node.nodeValue : '') :
                (node instanceof Element ? headingText(node) : '')).join('');
        function walk(element) {
            if (excluded(element) || (fallback && element.matches('header'))) return;
            const style = getComputedStyle(element);
            if (visible(element) && element.matches('h1, h2, h3') && element.getClientRects().length) {
                const text = clean(headingText(element));
                flush();
                if (text) events.push({kind: 'heading', text, y: top(element)});
                return;
            }
            if (element.tagName === 'IMG' && visible(element)) {
                const rect = element.getBoundingClientRect();
                if (element.naturalWidth && rect.width >= innerWidth * .28 && rect.height >= 110) {
                    flush();
                    events.push({kind: 'image', y: rect.top + scrollY, height: rect.height,
                                 area: rect.width * rect.height});
                }
                return;
            }
            const block = !style.display.startsWith('inline') && style.display !== 'contents';
            if (block || element.matches('br')) flush();
            if (visible(element) && element.matches('p')) events.push({kind: 'paragraph', y: top(element)});
            const children = element.matches('details:not([open])')
                ? [...element.children].filter(child => child.matches('summary')).slice(0, 1)
                : element.childNodes;
            for (const node of children) {
                if (node.nodeType === Node.TEXT_NODE && visible(element)) {
                    if (!buffer) anchor = element;
                    buffer += node.nodeValue;
                } else if (node instanceof Element) {
                    walk(node);
                }
            }
            if (block) flush();
        }
        walk(root);
        flush();
        return events;
    }
    const roots = [...document.querySelectorAll('main, [role="main"]'), ...document.querySelectorAll('article')];
    for (const root of roots) {
        let eligible = true;
        for (let node = root; node; node = node.parentElement) {
            if (excluded(node)) { eligible = false; break; }
        }
        if (!eligible) continue;
        const events = read(root, false);
        if (events.some(event => event.text)) return events;
    }
    return document.body ? read(document.body, true) : [];
}
"""


def _clean(text):
    return " ".join(text.split())


def _page_title(title):
    """"Angkor Wat - Wikipedia" -> "Angkor Wat": the site's own name is not read aloud."""
    first = re.split(r"\s+[|\u2013\u2014\u00b7-]\s+", title)[0].strip()
    return first if len(first) >= 4 else title


def _sections(events, title):
    def section(heading, position, is_heading=False):
        return {"title": heading, "y": position, "text": [], "images": [], "heading": is_heading}

    groups = [section(title, 0)]
    has_headings = any(event["kind"] == "heading" for event in events)
    seen = set()
    for event in events:
        current = groups[-1]
        kind = event["kind"]
        if kind == "heading":
            if len(groups) == 1 and not current["text"] and not current["heading"]:
                current.update(title=event["text"], heading=True)
            else:
                groups.append(section(event["text"], event["y"], True))
        elif kind == "paragraph" and not has_headings and current["text"]:
            groups.append(section("", event["y"]))
        elif kind == "image":
            current["images"].append(event)
        elif kind == "text":
            text = event["text"]
            key = text.casefold()
            if key not in seen and key != current["title"].casefold():
                current["text"].append(text)
                seen.add(key)

    def merge(left, right):
        if right["heading"] and right["title"].casefold() not in seen:
            left["text"].append(right["title"])
            seen.add(right["title"].casefold())
        left["text"].extend(right["text"])
        left["images"].extend(right["images"])

    index = 0
    while len(groups) > 1 and index < len(groups):
        if len(" ".join(groups[index]["text"])) >= 60:
            index += 1
        elif index == 0:
            merge(groups[0], groups.pop(1))
        else:
            merge(groups[index - 1], groups.pop(index))
    for group in groups:
        group["text"] = "\n".join(group["text"])[:3000].rstrip()
        group["title"] = group["title"] or group["text"][:85] or title
    return groups if groups[0]["text"] or groups[0]["heading"] else []


def _position(section, viewport_height, maximum, used, top):
    if top:
        return 0
    target = section["y"] - 32
    if section["images"]:
        image = max(section["images"], key=lambda item: item["area"])
        start = min(maximum, max(0, target))
        visible = min(start + viewport_height, image["y"] + image["height"]) - max(start, image["y"])
        if visible < min(image["height"], viewport_height) * .8:
            target = image["y"] - max(24, (viewport_height - image["height"]) / 2)
    target = min(maximum, max(0, round(target)))
    for offset in range(len(used) + 1):
        for candidate in (target + offset, target - offset):
            if 0 <= candidate <= maximum and candidate not in used:
                return candidate
    return target


def _quota(sections, pages):
    return (sections + pages - 1) // pages


def _callbacks(progress, cancelled):
    def check():
        if cancelled and cancelled():
            raise Cancelled()

    def report(fraction, message):
        if progress:
            progress(fraction, message)
        check()

    return check, report


def _playwright():
    try:
        from playwright import sync_api
    except ImportError as exc:
        raise WebsiteError("រកមិនឃើញ Playwright។ (Playwright is not installed)") from exc
    return sync_api


def _launch(playwright, error, *, headless):
    try:
        return playwright.chromium.launch(headless=headless, timeout=15000)
    except error:
        raise WebsiteError("មិនអាចបើក Chromium បានទេ។ (Could not start Chromium)") from None


def _bounded_eval(page, source, timeout, value=None):
    result = page.wait_for_function(f"value => ({{result: ({source})(value)}})", arg=value, timeout=timeout)
    try:
        return result.json_value().get("result")
    finally:
        result.dispose()


def capture(url, out_dir: Path, *, width: int, height: int, max_pages: int = 1,
            max_sections: int = 12, progress=None, cancelled=None) -> dict:
    url = normalize_url(url)
    if min(width, height, max_pages, max_sections) < 1:
        raise WebsiteError("ទំហំ ឬចំនួនមិនត្រឹមត្រូវ។ (Invalid size or limit)")

    check, report = _callbacks(progress, cancelled)
    check()
    api = _playwright()
    Error, TimeoutError = api.Error, api.TimeoutError

    directory = Path(out_dir).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    prefix = uuid4().hex
    view_width, view_height = next(
        (size for size in _VIEWPORTS if width * size[1] == height * size[0]), (width, height)
    )
    mobile = width * 16 == height * 9
    warnings, sections = [], []
    seen_pages = set()
    max_pages = min(max_pages, max_sections)
    report(0, "កំពុងបើកគេហទំព័រ")

    with api.sync_playwright() as playwright:
        browser = _launch(playwright, Error, headless=True)
        try:
            context = browser.new_context(
                viewport={"width": view_width, "height": view_height},
                device_scale_factor=width / view_width, is_mobile=mobile, has_touch=mobile,
                accept_downloads=False, service_workers="block",
                **({"user_agent": playwright.devices["Pixel 7"]["user_agent"]} if mobile else {}),  # sites' phone layout
            )
            context.route("**/*", lambda route: route.continue_() if route.request.method == "GET" else route.abort())
            if hasattr(context, "route_web_socket"):
                context.route_web_socket("**/*", lambda socket: socket.close())
            context.add_init_script("""
                addEventListener('submit', event => event.preventDefault(), true);
                HTMLFormElement.prototype.submit = function () {};
                window.open = () => null;
            """)

            def visit(target, limit, required_origin=None):
                deadline = monotonic() + 60

                def remaining(cap=60000):
                    check()
                    milliseconds = int((deadline - monotonic()) * 1000)
                    if milliseconds <= 0:
                        raise WebsiteError(_TIMEOUT)
                    return min(cap, milliseconds)

                page = context.new_page()
                response_info = {}

                def remember(response):
                    if response.request.is_navigation_request() and response.frame == page.main_frame:
                        response_info.update(status=response.status, headers=response.headers)

                def evaluate(source, value=None, cap=60000):
                    return _bounded_eval(page, source, remaining(cap), value)

                def validate_response():
                    status = response_info.get("status", 0)
                    headers = response_info.get("headers", {})
                    if headers.get("cf-mitigated", "").lower() == "challenge":
                        raise WebsiteError(_BOT)
                    if status >= 400:
                        raise WebsiteError(f"គេហទំព័រឆ្លើយតបដោយមានកំហុស។ (HTTP {status})")
                    mime = headers.get("content-type", "").split(";", 1)[0].strip().lower()
                    if mime not in {"text/html", "application/xhtml+xml"} or (
                        "attachment" in headers.get("content-disposition", "").lower()
                    ):
                        raise WebsiteError(_NON_HTML)

                page.on("dialog", lambda dialog: dialog.dismiss())
                page.on("download", lambda download: download.cancel())
                page.on("response", remember)
                try:
                    response = page.goto(target, wait_until="commit", timeout=remaining(20000))
                    if response is not None:
                        response_info.update(status=response.status, headers=response.headers)
                    if (response_info.get("status") in {403, 429, 503} and
                            "html" in response_info["headers"].get("content-type", "")):
                        try:
                            page.wait_for_load_state("domcontentloaded", timeout=remaining(1500))
                            if evaluate(_INSPECT, cap=1500)["bot"]:
                                raise WebsiteError(_BOT)
                        except TimeoutError:
                            pass
                    validate_response()
                    page.wait_for_load_state("domcontentloaded", timeout=remaining(15000))
                    final_url = page.url
                    if (urlsplit(final_url).scheme not in {"http", "https"} or
                            (required_origin and _origin(final_url) != required_origin)):
                        raise WebsiteError("ទំព័របញ្ជូនទៅគេហទំព័រផ្សេង។ (Redirected off site)")
                    if _page_key(final_url) in seen_pages:
                        return None
                    info = evaluate(_INSPECT)
                    if info["bot"]:
                        raise WebsiteError(_BOT)
                    if mobile:
                        evaluate("""() => {
                            if (!document.querySelector('meta[name="viewport"]')) {
                                const meta = document.createElement('meta');
                                meta.name = 'viewport';
                                meta.content = 'width=device-width, initial-scale=1';
                                document.head.append(meta);
                            }
                        }""")
                    evaluate("""css => {
                        const sheet = new CSSStyleSheet();
                        sheet.replaceSync(css);
                        document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
                    }""", _CSS)
                    for _screen in range(12):
                        moved = evaluate("""() => {
                            const before = scrollY;
                            scrollBy(0, innerHeight * .85);
                            return scrollY !== before;
                        }""")
                        if not moved:
                            break
                        try:
                            page.screenshot(clip={"x": 0, "y": 0, "width": 1, "height": 1},
                                            scale="css", timeout=remaining(1000))
                        except TimeoutError:
                            pass
                        page.wait_for_timeout(remaining(90))
                    image_deadline = monotonic() + 1.5
                    while monotonic() < image_deadline:
                        if not evaluate("""() => [...document.images].some(image =>
                            !image.complete && (image.loading !== 'lazy' ||
                            image.getBoundingClientRect().top < innerHeight * 2))""", cap=500):
                            break
                        page.wait_for_timeout(remaining(100))
                    evaluate(_HIDE)
                    events = evaluate(_EXTRACT, {"noise": _NOISE, "clutter": _CLUTTER})
                    title = _page_title(_clean(info["title"])) or next(
                        (event["text"] for event in events if event["kind"] == "heading"),
                        urlsplit(final_url).hostname,
                    )
                    groups = _sections(events, title)
                    if not groups:
                        raise WebsiteError(_NO_TEXT)
                    if not required_origin:
                        targets = _links(info["links"], final_url) if max_pages > 1 else []
                        limit = _quota(max_sections, min(max_pages, 1 + len(targets)))
                    else:
                        targets = []
                    metrics = evaluate("""() => [innerHeight, Math.max(0,
                        document.scrollingElement.scrollHeight - innerHeight)]""")
                    used = set()
                    frames = []
                    for index, group in enumerate(groups[:limit]):
                        position = _position(group, *metrics, used, index == 0)
                        actual = evaluate("position => { scrollTo(0, position); return scrollY; }", position)
                        used.add(round(actual))
                        page.evaluate(_HIDE)  # popups that opened meanwhile
                        image = directory / f"website-{prefix}-{len(sections) + index + 1:03d}.png"
                        try:
                            page.screenshot(path=str(image), timeout=remaining(4500), animations="disabled")
                        except Error:
                            warnings.append(f"មិនអាចថតរូបផ្នែកនេះបានទេ។ (Screenshot failed: {final_url})")
                            image = ""
                        frames.append({"title": group["title"], "text": group["text"],
                                       "image": str(image), "url": final_url})
                    remaining()
                    return info, title, final_url, frames, targets
                except TimeoutError as exc:
                    check()
                    raise WebsiteError(_TIMEOUT) from exc
                except Error as exc:
                    check()
                    if response_info:
                        validate_response()
                    if any(code in str(exc) for code in ("ERR_NAME_NOT_RESOLVED", "ERR_NAME_RESOLUTION_FAILED")):
                        raise WebsiteError("រកមិនឃើញឈ្មោះគេហទំព័រ។ (DNS lookup failed)") from exc
                    if "ERR_TIMED_OUT" in str(exc):
                        raise WebsiteError(_TIMEOUT) from exc
                    raise WebsiteError("មិនអាចផ្ទុកគេហទំព័របានទេ។ (Could not load page)") from exc
                finally:
                    page.close()

            first_info, title, final_url, frames, targets = visit(url, max_sections)
            sections.extend(frames)
            seen_pages.add(_page_key(final_url))
            origin = _origin(final_url)
            for attempt, target in enumerate(targets[:max_pages * 6]):
                pages = len(seen_pages)
                if pages >= max_pages or len(sections) >= max_sections:
                    break
                if _page_key(target) in seen_pages:
                    continue
                report(pages / max_pages, "កំពុងថតទំព័របន្ថែម")
                planned = min(max_pages - pages, len(targets) - attempt)
                try:
                    result = visit(target, _quota(max_sections - len(sections), planned), origin)
                except WebsiteError as exc:
                    warnings.append(f"{target}: {exc}")
                    continue
                if result:
                    _, _, destination, frames, _ = result
                    seen_pages.add(_page_key(destination))
                    sections.extend(frames)
        finally:
            browser.close()

    report(1, "បានថតគេហទំព័ររួចរាល់")
    language = re.match(r"^([a-z]{2})(?:[-_]|$)", first_info["lang"].strip().lower())
    return {"url": url, "final_url": final_url, "title": title,
            "site": _clean(first_info["site"]) or urlsplit(final_url).hostname,
            "description": _clean(first_info["description"]),
            "lang": language[1] if language else "", "pages": len(seen_pages),
            "warnings": warnings, "sections": sections}


_OFF_SITE = "ទំព័របញ្ជូនទៅគេហទំព័រផ្សេង។ (Redirected off site)"
_BLOCKED = "តំណនេះអាចផ្លាស់ប្តូរទិន្នន័យ។ (Unsafe page blocked)"
_LOAD_FAILED = "មិនអាចផ្ទុកគេហទំព័របានទេ។ (Could not load page)"
_LOGIN_CLOSED = "បង្អួចបានបិទមុនពេលបញ្ជាក់ការចូល។ (Login window closed)"
_LOGIN_AGAIN = "សូមចូលគណនីម្តងទៀត រួចសាកល្បងថតឡើងវិញ។ (Log in again)"
_STATE_FAILED = "មិនអាចរក្សាទុកការចូលបានទេ។ (Could not save login)"


def _save_state(path, state):
    path = Path(path)
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(state, stream)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def login(url, state_path: Path, *, confirmed, progress=None, cancelled=None,
          _headless=False, _hook=None) -> None:
    url = normalize_url(url)
    check, report = _callbacks(progress, cancelled)
    check()
    api = _playwright()
    with api.sync_playwright() as playwright:
        browser = _launch(playwright, api.Error, headless=_headless)
        try:
            context = browser.new_context(accept_downloads=False)
            page = context.new_page()
            deadline = monotonic() + 600
            try:
                page.goto(url, wait_until="commit", timeout=10000)
            except api.TimeoutError:
                pass
            except api.Error:
                raise WebsiteError(_LOAD_FAILED if browser.is_connected() and context.pages else _LOGIN_CLOSED) from None
            report(0, "សូមចូលគណនីក្នុងបង្អួច Chromium រួចចុចបញ្ជាក់")
            while monotonic() < deadline:
                check()
                if not browser.is_connected() or not context.pages:
                    raise WebsiteError(_LOGIN_CLOSED)
                page = context.pages[-1]
                if _hook:
                    _hook(page)
                    check()
                if not browser.is_connected() or not context.pages:
                    raise WebsiteError(_LOGIN_CLOSED)
                if confirmed():
                    try:
                        candidates = [tab for tab in reversed(context.pages)
                                      if urlsplit(tab.url).scheme in {"http", "https"}]
                        if not candidates:
                            raise WebsiteError(_STATE_FAILED)
                        active = next((tab for tab in candidates if _bounded_eval(tab, "() => document.hasFocus()", 1500)),
                                      candidates[0])
                        session = _bounded_eval(active, """() => ({origin: location.origin,
                            entries: Object.fromEntries(Object.entries(sessionStorage))})""", 1500)
                        check()
                        _save_state(state_path, {**context.storage_state(), "sessionStorage": session})
                    except (api.Error, OSError):
                        raise WebsiteError(_STATE_FAILED) from None
                    if progress:
                        progress(1, "បានរក្សាទុកការចូលគណនី")
                    return
                try:
                    context.pages[-1].wait_for_timeout(100)
                except api.Error:
                    if not browser.is_connected() or not context.pages:
                        raise WebsiteError(_LOGIN_CLOSED) from None
            raise WebsiteError("ផុតពេលចូលគណនី ១០ នាទី។ (Login timed out)")
        finally:
            browser.close()


_USE_WINDOW = "សូមចុច «បើក Browser ដើម្បី Login» ហើយ Login ដោយដៃ។ (Use the browser window instead)"
_NO_FORM = "រកមិនឃើញប្រអប់ Login នៅតំណនេះទេ។ សូមដាក់តំណទំព័រ Login ឬ" + _USE_WINDOW.removeprefix("សូម")
_HUMAN_LOGIN = "System នេះត្រូវការលេខកូដ Captcha ឬការបញ្ជាក់បន្ថែម។ " + _USE_WINDOW
_LOGIN_OFF_SITE = "ទំព័រ Login នៅលើគេហទំព័រផ្សេង ដូច្នេះមិនបានបញ្ជូនពាក្យសម្ងាត់ទេ។ " + _USE_WINDOW
_REJECTED = "Login មិនបានសម្រេច។ សូមពិនិត្យឈ្មោះអ្នកប្រើ និងពាក្យសម្ងាត់។ (Login was not accepted)"
_NO_USER = "សូមបំពេញឈ្មោះអ្នកប្រើ។ (User name is required)"

# Finds the login form and marks its fields; also says what stands in the way of an automatic login.
_LOGIN_FORM = """() => {
    const seen = el => el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})
        && el.getBoundingClientRect().width > 1 && el.getBoundingClientRect().height > 1;
    const about = el => [el.name, el.id, el.placeholder, el.autocomplete, el.getAttribute('aria-label'),
        ...[...(el.labels || [])].map(label => label.innerText)].join(' ').toLowerCase();
    document.querySelectorAll('[data-studio-login]').forEach(el => el.removeAttribute('data-studio-login'));
    const inputs = [...document.querySelectorAll('input')].filter(el => !el.disabled && !el.readOnly && seen(el));
    const code = /captcha|one-time|\\botp\\b|2fa|mfa|two.?factor|verification|authenticator/;
    const passwords = inputs.filter(el => el.type === 'password' && !code.test(about(el)));
    const texts = inputs.filter(el => ['text', 'email', 'tel', 'number'].includes(el.type));
    const human = texts.some(el => code.test(about(el)))
        || [...document.querySelectorAll('iframe[src*="captcha" i], iframe[src*="challenges.cloudflare" i]')]
            .some(el => seen(el) && !/size=invisible/.test(el.src));
    const password = passwords[0] || null;
    const scope = password?.form || document;
    const named = /user|e-?mail|login|phone|mobile|account|ឈ្មោះ|គណនី|ទូរស័ព្ទ|អ៊ីមែល/;
    const near = texts.filter(el => scope.contains(el) && !code.test(about(el)) && !/search|ស្វែងរក/.test(about(el))
        && (!password || el.compareDocumentPosition(password) & Node.DOCUMENT_POSITION_FOLLOWING));
    const user = near.find(el => el.autocomplete === 'username') || near.findLast(el => named.test(about(el)))
        || (password ? near.at(-1) : null) || null;
    const area = password?.form || user?.form || document;
    const words = /log\\s*-?in|sign\\s*-?in|continue|next|submit|enter|ចូល|បន្ត/i;
    const other = /google|facebook|microsoft|apple|github|telegram|regist|sign\\s*-?up|forgot|reset|ភ្លេច|ចុះឈ្មោះ/i;
    const buttons = [...area.querySelectorAll('button, input[type=submit], input[type=image], [role=button]')]
        .filter(el => !el.disabled && seen(el));
    const text = el => `${el.innerText || ''} ${el.value || ''} ${el.getAttribute('aria-label') || ''}`;
    const submit = buttons.find(el => words.test(text(el)) && !other.test(text(el)))
        || buttons.find(el => el.form && el.type === 'submit' && !other.test(text(el))) || null;
    user?.setAttribute('data-studio-login', 'user');
    password?.setAttribute('data-studio-login', 'password');
    submit?.setAttribute('data-studio-login', 'submit');
    const link = [...document.querySelectorAll('a[href]')].find(el => seen(el) && el.origin === location.origin
        && /log\\s*-?in|sign\\s*-?in|ចូលគណនី|ចូលប្រព័ន្ធ/i.test(el.innerText) && !other.test(el.innerText));
    const alert = [...document.querySelectorAll('[role=alert], .alert-danger, .invalid-feedback, .text-danger, .error, '
        + '.error-message, .help-block, .toast-error, .toast-message, .swal2-popup, .ant-form-item-explain-error, .Mui-error, '
        + '.el-form-item__error, .el-message--error')].filter(el => seen(el) && el.innerText.trim().length > 3)
        .map(el => el.innerText.trim().replace(/\\s+/g, ' '))[0] || '';
    return {user: !!user, password: !!password, passwords: passwords.length, submit: !!submit, human, alert,
        link: link?.href || '', old: !!window.__studioLogin, ready: document.readyState === 'complete'};
}"""


def _same_site(first, second):
    """The typed address, also after http -> https or with/without www: the only place the password may go."""
    one, two = urlsplit(first), urlsplit(second)
    if two.scheme not in {"http", "https"} or (one.scheme == "https" and two.scheme == "http"):
        return False
    if (one.hostname or "").removeprefix("www.") != (two.hostname or "").removeprefix("www."):
        return False
    return one.port == two.port or one.scheme != two.scheme


def sign_in(url, state_path: Path, *, user: str, password: str, progress=None, cancelled=None) -> None:
    """Log in with the given account and save only the session. The password is never stored, logged or put in an error."""
    url = normalize_url(url)
    check, report = _callbacks(progress, cancelled)
    check()
    api = _playwright()
    with api.sync_playwright() as playwright:
        browser = _launch(playwright, api.Error, headless=True)
        try:
            context = browser.new_context(accept_downloads=False, viewport={"width": 1366, "height": 768})
            page = context.new_page()
            dialogs, status = [], [200]

            def on_dialog(dialog):
                dialogs.append(dialog.message)
                dialog.dismiss()

            def on_response(response):
                try:
                    if response.request.is_navigation_request() and response.frame == page.main_frame:
                        status[0] = response.status
                except api.Error:
                    pass

            page.on("dialog", on_dialog)
            page.on("response", on_response)

            def look():
                check()
                try:
                    return _bounded_eval(page, _LOGIN_FORM, 1500)
                except api.Error:  # the page is being replaced
                    if page.is_closed():
                        raise WebsiteError(_LOAD_FAILED) from None
                    return None

            def wait_form(want, seconds):
                end, found = monotonic() + seconds, None
                while monotonic() < end:
                    found = look() or found
                    if found and any(found[key] for key in want):
                        page.wait_for_timeout(300)  # scripts of the page attach to the fields just after they appear
                        return look() or found
                    page.wait_for_timeout(200)
                return found

            def fill(name, value):
                if not _same_site(url, page.url):
                    raise WebsiteError(_LOGIN_OFF_SITE)
                page.locator(f'[data-studio-login="{name}"]').fill(value, timeout=5000)

            def send(field, form):
                page.evaluate("() => { window.__studioLogin = true; }")
                status[0] = 200
                if form["submit"]:
                    page.locator('[data-studio-login="submit"]').click(timeout=5000, no_wait_after=True)
                else:
                    page.locator(f'[data-studio-login="{field}"]').press("Enter", timeout=5000, no_wait_after=True)

            try:
                report(0.1, "🔐 កំពុងបើកទំព័រ Login...")
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=25000)
                except api.TimeoutError:
                    raise WebsiteError(_TIMEOUT) from None
                form = wait_form(("password", "user"), 8)
                if form and not form["password"] and not form["user"] and form["link"]:
                    page.goto(form["link"], wait_until="domcontentloaded", timeout=25000)
                    form = wait_form(("password", "user"), 8)
                if not form or not (form["password"] or form["user"]):
                    raise WebsiteError(_LOGIN_OFF_SITE if not _same_site(url, page.url) else _NO_FORM)
                if form["human"]:
                    raise WebsiteError(_HUMAN_LOGIN)
                if form["user"] and not user:
                    raise WebsiteError(_NO_USER)
                report(0.4, "🔐 កំពុងបំពេញគណនី...")
                if not form["password"]:  # the user name first, the password on the next screen
                    fill("user", user)
                    send("user", form)
                    form = wait_form(("password", "human"), 12)
                    if not form or not form["password"]:
                        raise WebsiteError(_HUMAN_LOGIN if form and form["human"] else _REJECTED)
                    if form["human"]:
                        raise WebsiteError(_HUMAN_LOGIN)
                elif form["user"]:
                    fill("user", user)
                before = form["alert"]
                fill("password", password)
                send("password", form)
                report(0.6, "🔐 កំពុងចូល System...")

                end, since, last = monotonic() + 30, monotonic(), None
                while True:
                    page.wait_for_timeout(200)
                    now = look()
                    if now is None:
                        state = None
                    elif now["human"]:
                        state = "human"
                    elif now["passwords"] > 1:
                        state = "human"  # it wants a new password
                    elif now["password"]:
                        message = now["alert"] if not now["old"] or now["alert"] != before else ""
                        state = "rejected" if dialogs or message or (not now["old"] and now["ready"]) else None
                    else:
                        state = "in" if now["ready"] else None
                    if state != last:
                        since, last = monotonic(), state
                    if state and monotonic() - since >= 1.5:
                        break
                    if monotonic() > end:
                        state = state or ("rejected" if now and now["password"] else "in" if now else None)
                        break
                if state == "human":
                    raise WebsiteError(_HUMAN_LOGIN)
                if state != "in":
                    said = (dialogs[-1] if dialogs else (now or {}).get("alert") or "")[:150]
                    private = [word for word in (user, password) if word]
                    if any(word.casefold() in said.casefold() for word in private):
                        said = ""  # the message ends up in the job history
                    raise WebsiteError(_REJECTED + (f" — «{said}»" if said else ""))
                if status[0] >= 400:
                    raise WebsiteError(f"System ឆ្លើយកំហុស HTTP {status[0]} ក្រោយពេល Login។ " + _USE_WINDOW)
                session = _bounded_eval(page, """() => ({origin: location.origin,
                    entries: Object.fromEntries(Object.entries(sessionStorage))})""", 3000)
                check()
                _save_state(state_path, {**context.storage_state(), "sessionStorage": session})
            except api.Error:  # its text can hold the typed values
                check()
                raise WebsiteError(_LOAD_FAILED) from None
            except OSError:
                raise WebsiteError(_STATE_FAILED) from None
            if progress:
                progress(1, "បានរក្សាទុកការចូលគណនី")
        finally:
            browser.close()


def _read_state(path):
    if path is None:
        return {}, None
    try:
        state = json.loads(Path(path).read_text(encoding="utf-8"))
        storage = {key: state[key] for key in ("cookies", "origins")}
        if not all(isinstance(items, list) and all(isinstance(item, dict) for item in items)
                   for items in storage.values()):
            raise ValueError
        session = state.get("sessionStorage")
        if "sessionStorage" in state and not (
            isinstance(session, dict) and isinstance(session.get("origin"), str) and
            isinstance(session.get("entries"), dict) and
            all(isinstance(value, str) for value in session["entries"].values())
        ):
            raise ValueError
        return storage, session
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return {}, None


_APP_ACTION = re.compile(
    r"\b(?:log[\W_]*(?:out|off)|sign[\W_]*out|delete|destroy|remove|export|download|print|"
    r"approve|reject|cancel|void|refund|archive|restore|revoke|activate|deactivate|disable|enable|"
    r"toggle|unsubscribe|reset|purge|truncate|submit|mark[\W_]*as[\W_]*\w*|"
    r"(?:change|switch|set)[\W_]*(?:lang(?:uage)?|locale)|(?:lang(?:uage)?|locale)[\W_]*[=/])\b"
    r"|លុប|ចាកចេញ|ទាញយក|បោះពុម្ព", re.I
)


def _action_url(url, label=""):
    parsed = urlsplit(url)
    words = f"{parsed.path} {parsed.query} {parsed.fragment} {label}"
    for _attempt in range(3):
        decoded = unquote(words)
        if decoded == words:
            break
        words = decoded
    words = re.sub(r"([a-z])([A-Z])", r"\1 \2", words).replace("_", " ")
    return bool(_APP_ACTION.search(words))


def _app_target(url, origin, *, label="", link=False):
    if not url.startswith(("http://", "https://")):
        raise WebsiteError(_BAD_URL)
    parsed = urlsplit(normalize_url(url))
    if _origin(url) != origin:
        raise WebsiteError(_OFF_SITE)
    if _action_url(url, label):
        raise WebsiteError(_BLOCKED)
    fragment = parsed.fragment if parsed.fragment.startswith(("/", "!/")) else ""
    if link:
        paths = [unquote(parsed.path)]
        if fragment:
            paths.append(unquote(urlsplit(fragment).path))
        if any(PurePosixPath(path.rstrip("/")).suffix.lower() not in _PAGE_SUFFIXES for path in paths):
            raise WebsiteError(_NON_HTML)
    return parsed._replace(fragment=fragment).geturl()


_READ_ONLY = """(() => {
    addEventListener('submit', event => {
        event.preventDefault();
        event.stopImmediatePropagation();
    }, true);
    HTMLFormElement.prototype.submit = function () {};
    HTMLFormElement.prototype.requestSubmit = function () {};
    window.open = () => null;
})()"""


def _app_view(width, height):
    """Systems are made for a laptop screen: shown at that size and scaled up, the text is readable in the video."""
    wide = min(width, 1366 if width >= height else 820)
    return wide, round(height * wide / width)


@contextmanager
def _app_context(api, state_path, width, height):
    storage, session = _read_state(state_path)
    with api.sync_playwright() as playwright:
        browser = _launch(playwright, api.Error, headless=True)
        try:
            view = _app_view(width, height)
            options = dict(viewport={"width": view[0], "height": view[1]}, device_scale_factor=width / view[0],
                           accept_downloads=False, service_workers="block")
            try:
                context = browser.new_context(**options, storage_state=storage) if storage else browser.new_context(**options)
            except api.Error:
                if not storage:
                    raise
                context, session = browser.new_context(**options), None
            if hasattr(context, "route_web_socket"):
                context.route_web_socket("**/*", lambda socket: socket.close())
            context.add_init_script(_READ_ONLY)
            if session:
                context.add_init_script("""(({origin, entries}) => {
                    if (location.origin !== origin || window !== top) return;
                    for (const [key, value] of Object.entries(entries)) {
                        if (sessionStorage.getItem(key) === null) sessionStorage.setItem(key, value);
                    }
                })(""" + json.dumps(session) + ");")
            yield context
        finally:
            browser.close()


@contextmanager
def _visit_app(context, api, target, origin, check, deadline=None):
    target = _app_target(target, origin, link=True)
    deadline = min(deadline or float("inf"), monotonic() + 25)

    def remaining(cap):
        check()
        left = int((deadline - monotonic()) * 1000)
        if left <= 0:
            raise WebsiteError(_TIMEOUT)
        return min(left, cap)

    page = context.new_page()
    page.on("dialog", lambda dialog: dialog.dismiss())
    page.on("download", lambda download: download.cancel())
    redirect, problem, document = None, None, None

    def serve(route):
        nonlocal redirect, problem, document
        request = route.request
        main = False
        response = None
        try:
            if request.is_navigation_request():
                if request.frame != page.main_frame:
                    route.abort()
                    return
                main = True
                _app_target(request.url, origin, link=True)
            elif request.method == "GET" and request.resource_type in {"stylesheet", "script", "font"}:
                route.continue_()  # print.css, jquery.toggle.js and CDN redirects are only looks, not actions
                return
            elif _action_url(request.url):
                route.abort()
                return
            if request.method not in {"GET", "HEAD"} and not (
                not main and request.method == "POST" and request.resource_type in {"fetch", "xhr"}
                and _origin(request.url) == origin
            ):
                route.abort()
                return
            timeout = max(1, min(15000 if main else 8000, int((deadline - monotonic()) * 1000)))
            response = route.fetch(max_redirects=0, timeout=timeout)
            headers = response.headers
            if response.status in {301, 302, 303, 307, 308} and "location" in headers:
                if main:
                    redirect = _app_target(urljoin(request.url, headers["location"]), origin, link=True)
                route.abort("aborted")
                return
            if "attachment" in headers.get("content-disposition", "").lower():
                if main:
                    problem = _NON_HTML
                route.abort()
                return
            if main:
                document = response.status, headers
            route.fulfill(response=response)
        except WebsiteError as exc:
            if main:
                problem = str(exc)
            route.abort()
        except (ValueError, api.Error) as exc:
            if main:
                problem = _TIMEOUT if isinstance(exc, api.TimeoutError) else _LOAD_FAILED
            try:
                route.abort()
            except api.Error:
                pass
        finally:
            if response is not None:
                response.dispose()

    context.route("**/*", serve)
    try:
        for _attempt in range(10):
            redirect, problem, document = None, None, None
            try:
                page.goto(target, wait_until="domcontentloaded", timeout=remaining(15000))
                try:
                    page.wait_for_load_state("networkidle", timeout=remaining(8000))
                except api.TimeoutError:
                    pass
            except api.Error:
                if not (redirect or problem):
                    raise
            if problem:
                raise WebsiteError(problem)
            if redirect:
                target = redirect
                continue
            if document is None:
                raise WebsiteError(_LOAD_FAILED)
            status, headers = document
            if status >= 400:
                raise WebsiteError(f"គេហទំព័រឆ្លើយតបដោយមានកំហុស។ (HTTP {status})")
            if headers.get("content-type", "").split(";", 1)[0].strip().lower() not in {
                "text/html", "application/xhtml+xml"
            }:
                raise WebsiteError(_NON_HTML)
            _app_target(page.url, origin, link=True)
            remaining(1)
            def evaluate(source, value=None):
                return _bounded_eval(page, source, remaining(4500), value)

            yield page, remaining, evaluate
            if problem:
                raise WebsiteError(problem)
            if redirect:
                raise WebsiteError(_LOAD_FAILED)
            _app_target(page.url, origin, link=True)
            return
        raise WebsiteError(_LOAD_FAILED)
    except api.TimeoutError:
        check()
        raise WebsiteError(_TIMEOUT) from None
    except api.Error:
        check()
        raise WebsiteError(problem or _LOAD_FAILED) from None
    finally:
        page.close()
        context.unroute("**/*", serve)


_APP_VISIBLE = r"""
    const visible = element => element.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})
        && element.getClientRects().length > 0;
    const clean = value => value.replace(/\s+/g, ' ').trim();
"""

_APP_INFO = "() => {" + _APP_VISIBLE + r"""
    const meta = selector => document.querySelector(selector)?.content || '';
    return {title: clean(document.title), site: clean(meta('meta[property="og:site_name"]')),
        description: clean(meta('meta[name="description"]')), lang: document.documentElement.lang,
        login_page: [...document.querySelectorAll('input[type="password"]')].some(visible)};
}
"""

_APP_MENUS = ('header, nav, menu, [role="navigation"], [role="menu"], sidebar, .sidebar, '
              '.main-sidebar, .sidenav, .menu, offcanvas, .offcanvas, [id*="sidebar" i], '
              '[class*="offcanvas" i], .kt-menu, .c-sidebar')

_APP_LABELS = r"""
    const decoration = 'svg, img, i, [aria-hidden="true"], .icon, [class*="-icon"], ' +
        '.badge, [class*="badge-"], .counter, .count, .caret, .chevron, .sr-only, .visually-hidden';
    const ownText = (node, omit) => node.nodeType === Node.TEXT_NODE ? node.nodeValue :
        node instanceof Element && !node.matches(omit) ?
            [...node.childNodes].map(child => ownText(child, omit)).join('') : '';
    const label = (element, omit = '') => !element ? '' :
        clean(ownText(element, decoration + (omit ? ', ' + omit : ''))) ||
        clean(element.getAttribute('aria-label') || element.title || '');
"""

_APP_LINKS = "menus => {" + _APP_VISIBLE + _APP_LABELS + r"""
    const controls = new Map();
    for (const element of document.querySelectorAll('[aria-controls], [data-bs-target], [data-target], ' +
        '[data-coreui-target], [data-toggle="collapse"][href], [data-bs-toggle="collapse"][href], ' +
        '[data-coreui-toggle="collapse"][href]')) {
        const target = element.getAttribute('data-bs-target') || element.getAttribute('data-target') ||
            element.getAttribute('data-coreui-target') || element.getAttribute('href') || '';
        for (const id of (element.getAttribute('aria-controls') || '').split(/\s+/)) {
            if (id) controls.set(document.getElementById(id), element);
        }
        if (target.startsWith('#') && target.length > 1) controls.set(document.getElementById(target.slice(1)), element);
        else if (target.startsWith('.')) {
            try { for (const panel of document.querySelectorAll(target)) controls.set(panel, element); }
            catch (error) { if (!(error instanceof DOMException)) throw error; }
        }
    }
    const parentLabel = (menu, link) => {
        const toggle = controls.get(menu);
        if (toggle && !toggle.contains(link)) return label(toggle, 'ul, ol');
        const labelledBy = menu.getAttribute('aria-labelledby');
        if (labelledBy && menu.matches('.collapse, .menu-sub, ul, [role="menu"]')) {
            const owner = document.getElementById(labelledBy);
            if (owner && !owner.contains(link)) return label(owner);
        }
        if (menu.matches('details')) {
            const summary = menu.querySelector(':scope > summary');
            if (summary && !summary.contains(link)) return label(summary);
        }
        if (menu.matches('li, .menu-item, .kt-menu__item, .nav-group, .c-sidebar-nav-dropdown, .has-treeview')) {
            const owner = menu.querySelector(':scope > a, :scope > button, :scope > span.menu-link, ' +
                ':scope > .menu-link, :scope > .nav-link, :scope > [role="menuitem"], :scope > span');
            if (owner) return owner.contains(link) ? '' : label(owner, 'ul, ol');
            const panel = link.closest('ul, ol, .collapse, .menu-sub, [role="menu"]');
            if (panel && menu.contains(panel)) return label(menu, 'ul, ol, .collapse, .menu-sub, [role="menu"]');
        }
        return '';
    };
    const menuLinks = [], ordinaryLinks = [];
    for (const link of document.querySelectorAll('a[href], area[href]')) {
        const href = link.getAttribute('href').trim();
        if (!href || (href.startsWith('#') && !href.startsWith('#/') && !href.startsWith('#!/')) ||
            link.hasAttribute('download')) continue;
        let inMenu = link.closest(menus);
        let group = '';
        if (!inMenu) {
            for (let parent = link.parentElement; parent; parent = parent.parentElement) {
                if (controls.get(parent)?.closest(menus)) { inMenu = parent; break; }
            }
        }
        if (inMenu) {
            for (let parent = link.parentElement; parent && !group; parent = parent.parentElement) {
                group = parentLabel(parent, link);
                if (parent.matches('header, nav, .sidebar, .offcanvas')) break;
            }
        }
        const title = link.closest('tbody, td, [role="row"]') ? '' : label(link, 'ul, ol');
        (inMenu ? menuLinks : ordinaryLinks).push({url: link.href, title, group});
    }
    return menuLinks.concat(ordinaryLinks);
}
"""

_RECORD_ID = re.compile(r"(?:\d+|[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12})", re.I)


def _app_key(url, collapse=False):
    parsed = urlsplit(url)

    def route_key(path, query):
        path = path.rstrip("/")
        if not collapse:
            return path, query
        path = "/".join(":id" if _RECORD_ID.fullmatch(unquote(part)) else part for part in path.split("/"))
        pairs = tuple((name, ":id" if _RECORD_ID.fullmatch(value) and
                       re.search(r"(?:^id$|[_-]id$|Id$|ID$|^uuid$)", name) else value)
                      for name, value in parse_qsl(query, keep_blank_values=True))
        return path, pairs

    fragment = parsed.fragment.partition("?")
    return _origin(url), route_key(parsed.path, parsed.query), (
        route_key(fragment[0], fragment[2]) if parsed.fragment else None
    )


def discover(url, *, state_path: Path | None = None, deep: bool = False, max_pages: int = 150,
             progress=None, cancelled=None) -> dict:
    url = normalize_url(url)
    if max_pages < 1:
        raise WebsiteError("ចំនួនទំព័រមិនត្រឹមត្រូវ។ (Invalid page limit)")
    check, report = _callbacks(progress, cancelled)
    report(0, "កំពុងស្វែងរកម៉ឺនុយក្នុងប្រព័ន្ធ")
    api = _playwright()
    origin = _origin(url)
    pages, warnings, seen = [], [], set()

    def add(items, parent=None):
        for item in items:
            check()
            if len(pages) >= max_pages:
                break
            try:
                target = _app_target(item["url"], origin, label=item["title"], link=True)
            except WebsiteError:
                continue
            key = _app_key(target, collapse=deep)
            if key in seen:
                continue
            seen.add(key)
            route = urlsplit(target).fragment.lstrip("!/") or urlsplit(target).path.rstrip("/")
            title = item["title"] or unquote(route.split("?", 1)[0].rsplit("/", 1)[-1]) or origin[1]
            pages.append({"url": target, "title": title, "group": item["group"] if parent is None else parent})

    deadline = monotonic() + 180 if deep else None
    final_url, info = url, {"title": "", "site": "", "login_page": False}
    with _app_context(api, state_path, 1280, 720) as context:
        try:
            with _visit_app(context, api, url, origin, check, deadline) as (page, remaining, evaluate):
                info = evaluate(_APP_INFO)
                final_url = page.url
                items = evaluate(_APP_LINKS, _APP_MENUS) if not info["login_page"] else []
                remaining(1)
        except WebsiteError as exc:
            if str(exc) != _OFF_SITE:
                raise
            warnings.append(str(exc))
            items = []
        add(items)
        visited = {_app_key(final_url, collapse=True)}
        if deep:
            attempts = 0
            for item in pages:
                if attempts >= 40 or len(pages) >= max_pages or monotonic() >= deadline:
                    break
                key = _app_key(item["url"], collapse=True)
                if key in visited:
                    continue
                visited.add(key)
                attempts += 1
                report(attempts / 41, "កំពុងស្វែងរកតំណក្នុងទំព័របន្ថែម")
                try:
                    with _visit_app(context, api, item["url"], origin, check, deadline) as (page, remaining, evaluate):
                        subpage = evaluate(_APP_INFO)
                        links = [] if subpage["login_page"] else evaluate(_APP_LINKS, _APP_MENUS)
                        visited.add(_app_key(page.url, collapse=True))
                        remaining(1)
                    if subpage["login_page"]:
                        warnings.append(f"{item['title']}: {_LOGIN_AGAIN}")
                    add(links, item["title"])
                except WebsiteError as exc:
                    warnings.append(f"{item['title']}: {exc}")
    report(1, "បានស្វែងរកទំព័ររួចរាល់")
    return {"url": url, "final_url": final_url, "title": info["title"] or origin[1],
            "site": info["site"] or origin[1], "login_page": info["login_page"], "pages": pages,
            "warnings": warnings}


_APP_OVERLAYS = ('#onetrust-banner-sdk, #onetrust-consent-sdk, .cookie-banner, #cookie-banner, '
                 '.cookie-consent, #cookie-consent, .cc-window, #CybotCookiebotDialog, '
                 '#intercom-container, .intercom-lightweight-app, #crisp-chatbox, #tidio-chat, '
                 '#hubspot-messages-iframe-container, .chat-widget, #chat-widget, .chat-launcher, '
                 '.toast, .toast-container, #toast-container, .toastr, .Toastify')

_APP_BUSY = "() => {" + _APP_VISIBLE + """
    return ![...document.querySelectorAll('.spinner, .spinner-border, .spinner-grow, .loading-spinner, ' +
        '.skeleton, .skeleton-loader, .placeholder-glow, [aria-busy="true"], [data-loading="true"]')].some(visible);
}
"""



def _fit(image, width, height):
    """Scaling can round a pixel away; the video needs the exact size."""
    from PIL import Image
    with Image.open(image) as picture:
        if picture.size != (width, height):
            picture.convert("RGB").resize((width, height), Image.LANCZOS).save(image)


_APP_ROOT = "main, [role='main'], .content-wrapper, #main-content, #content, .app-main, .main-content"

_APP_EXTRACT = "({rootSelector, menus}) => {" + _APP_VISIBLE + _APP_LABELS + r"""
    const root = [...document.querySelectorAll(rootSelector)].find(visible) || document.body;
    const regions = menus.replace(/^header, /, '') + ', aside, footer' + (root === document.body ? ', header' : '');
    const tables = 'table, [role="table"], [role="grid"], [role="treegrid"]';
    const tableData = tables + ', tr, th, td, [role="row"], [role="cell"], [role="gridcell"]';
    const editors = 'input, textarea, select, option, [contenteditable]:not([contenteditable="false"])';
    const skip = `${regions}, ${editors}, script, style, template, noscript`;
    const eligible = (element, excluded) => {
        for (let parent = element; parent && parent !== root; parent = parent.parentElement) {
            if (parent.matches(excluded)) return false;
        }
        return visible(element);
    };
    const safeText = (element, excluded) => {
        const walk = node => node.nodeType === Node.TEXT_NODE ? node.nodeValue :
            node instanceof Element && !node.matches(excluded) && visible(node) ?
                [...node.childNodes].map(walk).join(node.matches('br') ? ' ' : '') : '';
        return clean([...element.childNodes].map(walk).join(''));
    };
    const collect = (selector, read, excluded = `${skip}, ${tableData}`) => {
        const values = new Set();
        for (const element of root.querySelectorAll(selector)) {
            if (!eligible(element, excluded)) continue;
            const value = read(element).slice(0, 160);
            if (value) values.add(value);
            if (values.size === 25) break;
        }
        return [...values];
    };
    const readText = element => safeText(element, `${skip}, ${tableData}, ${decoration}`);
    const headingsSelector = 'h1, h2, h3, h4, h5, h6, [role="heading"]';
    const headings = collect(headingsSelector, readText);
    const text = collect(`${headingsSelector}, p, .help-block, .help-text, .form-text, small`, readText);
    const columns = collect('th, [role="columnheader"]', element => {
        const table = element.closest('table');
        const row = element.closest('tr');
        if (element.matches('[scope="row"], [scope="rowgroup"], [role="rowheader"]')) return '';
        if (!element.matches('[role="columnheader"], [scope="col"], [scope="colgroup"], thead th') &&
            !(row && table?.rows[0] === row && [...row.cells].every(cell => cell.tagName === 'TH'))) return '';
        return safeText(element, `${skip}, ${tables}, td, button, ${decoration}`);
    }, skip);
    const fields = collect('label, legend, input[placeholder], textarea[placeholder], select[aria-label], ' +
        'input[aria-label], textarea[aria-label]', element => element.matches('input, textarea, select') ?
        clean(element.getAttribute('placeholder') || element.getAttribute('aria-label') || '') : readText(element),
        `${regions}, ${tableData}, [contenteditable]:not([contenteditable="false"])`);
    const actions = collect('button, [role="button"], a.btn, a.button, a[class*="btn-"], ' +
        'input[type="submit"], input[type="button"], input[type="reset"]', element =>
        readText(element) || clean(element.getAttribute('aria-label') || element.title || ''), `${regions}, ${tableData}`);
    return {title: collect('h1', readText)[0] || clean(document.title), text: text.join('\n').slice(0, 1200),
        headings, columns, fields, actions};
}
"""


def capture_pages(pages: list[dict], out_dir: Path, *, width: int, height: int, state_path=None,
                  hide: bool = False, progress=None, cancelled=None) -> dict:
    """hide: names, phone numbers, money... in the pictures are made unreadable before the picture is kept."""
    from . import privacy
    if not pages or min(width, height) < 1:
        raise WebsiteError("ទំហំ ឬចំនួនមិនត្រឹមត្រូវ។ (Invalid size or page count)")
    check, report = _callbacks(progress, cancelled)
    check()
    targets = []
    for item in pages:
        try:
            targets.append(normalize_url(item["url"]))
        except (WebsiteError, KeyError, AttributeError):
            targets.append(None)
    url = next((target for target in targets if target), "")
    if not url:
        raise WebsiteError(_BAD_URL)
    origin = _origin(url)
    directory = Path(out_dir).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    prefix = uuid4().hex
    api = _playwright()
    sections, warnings, login_pages = [], [], 0
    first_info = {"site": "", "description": "", "lang": ""}
    with _app_context(api, state_path, width, height) as context:
        for index, (item, target) in enumerate(zip(pages, targets)):
            report(index / len(pages), "កំពុងថតទំព័រប្រព័ន្ធ")
            image = directory / f"website-{prefix}-{index + 1:03d}.png"
            try:
                if target is None:
                    raise WebsiteError(_BAD_URL)
                target = _app_target(target, origin, label=item.get("title") or "", link=True)
                with _visit_app(context, api, target, origin, check) as (page, remaining, evaluate):
                    try:
                        page.wait_for_function(_APP_BUSY, timeout=remaining(2000)).dispose()
                    except api.TimeoutError:
                        pass
                    info = evaluate(_APP_INFO)
                    destination = page.url
                    if not info["login_page"]:
                        evaluate("""({overlays, roots}) => {
                            for (const element of document.querySelectorAll(overlays)) {
                                element.style.setProperty('display', 'none', 'important');
                            }
                            for (const element of document.querySelectorAll(roots)) element.scrollTop = 0;
                            scrollTo({top: 0, left: 0, behavior: 'instant'});
                        }""", {"overlays": _APP_OVERLAYS, "roots": _APP_ROOT})
                        section = evaluate(_APP_EXTRACT, {"rootSelector": _APP_ROOT, "menus": _APP_MENUS})
                        section["title"] = item.get("title") or section["title"] or origin[1]
                        section.update(kind="app", url=destination, group=item.get("group") or "", image=str(image))
                        masks = evaluate(privacy.MASKS_JS) if hide else []
                        page.screenshot(path=str(image), timeout=remaining(4500), animations="disabled")
                        _fit(image, width, height)
                        if masks:
                            privacy.apply(image, image, masks)
                if info["login_page"]:
                    login_pages += 1
                    warnings.append(f"{index + 1}: {_LOGIN_AGAIN}")
                else:
                    if not sections:
                        first_info = info
                    sections.append(section)
            except BaseException as exc:
                image.unlink(missing_ok=True)  # also when blurring failed: never keep a readable picture
                if not isinstance(exc, WebsiteError):
                    raise
                warnings.append(f"{index + 1}: {exc}")
    if login_pages == len(pages):
        raise WebsiteError(_LOGIN_AGAIN)
    report(1, "បានថតទំព័រប្រព័ន្ធរួចរាល់")
    first = sections[0] if sections else {"url": url, "title": origin[1]}
    language = re.match(r"^([a-z]{2})(?:[-_]|$)", first_info["lang"].strip().lower())
    return {"url": url, "final_url": first["url"], "title": first["title"], "site": first_info["site"] or origin[1],
            "description": first_info["description"], "lang": language[1] if language else "", "pages": len(sections),
            "warnings": warnings, "sections": sections}
