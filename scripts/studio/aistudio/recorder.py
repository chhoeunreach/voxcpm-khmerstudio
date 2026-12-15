"""Record user actions without replaying or intercepting them."""

import json
from base64 import b64decode
from collections import deque
from io import BytesIO
from pathlib import Path
from time import monotonic, time
from urllib.parse import urlsplit
from uuid import uuid4

from PIL import Image

from .privacy import _SCANNER
from .website import Cancelled, WebsiteError, _callbacks, _launch, _playwright, _read_state, _VIEWPORTS, normalize_url


_SECONDS = 30 * 60
_STEPS = 80
_PICTURE = "មិនអាចថតរូបទំព័របាន។ (A matching browser picture was unavailable.)"
_LIMIT = "ដល់កម្រិតថត ៣០ នាទី / ៨០ ជំហាន។ (Recording limit reached: 30 minutes / 80 steps.)"

_EVENTS = r"""({channel, binding}, scanner) => {
    const {scan, merge, elements, closest, rootMap, compose, frameBox, project, visibleBox, shown,
        clean, safe, headerFor, privateHeader} = scanner;
    const origin = /^https?:$/.test(location.protocol) ? location.origin : '';
    const documentId = `${performance.timeOrigin}:${Math.random()}`;
    const controls = 'button,a[href],area[href],input:not([type=hidden]),textarea,select,summary,label,' +
        '[role=button],[role=link],[role^=menuitem],[role=option],[role=checkbox],[role=radio],[role=switch],' +
        '[role=tab],[role=row],[data-action],[onclick],tr,[tabindex],[contenteditable]:not([contenteditable=false])';
    const editable = 'textarea,input:is(:not([type]),[type=text],[type=search],[type=tel],[type=url],[type=email],' +
        '[type=password],[type=number],[type=date],[type=time],[type=datetime-local],[type=month],[type=week]),[contenteditable]:not([contenteditable=false])';
    const toggles = 'input:is([type=checkbox],[type=radio]),[role=checkbox],[role=radio],[role=switch],[role=menuitemcheckbox],[role=menuitemradio]';
    const submitter = 'button:not([type]),button[type=submit],input:is([type=submit],[type=image])';
    const badge = '.badge,.counter,.count,[class*="-badge"],[class*="-count"],[data-count],[data-badge],[aria-hidden=true]';
    const typingCode = /^(?:Key[A-Z]|Digit[0-9]|Numpad(?:[0-9]|Add|Subtract|Multiply|Divide|Decimal|Comma|Equal)|Space|Minus|Equal|BracketLeft|BracketRight|Backslash|Semicolon|Quote|Backquote|Comma|Period|Slash|Intl\w+)$/;
    const ids = new WeakMap(), nativeBefore = new WeakMap(), mappedChildren = new WeakMap(), shadowRoots = new WeakSet();
    let nextId = 0, editing = null, enter = null, remoteMap = null, previous = '', watched = null, scrollRevision = 0;
    let sampled = null;
    const now = () => (performance.timeOrigin + performance.now()) / 1000;
    const eventTime = event => (performance.timeOrigin + event.timeStamp) / 1000;
    const send = data => window[binding](data).catch(() => {});
    function map() {
        if (window === top) return rootMap(window);
        if (window.frameElement && parent[channel]) {
            const outer = parent[channel].map();
            return outer ? compose(outer, frameBox(window.frameElement)) : null;
        }
        return remoteMap;
    }
    function sourceRoot() {
        let current = window;
        while (current !== current.parent && current.frameElement && current.parent[channel]) current = current.parent;
        return current;
    }
    function rectFor(target, mapping) {
        return target && target.isConnected && mapping ?
            project(mapping, visibleBox(target, target.getBoundingClientRect())) : null;
    }
    function identity(target) {
        if (!ids.has(target)) ids.set(target, ++nextId);
        return `${documentId}:${ids.get(target)}`;
    }
    function state(found) {
        const viewport = window === top ? visualViewport : null;
        return {doc: documentId, top: window === top, url: origin, scrollRevision,
            scroll: viewport ? [viewport.pageLeft, viewport.pageTop] : null, login: found?.login || false};
    }
    function peek() {
        return {data: {...sampled?.data, ...state(sampled?.found), title: sampled?.data.title || '',
            masks: sampled?.data.masks || []}, found: sampled?.found || {privateText: new Set(), privateNodes: new Set()}};
    }
    window[channel] = {map, peek, watch: entry => { watched = entry; }, scrolled: () => { scrollRevision++; }};
    function shareMap(node, force = false) {
        const outer = map();
        if (!outer || !node.contentWindow || node.contentDocument) return;
        const geometry = compose(outer, frameBox(node));
        const signature = JSON.stringify(geometry);
        if (force || mappedChildren.get(node) !== signature) {
            mappedChildren.set(node, signature);
            node.contentWindow.postMessage({channel, geometry}, '*');
        }
    }
    addEventListener('message', event => {
        if (event.data?.channel !== channel) return;
        if (window !== top && event.source === parent && Array.isArray(event.data.geometry)) remoteMap = event.data.geometry;
        if (event.data.request) for (const node of elements(document))
            if (node.matches('iframe,frame') && node.contentWindow === event.source) shareMap(node, true);
    });
    if (window !== top && !window.frameElement) parent.postMessage({channel, request: true}, '*');

    let resume = 0;
    function paint() {
        requestAnimationFrame(paint);
        const started = performance.now();
        if (started < resume) return;
        look();
        // heavy pages: at most a fifth of the time, so the user's own work is never slowed down
        resume = performance.now() + Math.min(500, 4 * (performance.now() - started));
    }
    function look() {
        for (const node of elements(document)) {
            if (node.matches('iframe,frame')) shareMap(node);
            if (node.shadowRoot && !shadowRoots.has(node.shadowRoot)) {
                shadowRoots.add(node.shadowRoot);
                node.shadowRoot.addEventListener('scroll', () => sourceRoot()[channel].scrolled(), {capture: true, passive: true});
            }
        }
        const mapping = map();
        if (sourceRoot() !== window || !mapping || !origin || !document.body || document.readyState === 'loading') return;
        const found = scan(document, mapping);
        const data = {...state(found), title:
            safe(document.title || document.querySelector('h1')?.textContent || '', found.privateText).slice(0, 120),
            masks: merge(found.items), seen: watched?.connected() ? watched.measure() : null};
        sampled = {data, found};
        const signature = JSON.stringify(data);
        if (signature !== previous) {
            previous = signature;
            send({type: 'paint', at: now(), state: data});
        }
    }
    requestAnimationFrame(paint);
    if (window === top) addEventListener('focus', () => send({type: 'focus'}));

    function path(event) { return event.composedPath().filter(node => node.nodeType === Node.ELEMENT_NODE); }
    function targetOf(event) {
        const nodes = path(event);
        const target = nodes.find(node => node.matches(controls)) || nodes[0];
        return target?.matches('label') && target.control ? target.control : target;
    }
    function labelText(node) {
        if (!node || node.matches(badge + ',input,textarea,select,[contenteditable]')) return '';
        return [...node.childNodes].map(child => child.nodeType === Node.TEXT_NODE ? child.data :
            child.nodeType === Node.ELEMENT_NODE && !child.hidden ? labelText(child) : '').join(' ');
    }
    function labelFor(target, original, found) {
        const control = target.matches('input,textarea,select,[contenteditable]');
        const explicitlyNamed = target.getAttribute('aria-label');
        const labelledBy = (target.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean)
            .map(id => labelText(target.getRootNode().getElementById(id))).join(' ');
        const text = control ? [...(target.labels || [])].map(labelText).join(' ') : labelText(target);
        const alt = target.getAttribute('alt') || target.querySelector('img[alt]')?.getAttribute('alt');
        const icon = [target, ...target.querySelectorAll('[class]')].flatMap(node => [...node.classList])
            .find(name => /^fa-(?!solid$|regular$|brands$|fw$|spin$|xs$|sm$|lg$|\d)/.test(name));
        const candidate = [explicitlyNamed, labelledBy, text, target.getAttribute('title'), alt,
            target.matches('input[type=submit],button[type=submit]') ? target.getAttribute('value') : '', target.getAttribute('placeholder'),
            icon?.slice(3).replace(/-/g, ' ')].map(clean).find(Boolean) || '';
        const header = headerFor(original || target);
        const fallback = safe(header, found.privateText);
        if (privateHeader(header) && !explicitlyNamed && !control && !target.matches('button,[role=button],[role^=menuitem]'))
            return fallback.slice(0, 80);
        for (let node = original; node; node = node.parentElement) {
            if (found.privateNodes.has(node)) return fallback.slice(0, 80);
            if (node === target) break;
        }
        return (safe(candidate, found.privateText) || fallback).replace(/\s*[([][0-9០-៩]+[)\]]\s*$/u, '')
            .slice(0, 80).trim();
    }
    function action(kind, target, event) {
        if (!target) return null;
        const form = target.form || closest(target, 'form');
        if (form && [...form.querySelectorAll('input[type=password]')].some(shown)) return null;
        const {data, found} = sourceRoot()[channel].peek();
        if (!data.url || data.login || [...target.getRootNode().querySelectorAll('input[type=password]')]
            .some(node => shown(node) && rectFor(node, map()))) return null;
        const role = (target.getAttribute('role') || (target.matches('button,input:is([type=button],[type=submit],[type=reset],[type=image])') ? 'button' :
            target.matches('a[href]') ? 'link' : target.matches(toggles) ? target.type :
            target.localName)).split(/\s+/)[0];
        return {type: 'action', at: eventTime(event), state: data, kind,
            rect: rectFor(target, map()), element: identity(target),
            label: labelFor(target, path(event)[0], found),
            role: /^[a-z-]{1,25}$/.test(role) ? role : ''};
    }
    const emit = item => { if (item) send(item); };
    function input(target, event) {
        if (editing === target) return;
        const item = action('input', target, event);
        if (item) { editing = target; emit(item); }
    }
    function listen(name, handler) {
        addEventListener(name, event => { if (event.isTrusted) handler(event); }, {capture: true, passive: true});
    }
    function watch(event) {
        const target = targetOf(event);
        if (target) sourceRoot()[channel].watch({connected: () => target.isConnected,
            measure: () => [identity(target), rectFor(target, map())]});
    }
    listen('scroll', () => sourceRoot()[channel].scrolled());
    listen('pointerover', watch);
    listen('focusin', event => {
        if (editing !== path(event)[0]) editing = null;
        watch(event);
    });
    listen('focusout', () => { editing = null; });
    listen('pointerdown', event => {
        const target = targetOf(event);
        if (target?.matches('select,input:is([type=checkbox],[type=radio])'))
            nativeBefore.set(target, action(target.matches('select') ? 'select' : 'check', target, event));
    });
    function click(event) {
        const target = targetOf(event);
        if (!target || target.matches(editable + ',select,input:is([type=checkbox],[type=radio])')) return;
        if (!event.detail && enter && target.matches(submitter) && target.form === enter.form) return;
        const kind = target.matches(toggles) ? 'check' : target.matches('[role=option]') ? 'select' : 'click';
        emit(action(kind, target, event));
    }
    listen('click', click);
    listen('auxclick', event => { if (event.button === 1) click(event); });
    listen('keydown', event => {
        const target = targetOf(event);
        if (!target) return;
        if (event.code === 'Enter' || event.code === 'NumpadEnter' || event.keyCode === 13) {
            enter = null;
            if (target.form && target.matches(editable + ',' + submitter) && !target.matches('textarea,[contenteditable]')) {
                const entry = {form: target.form, item: action('key', target, event)};
                enter = entry;
                setTimeout(() => { // no submit event: the page handles Enter itself
                    if (enter === entry) { enter = null; if (target.matches(editable)) emit(entry.item); }
                }, 0);
                return;
            }
            if (!target.form && target.matches('input') && target.matches(editable)) { emit(action('key', target, event)); return; }
        }
        if (target.matches('select,input:is([type=checkbox],[type=radio])')) {
            nativeBefore.set(target, action(target.matches('select') ? 'select' : 'check', target, event));
        } else if (target.matches(editable) && !target.readOnly &&
            (typingCode.test(event.code) && !event.metaKey && (!event.ctrlKey && !event.altKey || event.getModifierState('AltGraph')) ||
                ['Backspace', 'Delete'].includes(event.code) || event.isComposing)) input(target, event);
    });
    listen('beforeinput', event => {
        const target = path(event)[0];
        if (target?.matches('input') && ['insertLineBreak', 'insertParagraph'].includes(event.inputType)) return;
        if (target?.matches(editable) && !target.readOnly) input(target, event);
    });
    listen('input', event => {
        const target = path(event)[0];
        if (target?.matches(editable) && !target.readOnly) input(target, event);
    });
    listen('change', event => {
        const target = path(event)[0];
        if (!target?.matches('select,input:is([type=checkbox],[type=radio])')) return;
        if (nativeBefore.has(target)) emit(nativeBefore.get(target));
        else emit(action(target.matches('select') ? 'select' : 'check', target, event));
        nativeBefore.delete(target);
    });
    listen('submit', event => { if (enter?.form === event.target) { emit(enter.item); enter = null; } });
}"""


def _same_view(first, second):
    return all(first[key] == second[key] for key in ("doc", "scroll", "scrollRevision", "login"))


def _near(first, second):
    return first == second or bool(first and second) and all(abs(a - b) < .02 for a, b in zip(first, second))


class _Tab:
    def __init__(self):
        self.frames = deque(maxlen=24)
        self.paints = deque(maxlen=256)
        self.subframes = {}
        self.cdp, self.looks, self.changed = None, None, 0

    @staticmethod
    def _paint_at(paints, at):
        return next((state for timestamp, state in reversed(paints) if timestamp <= at), None)

    def picture(self, state, before, *, element=None, rect=None):
        for at, metadata, encoded in reversed(self.frames):
            if at >= before:
                continue
            top = self._paint_at(self.paints, at)
            if not top or top["login"]:
                return None
            children = [self._paint_at(trace, at) for child, trace in self.subframes.items()
                        if not child.is_detached() or trace[-1][1]["doc"] == state["doc"]]
            painted = top if state["top"] else next((child for child in children if child and child["doc"] == state["doc"]), None)
            if not painted or not _same_view(state, painted):
                return None
            if before == float("inf") and state["masks"] != painted["masks"]:
                return None
            if any(trace and trace[-1][1]["login"] and not child.is_detached()
                   for child, trace in self.subframes.items()):
                return None
            if top["scroll"] and any(abs(measured - metadata[key]) > 2 for measured, key in
                                     zip(top["scroll"], ("scrollOffsetX", "scrollOffsetY"))):
                return None
            if painted["seen"] and painted["seen"][0] == element and not _near(painted["seen"][1], rect):
                continue
            # the newest masks too: the page may have changed between its last check and this picture
            masks = [*top["masks"], *(mask for mask in state["masks"] if mask not in top["masks"])]
            for subframe in children:
                if subframe:
                    if subframe["login"]:
                        return None
                    masks.extend(subframe["masks"])
            if len(masks) > 400:
                return None
            return encoded, masks
        return None


def _save_picture(directory, step_id, encoded, width, height):
    filename = f"{step_id}.png"
    with Image.open(BytesIO(b64decode(encoded))) as original:
        image = original.convert("RGB")
        if image.size != (width, height):
            image = image.resize((width, height), Image.Resampling.LANCZOS)
        image.save(directory / filename, format="PNG")
    return filename


def _restore_session(context, session):
    if session:
        context.add_init_script("""(({origin, entries}) => {
            if (window !== top || location.origin !== origin) return;
            try {
                for (const [key, value] of Object.entries(entries))
                    if (sessionStorage.getItem(key) === null) sessionStorage.setItem(key, value);
            } catch { }
        })(""" + json.dumps(session) + ");")


def record(url, out_dir: Path, *, width, height, state_path=None, stopped, progress=None,
           cancelled=None, on_step=None, _headless=False, _hook=None) -> dict:
    """Collect metadata and pre-action pictures in an unrestricted Chromium context."""
    url = normalize_url(url)
    if min(width, height) < 1:
        raise WebsiteError("ទំហំមិនត្រឹមត្រូវ។ (Invalid picture size.)")
    check, report = _callbacks(progress, cancelled)
    started = monotonic()
    deadline = started + _SECONDS
    report(0, "កំពុងបើកគេហទំព័រ (Opening browser)")
    directory = Path(out_dir).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    parsed = urlsplit(url)
    safe_url = f"{parsed.scheme}://{parsed.netloc}"
    result = {"title": "", "site": parsed.hostname or "", "url": safe_url, "steps": [], "warnings": []}
    steps, warnings = result["steps"], result["warnings"]
    view_width, view_height = next((size for size in _VIEWPORTS if width * size[1] == height * size[0]),
                                   (width, height))
    mobile = width * 16 == height * 9
    storage, session = _read_state(state_path)
    api = _playwright()
    tabs, pending, last_clicks = {}, deque(), {}
    active = None
    serial = uuid4().hex
    binding = f"__record_send_{serial}"

    def warn(message):
        if message not in warnings:
            warnings.append(message)

    def add(state, picture, *, kind="page", label="", role="", rect=None):
        if state["login"] or len(steps) >= _STEPS:
            return
        step_id = uuid4().hex
        raw = None
        masks = state["masks"]
        if picture:
            encoded, masks = picture
            try:
                raw = _save_picture(directory, step_id, encoded, width, height)
            except (OSError, ValueError):
                pass
        if raw is None:
            warn(_PICTURE)
        if not result["title"]:
            result["title"] = state["title"]
        steps.append({"id": step_id, "kind": kind, "label": label, "role": role, "title": state["title"],
                      "url": state["url"], "rect": rect, "masks": [{**mask, "on": True} for mask in masks], "raw": raw})
        if on_step:
            on_step(len(steps))

    def receive(source, item):
        nonlocal active
        tab = tabs.get(source["page"])
        if not tab:
            return
        frame = source["frame"]
        if item["type"] == "paint":
            history = tab.paints if item["state"]["top"] else tab.subframes.setdefault(frame, deque(maxlen=64))
            history.append((item["at"], item["state"]))
            looks = {key: value for key, value in item["state"].items() if key != "seen"}
            if item["state"]["top"] and looks != tab.looks:
                tab.looks, tab.changed = looks, item["at"]
        elif item["type"] == "action":
            active = source["page"]
            if len(pending) < _STEPS * 2:
                pending.append((monotonic(), tab, item))
        elif item["type"] == "focus":
            active = source["page"]

    def process(force=False):
        ready = monotonic() - .10
        while pending and (force or pending[0][0] <= ready) and len(steps) < _STEPS - 1:
            check()
            _, tab, item = pending.popleft()
            state, when = item["state"], item["at"]
            if any((prior := tab._paint_at(trace, when)) and prior["login"] and not child.is_detached()
                   for child, trace in tab.subframes.items()):
                continue
            element = item["element"]
            if item["kind"] == "click":
                previous = last_clicks.get(element)
                last_clicks[element] = when
                if previous is not None and 0 <= when - previous <= .6:
                    continue
            if not steps:
                first = tab._paint_at(tab.paints, when) or state
                add(first, tab.picture(first, when))
            picture = tab.picture(state, when, element=element, rect=item["rect"])
            add(state, picture, **{key: item[key] for key in ("kind", "role", "rect", "label")})

    def page_step(page, *, missing=False):
        tab = tabs.get(page)
        if not tab or not tab.paints:
            return
        state = tab.paints[-1][1]
        if state["login"] or any(trace[-1][1]["login"] and not child.is_detached()
                                 for child, trace in tab.subframes.items() if trace):
            return
        picture = tab.picture(state, float("inf"))
        if picture or missing:
            add(state, picture)

    with api.sync_playwright() as playwright:
        browser = _launch(playwright, api.Error, headless=_headless)
        try:
            options = dict(viewport={"width": view_width, "height": view_height}, device_scale_factor=width / view_width,
                           is_mobile=mobile, has_touch=mobile)
            if mobile:
                options["user_agent"] = playwright.devices["Pixel 7"]["user_agent"]
            try:
                context = browser.new_context(**options, **({"storage_state": storage} if storage else {}))
            except api.Error:
                if not storage:
                    raise
                context, session = browser.new_context(**options), None
            _restore_session(context, session)
            context.on("dialog", lambda dialog: None)
            context.expose_binding(binding, receive)
            context.add_init_script(f"({_EVENTS})({json.dumps({'channel': serial, 'binding': binding})}, ({_SCANNER})());")

            def attach(page):
                nonlocal active
                active = page
                tab = tabs[page] = _Tab()
                try:
                    cdp = tab.cdp = context.new_cdp_session(page)

                    def frame_ready(event):
                        metadata = event["metadata"]
                        if "timestamp" in metadata:
                            tab.frames.append((metadata["timestamp"], metadata, event["data"]))
                        try:
                            cdp.send("Page.screencastFrameAck", {"sessionId": event["sessionId"]})
                        except api.Error:
                            pass

                    cdp.on("Page.screencastFrame", frame_ready)
                    cdp.send("Page.startScreencast", {"format": "png", "maxWidth": width, "maxHeight": height})
                except api.Error:
                    warn(_PICTURE)

            def pump(milliseconds):
                if browser.is_connected() and context.pages:
                    try:
                        context.pages[-1].wait_for_timeout(milliseconds)
                    except api.Error:
                        if browser.is_connected() and context.pages:
                            raise

            def refresh(page):
                """A page that stands still sends no new frame after it was checked for private data: take one."""
                tab = tabs.get(page)
                if not tab or not tab.cdp or not tab.paints or tab.paints[-1][1]["login"] or page not in context.pages:
                    return
                if tab.frames and tab.frames[-1][0] >= tab.changed or time() - tab.changed < .12:
                    return
                before, taken = tab.looks, time()
                try:
                    encoded = tab.cdp.send("Page.captureScreenshot", {"format": "png"})["data"]
                except api.Error:
                    return
                if tab.looks is before:
                    x, y = before["scroll"] or (0, 0)
                    tab.frames.append((taken, {"scrollOffsetX": x, "scrollOffsetY": y}, encoded))

            context.on("page", attach)
            page = context.new_page()
            try:
                page.goto(url, wait_until="commit", timeout=10000)
            except api.Error:
                if browser.is_connected() and context.pages:
                    warn("មិនអាចបើកទំព័រដំបូងបាន។ (Could not load the initial page.)")
            report(.01, "កំពុងថតជំហាន (Recording steps)")
            while browser.is_connected() and context.pages and monotonic() < deadline:
                check()
                pump(100)
                if not steps:
                    page_step(page)
                process()
                refresh(active)
                if stopped() or len(steps) >= _STEPS - 1 or not browser.is_connected() or not context.pages:
                    break
                if _hook:
                    _hook(page)
            check()
            if browser.is_connected() and context.pages and monotonic() < deadline:
                pump(160)
                refresh(active)
            process(force=True)
            if len(steps) >= _STEPS - 1 or monotonic() >= deadline:
                warn(_LIMIT)
            final = active if active in context.pages or not context.pages else context.pages[-1]
            if not steps:
                page_step(page, missing=True)
            page_step(final or page, missing=True)
            if not steps and not any(tab.paints for tab in tabs.values()):
                warn(_PICTURE)
        finally:
            browser.close()
    report(1, "បានថតជំហានរួចរាល់ (Recording finished)")
    return result
