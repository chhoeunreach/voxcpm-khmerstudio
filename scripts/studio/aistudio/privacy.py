"""Viewport privacy masks and irreversible image redaction."""

from math import ceil, floor, isfinite
from pathlib import Path

from PIL import Image, ImageFilter


_SCANNER = r"""() => {
    const exempt = 'h1,h2,h3,h4,h5,h6,[role=heading],nav,[role=navigation],menu,' +
        '[role=menu],[role=menubar],[role^=menuitem],button,[role=button],input:is([type=button],[type=submit],[type=reset])';
    const fields = 'input:not([type=hidden]):not([type=button]):not([type=submit]):not([type=reset]),' +
        'textarea,select,[contenteditable]:not([contenteditable=false])';
    const cells = 'td,[role=cell],[role=gridcell]';
    const headings = 'th,[role=columnheader],[role=rowheader]';
    const sensitive = /\b(?:names?|customers?|clients?|phone|mobile|tel(?:ephone)?|e-?mail|address(?:es)?|prices?|(?:sub\s*)?totals?|balances?|salar(?:y|ies)|amounts?|payments?(?!\s*(?:status|methods?|types?|dates?|terms?))|cash|id(?:\s*(?:no|number))?|identification|passport)\b|ឈ្មោះ|អតិថិជន|ទូរស័ព្ទ|លេខ|អាសយដ្ឋាន|តម្លៃ|សរុប|ប្រាក់|សមតុល្យ|អ៊ីមែល/iu;
    const bars = 'header,[role=banner],.topbar,.navbar,.main-header';
    const person = '[class*=user-name i],[class*=username i],[class*=user-info i],[class*=user-panel i],[class*=profile i],[class*=account-name i]';
    const digits = '0-9០-៩';
    const number = `[${digits}]+(?:[.,][${digits}]+)*`;
    const patterns = [
        ['email', /[\p{L}\p{N}._%+\-]+@[\p{L}\p{N}.\-]+\.[\p{L}]{2,}/giu],
        ['money', new RegExp(`(?:[$៛€£¥]|\\b(?:USD|KHR))\\s*${number}|${number}\\s*(?:[$៛€£¥]|USD\\b|KHR\\b|រៀល|ដុល្លារ)`, 'giu')],
        ['phone', new RegExp(`(?<![${digits}])(?:\\(?\\+?(?:855|៨៥៥)\\)?[ .-]*(?:\\(?[0០]\\)?[ .-]*)?|\\(?[0០])(?:[${digits}][ .()\\-]*){7,9}(?![${digits}])`, 'gu')],
        ['id', new RegExp(`(?<![${digits}])(?:[${digits}][ -]?){12,18}[${digits}](?![ -]?[${digits}])`, 'gu')],
    ];
    const clean = value => (value || '').replace(/\s+/gu, ' ').trim();
    const parent = node => node.parentElement || node.getRootNode().host || null;
    function closest(node, selector) {
        for (; node; node = parent(node)) if (node.matches(selector)) return node;
        return null;
    }
    function *elements(root) {
        for (const node of root.children || []) {
            yield node;
            if (node.shadowRoot) yield* elements(node.shadowRoot);
            yield* elements(node);
        }
    }
    function shown(node) {
        return !!node.getClientRects().length && node.checkVisibility({checkOpacity: true, checkVisibilityCSS: true});
    }
    function visibleBox(node, box) {
        let {left, top, right, bottom} = box;
        const styleOf = item => item.ownerDocument.defaultView.getComputedStyle(item);
        let fixed = styleOf(node).position === 'fixed'; // popups: not cut by the boxes they are written in
        for (let ancestor = parent(node); ancestor; ancestor = parent(ancestor)) {
            if (ancestor === node.ownerDocument.body || ancestor === node.ownerDocument.documentElement) continue;
            const style = styleOf(ancestor);
            if (fixed && style.transform === 'none' && style.filter === 'none' && style.perspective === 'none') continue;
            fixed = style.position === 'fixed';
            if (style.overflowX === 'visible' && style.overflowY === 'visible') continue;
            const clip = ancestor.getBoundingClientRect();
            if (style.overflowX !== 'visible') { left = Math.max(left, clip.left); right = Math.min(right, clip.right); }
            if (style.overflowY !== 'visible') { top = Math.max(top, clip.top); bottom = Math.min(bottom, clip.bottom); }
        }
        return [left, top, right, bottom];
    }
    function frameBox(node) {
        const bounds = node.getBoundingClientRect();
        const sx = bounds.width / (node.offsetWidth || bounds.width || 1);
        const sy = bounds.height / (node.offsetHeight || bounds.height || 1);
        const x = bounds.left + node.clientLeft * sx, y = bounds.top + node.clientTop * sy;
        const [left, top, right, bottom] = visibleBox(node, bounds);
        return [x, y, sx, sy, Math.max(left, x), Math.max(top, y),
            Math.min(right, x + node.clientWidth * sx), Math.min(bottom, y + node.clientHeight * sy)];
    }
    function compose(outer, inner) {
        const [x, y, sx, sy, left, top, right, bottom] = outer;
        return [x + inner[0] * sx, y + inner[1] * sy, sx * inner[2], sy * inner[3],
            Math.max(left, x + inner[4] * sx), Math.max(top, y + inner[5] * sy),
            Math.min(right, x + inner[6] * sx), Math.min(bottom, y + inner[7] * sy)];
    }
    function rootMap(win) {
        const view = win.visualViewport;
        return [-view.offsetLeft / view.width, -view.offsetTop / view.height, 1 / view.width, 1 / view.height, 0, 0, 1, 1];
    }
    function project(map, rect) {
        const [x, y, sx, sy, left, top, right, bottom] = map;
        const startX = Math.max(left, x + rect[0] * sx), startY = Math.max(top, y + rect[1] * sy);
        const endX = Math.min(right, x + rect[2] * sx), endY = Math.min(bottom, y + rect[3] * sy);
        return endX > startX && endY > startY ? [startX, startY, endX - startX, endY - startY] : null;
    }
    function headerFor(node, tables = new Map()) {
        const cell = closest(node, cells);
        if (!cell) return '';
        const row = closest(cell, 'tr,[role=row]');
        const table = closest(cell, 'table,[role=table],[role=grid],[role=treegrid]');
        if (!row || !table) return '';
        const explicit = (cell.getAttribute('headers') || '').split(/\s+/).filter(Boolean)
            .map(id => cell.getRootNode().getElementById(id));
        const previous = [...row.children].slice(0, [...row.children].indexOf(cell));
        const column = Number(cell.getAttribute('aria-colindex')) - 1;
        const offset = previous.reduce((sum, item) => sum + (item.colSpan || 1), 0);
        const at = column >= 0 ? column : offset;
        const candidates = [...explicit, ...previous.filter(item => item.matches(headings)).reverse()];
        if (!tables.has(table)) {
            const columns = [];
            for (const other of table.querySelectorAll('tr,[role=row]')) {
                if (closest(other, 'table,[role=table],[role=grid],[role=treegrid]') !== table) continue;
                let start = 0;
                for (const item of other.children) {
                    const explicitColumn = Number(item.getAttribute('aria-colindex')) - 1;
                    if (explicitColumn >= 0) start = explicitColumn;
                    const end = start + (item.colSpan || 1);
                    if (item.matches(headings) && !item.matches('[scope=row],[role=rowheader]'))
                        columns.push([start, end, other, item]);
                    start = end;
                }
            }
            if (!columns.length) { // no header cells: the first row usually is the header
                const first = table.querySelector('tr,[role=row]');
                let start = 0;
                for (const item of first.children) {
                    const end = start + (item.colSpan || 1);
                    if (clean(item.textContent).length <= 45) columns.push([start, end, first, item]);
                    start = end;
                }
            }
            tables.set(table, columns);
        }
        for (const [start, end, other, item] of tables.get(table))
            if (at >= start && at < end && other !== row &&
                (other.compareDocumentPosition(row) & Node.DOCUMENT_POSITION_FOLLOWING)) candidates.push(item);
        return clean(candidates.find(item => item && sensitive.test(item.textContent))?.textContent ||
            candidates.find(Boolean)?.textContent || cell.getAttribute('data-label'));
    }
    function valueHeader(node) {
        for (let value = node; value && !value.matches('body'); value = parent(value)) {
            const before = value.previousElementSibling;
            if (!before) continue;
            const label = clean(before.textContent);
            if (label.length > 45 || !sensitive.test(label)) continue;
            if (value.matches('dd') && before.matches('dt') ||
                !value.matches('td,th,tr,tbody,section,article,main,header,footer,table,form,ul,ol') &&
                (value.parentElement?.children.length === 2 || /[:：៖]$/.test(label)) &&
                (!before.matches('div,section,article') || before.childElementCount === 0)) return label;
        }
        return '';
    }
    function matches(text) {
        return patterns.flatMap(([why, pattern]) => [...text.matchAll(pattern)].map(match =>
            [match.index, match[0].trimEnd().replace(/[-.(]+$/u, '').length, why]));
    }
    function bounds(items) {
        const left = Math.min(...items.map(item => item.rect[0]));
        const top = Math.min(...items.map(item => item.rect[1]));
        const right = Math.max(...items.map(item => item.rect[0] + item.rect[2]));
        const bottom = Math.max(...items.map(item => item.rect[1] + item.rect[3]));
        return [left, top, right - left, bottom - top];
    }
    function merge(items) {
        const merged = [];
        for (let item of items) {
            for (let index = 0; index < merged.length;) {
                const mask = merged[index], [xx, yy, ww, hh] = mask.rect;
                const [left, top, width, height] = item.rect;
                const joined = bounds([item, mask]);
                if (left < xx + ww && left + width > xx && top < yy + hh && top + height > yy &&
                    (item.why === 'password' || mask.why === 'password' || joined[2] * joined[3] <= 1.25 * (ww * hh + width * height))) {
                    item = {rect: bounds([item, mask]), why: mask.why === 'password' ? 'password' : item.why};
                    merged.splice(index, 1);
                    index = 0;
                } else index++;
            }
            merged.push(item);
        }
        if (merged.length <= 400) return merged;
        merged.sort((first, second) => first.rect[1] - second.rect[1] || first.rect[0] - second.rect[0]);
        const groups = [], size = Math.ceil(merged.length / 400);
        for (let index = 0; index < merged.length; index += size) {
            const group = merged.slice(index, index + size);
            groups.push({rect: bounds(group), why: group.some(item => item.why === 'password') ? 'password' : 'cell'});
        }
        return merge(groups);
    }
    function scan(doc, map) {
        const items = [], privateText = new Set(), privateNodes = new Set();
        const headerCache = new Map(), tables = new Map();
        let login = false;
        function behind(node, box) { // text under an opaque popup is not in the picture
            const root = node.getRootNode(), y = (box.top + box.bottom) / 2;
            return [.1, .5, .9].every(part => {
                let hit = root.elementFromPoint?.(box.left + (box.right - box.left) * part, y);
                for (; hit && !hit.contains(node) && !node.contains(hit); hit = parent(hit)) {
                    const style = hit.ownerDocument.defaultView.getComputedStyle(hit);
                    if (style.opacity !== '1') return false;
                    if (/^rgb\(/.test(style.backgroundColor)) {
                        for (let up = parent(hit); up; up = parent(up)) if (up.ownerDocument.defaultView.getComputedStyle(up).opacity !== '1') return false;
                        return true;
                    }
                }
                return false;
            });
        }
        function add(node, box, why) {
            if (why !== 'password' && behind(node, box)) return null;
            const rect = project(map, visibleBox(node, box));
            if (rect) items.push({rect, why});
            return rect;
        }
        function maskText(textNodes, secret) {
            const combined = textNodes.map(text => text.data).join('');
            if (!clean(combined)) return;
            const inline = !secret && /^([^:\n：៖]{1,45})[:：៖]\s*(\S.*)$/u.exec(combined.trimEnd());
            const ranges = secret ? [[0, combined.length, 'cell']] : matches(combined);
            if (inline && sensitive.test(inline[1])) ranges.push([inline[0].length - inline[2].length, inline[2].length, 'cell']);
            for (const [start, length, why] of ranges) {
                let offset = 0, covered = false;
                for (const text of textNodes) {
                    const from = Math.max(0, start - offset), to = Math.min(text.length, start + length - offset);
                    offset += text.length;
                    if (to <= from) continue;
                    const range = doc.createRange();
                    range.setStart(text, from);
                    range.setEnd(text, to);
                    for (const box of range.getClientRects()) {
                        if (!add(text.parentElement, box, why)) continue;
                        covered = true;
                        privateNodes.add(text.parentElement);
                    }
                }
                if (covered) privateText.add(clean(combined.slice(start, start + length)));
            }
        }
        const inlineTags = 'span,b,strong,em,i,small,abbr,mark,wbr,sup,sub';
        function inlineText(node) {
            const textNodes = [];
            for (const child of node.childNodes) {
                if (child.nodeType === Node.TEXT_NODE) textNodes.push(child);
                else if (child.nodeType === Node.ELEMENT_NODE) {
                    if (!child.matches(inlineTags) || child.matches(exempt + ',' + fields)) return null;
                    if (!shown(child)) continue;
                    const nested = inlineText(child);
                    if (!nested) return null;
                    textNodes.push(...nested);
                }
            }
            return textNodes;
        }
        for (const node of elements(doc)) {
            if (node.matches('script,style,template,noscript')) continue;
            if (node.matches('input[type=password]') && shown(node)) {
                login = !!add(node, node.getBoundingClientRect(), 'password') || login;
                continue;
            }
            const own = () => [...node.childNodes].filter(child => child.nodeType === Node.TEXT_NODE && clean(child.data));
            if (closest(node, bars) && !closest(node, 'ul,ol,[role=menu],.dropdown-menu') && own().length && shown(node) &&
                (closest(node, person) || parent(node).querySelector(':scope > img, :scope > [class*=avatar i]'))) {
                maskText(own(), true); // who is logged in
                continue;
            }
            if (closest(node, exempt)) { // headings and buttons stay readable, except numbers and addresses in them
                if (own().length && shown(node)) maskText(own(), false);
                continue;
            }
            if (node.matches('iframe,frame') && shown(node)) {
                if (!node.contentDocument) continue;
                const child = scan(node.contentDocument, compose(map, frameBox(node)));
                items.push(...child.items);
                for (const text of child.privateText) privateText.add(text);
                for (const privateNode of child.privateNodes) privateNodes.add(privateNode);
                login ||= child.login;
                continue;
            }
            if (node.matches(fields)) {
                if (shown(node) && !node.matches(':placeholder-shown,input:is([type=checkbox],[type=radio],[type=image])'))
                    add(node, node.getBoundingClientRect(), 'field');
                continue;
            }
            if (closest(node, fields)) continue;
            if (node.matches('img,[role=img],svg,[class*=avatar i],[class*=userpic i]') &&
                closest(node, 'header,[role=banner]') && shown(node)) {
                const box = node.getBoundingClientRect();
                if (box.width <= 96 && box.height <= 96 &&
                    (/(?:avatar|userpic|profile|account)/i.test(`${node.getAttribute('class')} ${parent(node)?.getAttribute('class')}`) ||
                    clean(parent(node)?.textContent))) add(node, box, 'name');
            }
            const direct = [...node.childNodes].filter(child => child.nodeType === Node.TEXT_NODE);
            const split = node.firstElementChild?.matches(inlineTags);
            if (!split && !direct.some(text => clean(text.data))) continue;
            if (closest(node, headings) || !shown(node) || !project(map, visibleBox(node, node.getBoundingClientRect()))) continue;
            const cell = closest(node, cells);
            if (cell && !headerCache.has(cell)) headerCache.set(cell, headerFor(cell, tables));
            const secret = sensitive.test(headerCache.get(cell) || '') || valueHeader(node);
            maskText(split && inlineText(node) || direct, secret);
        }
        return {items, privateText, privateNodes, login};
    }
    function safe(text, privateText) {
        text = clean(text);
        const folded = text.toLowerCase();
        return matches(text).length || [...privateText].some(secret => secret &&
            (folded === secret.toLowerCase() || secret.length >= 3 && folded.includes(secret.toLowerCase()))) ? '' : text;
    }
    return {scan, merge, elements, closest, rootMap, compose, frameBox, project, visibleBox, shown,
        clean, safe, headerFor, privateHeader: text => sensitive.test(text)};
}"""

MASKS_JS = f"""() => {{
    const scanner = ({_SCANNER})();
    return scanner.merge(scanner.scan(document, scanner.rootMap(window)).items);
}}"""


def _pixel_box(rect, width, height, padding):
    if len(rect) != 4 or not all(isfinite(value) for value in rect):
        return None
    left, top, wide, high = rect
    if wide <= 0 or high <= 0:
        return None
    return (max(0, floor(left * width) - padding), max(0, floor(top * height) - padding),
            min(width, ceil((left + wide) * width) + padding),
            min(height, ceil((top + high) * height) + padding))


def apply(src: Path, dst: Path, rects: list, *, keep=None) -> None:
    """Redact padded regions without changing pixels outside them or exposing a target."""
    with Image.open(src) as original:
        image = original.convert("RGBA" if "A" in original.getbands() else "RGB")
    width, height = image.size
    padding = max(3, ceil(min(width, height) * .004))
    masks = [item if isinstance(item, dict) else {"rect": item} for item in rects]
    target = _pixel_box(keep, width, height, 0) if keep is not None else None
    for mask in sorted(masks, key=lambda item: item.get("why") == "password"):
        if not mask.get("on", True):
            continue
        box = _pixel_box(mask["rect"], width, height, padding)
        if not box or box[2] <= box[0] or box[3] <= box[1]:
            continue
        if mask.get("why") == "password":
            image.paste((25, 25, 25, 255) if image.mode == "RGBA" else (25, 25, 25), box)
            continue
        patch = image.crop(box)
        patch = patch.resize((1, 1), Image.Resampling.BOX).resize(patch.size, Image.Resampling.NEAREST)
        patch = patch.filter(ImageFilter.GaussianBlur(padding))
        if target:
            left, top, right, bottom = target
            for edge in ((left, top, right, top + 1), (left, bottom - 1, right, bottom),
                         (left, top, left + 1, bottom), (right - 1, top, right, bottom)):
                overlap = (max(edge[0], box[0]), max(edge[1], box[1]),
                           min(edge[2], box[2]), min(edge[3], box[3]))
                if overlap[2] > overlap[0] and overlap[3] > overlap[1]:
                    patch.paste((112, 112, 112, 255) if image.mode == "RGBA" else (112, 112, 112),
                                (overlap[0] - box[0], overlap[1] - box[1],
                                 overlap[2] - box[0], overlap[3] - box[1]))
        image.paste(patch, box)
    image.save(dst, format="PNG")
