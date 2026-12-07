// Shared CommonMark scanning and link/anchor helpers for repository documentation checks.
import { posix } from 'node:path';

const FENCE_RE = /^(\s*)(`{3,}|~{3,})(.*)$/;

/** Strip inline backtick spans (`…`, ``…``) from a single Markdown line. */
export function stripInlineCode(line) {
    return line.replace(/(`+)[^`]*?\1/g, '');
}

/**
 * Walk a Markdown document's prose lines and fenced code blocks using CommonMark fence rules.
 * `markdown`/`md` fences are scanned recursively as nested documents (their nested code blocks are visited;
 * their prose is skipped). Fences with `do-not` in their info string are skipped unless `includeDoNot` is true.
 */
export function scanMarkdown(markdown, { onProseLine, onCodeBlock, includeDoNot = false } = {}) {
    const walk = (lines, offset, inner) => {
        for (let i = 0; i < lines.length; i++) {
            const open = lines[i].match(FENCE_RE);
            // A backtick fence's info string cannot contain a backtick (CommonMark).
            if (!open || (open[2][0] === '`' && open[3].includes('`'))) {
                if (!inner && onProseLine) {
                    onProseLine(lines[i], offset + i + 1);
                }
                continue;
            }
            const [, , marks, info] = open;
            const close = new RegExp(`^\\s*${marks[0] === '`' ? '`' : '~'}{${marks.length},}\\s*$`);
            let end = i + 1;
            while (end < lines.length && !close.test(lines[end])) {
                end++;
            }
            const bodyLines = lines.slice(i + 1, end);
            const words = info.trim().split(/\s+/).filter(Boolean);
            if (/^(?:markdown|md)$/i.test(words[0] ?? '')) {
                walk(bodyLines, offset + i + 1, true);
            } else if (includeDoNot || !words.includes('do-not')) {
                if (onCodeBlock) {
                    onCodeBlock({
                        lines: bodyLines,
                        text: bodyLines.join('\n'),
                        info,
                        words,
                        startLine: offset + i + 2,
                    });
                }
            }
            i = end;
        }
    };
    walk(markdown.replace(/\r\n/g, '\n').split('\n'), 0, false);
}

/** Drop angle-bracketed tag runs from heading text when computing GitHub anchor slugs (not an HTML sanitizer). */
function stripAngleBracketText(text) {
    let out = '';
    let depth = 0;
    for (let i = 0; i < text.length; i++) {
        const ch = text[i];
        if (ch === '<') {
            depth++;
        } else if (ch === '>' && depth > 0) {
            depth--;
        } else if (depth === 0) {
            out += ch;
        }
    }
    return out;
}

/** GitHub-compatible heading anchor slugs for every ATX heading outside fenced code blocks. */
export function githubHeadingSlugs(markdown) {
    const counts = new Map();
    const slugs = new Set();
    scanMarkdown(markdown, {
        onProseLine(line) {
            const match = line.match(/^#{1,6}\s+(.+?)\s*#*\s*$/);
            if (!match) return;
            const plain = stripAngleBracketText(
                match[1]
                    .replace(/`([^`]*)`/g, '$1')
                    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1'),
            )
                .replace(/[*_~]/g, '')
                .trim()
                .toLowerCase();
            const base = plain
                .replace(/[^\p{L}\p{N}\s-]/gu, '')
                .replace(/\s+/g, '-')
                .replace(/^-+|-+$/g, '');
            if (!base) return;
            const seen = counts.get(base) ?? 0;
            counts.set(base, seen + 1);
            slugs.add(seen === 0 ? base : `${base}-${seen}`);
        },
    });
    return slugs;
}

/** Find broken relative Markdown links and missing `#heading` anchors across a map of repo-relative Markdown files. */
export function brokenRelativeMarkdownLinks(docsByPath, { fileExists, readFile }) {
    const slugCache = new Map();
    const slugsFor = (path) => {
        if (!slugCache.has(path)) {
            const text = docsByPath.get(path) ?? (fileExists(path) ? readFile(path) : '');
            slugCache.set(path, githubHeadingSlugs(text));
        }
        return slugCache.get(path);
    };
    const broken = [];
    for (const [path, raw] of docsByPath) {
        const proseLines = [];
        scanMarkdown(raw, {
            onProseLine(line) {
                proseLines.push(stripInlineCode(line));
            },
        });
        for (const [, angle, bare] of proseLines.join('\n').matchAll(/!?\[[^\]\n]+\]\(\s*(?:<([^>\n]+)>|([^\s)]+))/g)) {
            const target = angle ?? bare;
            if (/^(?:[?]|\/\/|[a-z][a-z0-9+.-]*:)/i.test(target)) continue;
            const [relPart, fragment] = target.split('#', 2);
            const cleanRel = decodeURIComponent(relPart.split('?', 1)[0]);
            const destination = cleanRel === ''
                ? path
                : posix.normalize(posix.join(posix.dirname(path), cleanRel)).replace(/\/$/, '');
            if (destination.startsWith('..') || (!docsByPath.has(destination) && !fileExists(destination))) {
                broken.push(`${path} -> ${target} (missing target ${destination})`);
                continue;
            }
            if (fragment && destination.endsWith('.md')) {
                const decodedFragment = decodeURIComponent(fragment).toLowerCase();
                if (!slugsFor(destination).has(decodedFragment)) {
                    broken.push(`${path} -> ${target} (missing anchor #${decodedFragment} in ${destination})`);
                }
            }
        }
    }
    return broken;
}
