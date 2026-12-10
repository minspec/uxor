#!/usr/bin/env node
// A change to a recipe's public documented surface changes its README too. A recipe is a top-level directory holding
// a manifest.json; its code is every file under it except README.md and tests/. Over the branch's changes since its
// base (the commit CI's Changes job compares with: where the branch left dev), each recipe whose public surface
// changed must have its README.md changed, or be waived by a trailer in the last paragraph of a commit message in the
// range:
//
//   Docs-waiver: <recipe> <reason>
//
// Public surface changes are:
// - manifest.json added, modified, or deleted;
// - any non-test file under the recipe added, deleted, or renamed;
// - in Twig templates (templates/**/*.twig): changes to {% props %}, {% block %} names, data-controller attributes,
//   data-uxor-*-value / data-uxor-*-target / data-uxor-*-outlet attributes, or uxor_safe_url / uxor_safe_attributes;
// - in Stimulus controllers (assets/controllers/*.js): changes to static values, targets, outlets, classes, or
//   dispatched custom event names (this.dispatch / new CustomEvent);
// - in shared JS modules (assets/lib/*.js): changes to exported declarations;
// - in PHP (src/**/*.php): changes to public signatures (methods, properties, constants), #[AsTwigComponent],
//   #[AsLiveComponent], #[LiveProp], #[LiveAction], or Twig filter/function/test registration names.
//
// Pure internal styling tweaks, private JS helpers, internal Twig rendering bugfixes, PHP method body fixes, and CSS
// tweaks that leave the public surface intact pass without a waiver.
//
// The reason must not be empty and the recipe must exist. Every accepted waiver is printed, and listed in
// $GITHUB_STEP_SUMMARY when it is set. The changes are `git diff <base> HEAD`, as the Changes job reads them, so a
// merge that only brings the base in adds nothing; the waivers are read from `git log <base>..HEAD`. With no base
// (a push to main or dev, a run by hand, or --base ''), nothing is compared.
//
//   node tools/readme-pairing.mjs                # since where HEAD left origin/dev (none on main or dev), as CI computes it
//   node tools/readme-pairing.mjs --base <ref>   # since <ref>
import { execFileSync } from 'node:child_process';
import { appendFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

const KEY = /^docs-waiver[ \t]*:(.*)$/i;
const HOW = 'Update the README, or add "Docs-waiver: <recipe> <reason>" to the last paragraph of a commit message in the range.';

const normalizeSpace = (text) => text.replace(/\s+/g, ' ').trim();

const arraysEqual = (a, b) => a.length === b.length && a.every((item, index) => item === b[index]);

/** The waivers of one commit message: the `Docs-waiver:` lines of its last paragraph (its trailers). */
export function waiverLines(message) {
    const paragraphs = message.replace(/\s+$/, '').split(/\n[ \t]*\n/);
    return paragraphs.at(-1).split('\n').map((line) => line.match(KEY)).filter(Boolean).map((match) => match[1].trim());
}

/** The waivers of the range: { waivers: [{ sha, recipe, reason }], problems: [message] }. */
export function parseWaivers(commits, recipes) {
    const waivers = [];
    const problems = [];
    for (const { sha, message } of commits) {
        for (const value of waiverLines(message)) {
            const [, recipe = '', reason = ''] = value.match(/^(\S*)\s*(.*)$/);
            const where = `Docs-waiver in ${sha.slice(0, 7)}`;
            if (recipe === '') {
                problems.push(`${where}: no recipe and no reason; write "Docs-waiver: <recipe> <reason>".`);
            } else if (!recipes.has(recipe)) {
                problems.push(`${where}: "${recipe}" is not a recipe (a top-level directory with a manifest.json).`);
            } else if (reason.trim() === '') {
                problems.push(`${where}: ${recipe} has no reason; write "Docs-waiver: ${recipe} <why its README needs no change>".`);
            } else {
                waivers.push({ sha, recipe, reason: reason.trim() });
            }
        }
    }
    return { waivers, problems };
}

/** The recipe a path belongs to as code, or null: README.md and tests/ are not code. */
export function recipeCode(path, recipes) {
    const [top, ...rest] = path.split('/');
    if (rest.length === 0 || !recipes.has(top)) {
        return null;
    }
    const inside = rest.join('/');
    return inside === 'README.md' || inside.startsWith('tests/') ? null : top;
}

/** Read a balanced delimited section starting at `openIndex` (`(...)`, `[...]`, `{...}`), skipping quotes. */
function readBalancedDelim(source, openIndex, openChar, closeChar) {
    let depth = 0;
    let quote = null;
    for (let i = openIndex; i < source.length; i++) {
        const ch = source[i];
        if (quote) {
            if (ch === '\\') {
                i++;
            } else if (ch === quote) {
                quote = null;
            }
            continue;
        }
        if (ch === "'" || ch === '"' || ch === '`') {
            quote = ch;
        } else if (ch === openChar) {
            depth++;
        } else if (ch === closeChar) {
            depth--;
            if (depth === 0) {
                return { text: source.slice(openIndex, i + 1), end: i + 1 };
            }
        }
    }
    return { text: source.slice(openIndex), end: source.length };
}

/** Read from `start` until one of `stopChars` at brace/bracket/paren depth 0, respecting quotes. */
function readUntilTopLevel(source, start, stopChars) {
    const stops = new Set(stopChars);
    let paren = 0;
    let bracket = 0;
    let brace = 0;
    let quote = null;
    for (let i = start; i < source.length; i++) {
        const ch = source[i];
        if (quote) {
            if (ch === '\\') {
                i++;
            } else if (ch === quote) {
                quote = null;
            }
            continue;
        }
        if (ch === "'" || ch === '"' || ch === '`') {
            quote = ch;
            continue;
        }
        if (paren === 0 && bracket === 0 && brace === 0 && stops.has(ch)) {
            return { text: source.slice(start, i), end: i };
        }
        if (ch === '(') paren++;
        else if (ch === ')' && paren > 0) paren--;
        else if (ch === '[') bracket++;
        else if (ch === ']' && bracket > 0) bracket--;
        else if (ch === '{') brace++;
        else if (ch === '}' && brace > 0) brace--;
    }
    return { text: source.slice(start), end: source.length };
}

/** Strip JS line and block comments while preserving string/template literals. */
function stripJsComments(source) {
    let out = '';
    let i = 0;
    while (i < source.length) {
        const ch = source[i];
        const next = source[i + 1];
        if (ch === "'" || ch === '"' || ch === '`') {
            const quote = ch;
            out += ch;
            i++;
            while (i < source.length) {
                const c = source[i];
                out += c;
                if (c === '\\') {
                    i++;
                    if (i < source.length) out += source[i];
                    i++;
                    continue;
                }
                i++;
                if (c === quote) break;
            }
            continue;
        }
        if (ch === '/' && next === '/') {
            i += 2;
            while (i < source.length && source[i] !== '\n') i++;
            continue;
        }
        if (ch === '/' && next === '*') {
            i += 2;
            while (i < source.length && !(source[i] === '*' && source[i + 1] === '/')) {
                if (source[i] === '\n') out += '\n';
                i++;
            }
            i += 2;
            out += ' ';
            continue;
        }
        out += ch;
        i++;
    }
    return out;
}

/** Strip PHP comments (`//`, block comments, and `#` comments) while preserving `#[` attributes and quoted strings. */
function stripPhpComments(source) {
    let out = '';
    let i = 0;
    while (i < source.length) {
        const ch = source[i];
        const next = source[i + 1];
        if (ch === "'" || ch === '"') {
            const quote = ch;
            out += ch;
            i++;
            while (i < source.length) {
                const c = source[i];
                out += c;
                if (c === '\\') {
                    i++;
                    if (i < source.length) out += source[i];
                    i++;
                    continue;
                }
                i++;
                if (c === quote) break;
            }
            continue;
        }
        if (ch === '/' && next === '/') {
            i += 2;
            while (i < source.length && source[i] !== '\n') i++;
            continue;
        }
        if (ch === '#' && next !== '[') {
            i++;
            while (i < source.length && source[i] !== '\n') i++;
            continue;
        }
        if (ch === '/' && next === '*') {
            i += 2;
            while (i < source.length && !(source[i] === '*' && source[i + 1] === '/')) {
                if (source[i] === '\n') out += '\n';
                i++;
            }
            i += 2;
            out += ' ';
            continue;
        }
        out += ch;
        i++;
    }
    return out;
}

/**
 * Extract the public documented surface of a Twig recipe template:
 * `{% props ... %}`, `{% block ... %}` names, `data-controller` attributes/entries,
 * `data-uxor-*-(value|target|outlet)` attributes/entries, and `uxor_safe_url`/`uxor_safe_attributes` calls.
 */
export function extractTwigSurface(source) {
    const clean = source.replace(/\{#[\s\S]*?#\}/g, '');

    const props = [];
    for (const match of clean.matchAll(/\{%-?\s*props\b([\s\S]*?)-?%\}/g)) {
        const lines = match[1]
            .split('\n')
            .map((line) => normalizeSpace(line))
            .filter(Boolean);
        props.push(lines.join('\n'));
    }

    const blocks = [...new Set(
        [...clean.matchAll(/\{%-?\s*block\s+([A-Za-z_]\w*)\b/g)].map((m) => m[1]),
    )].sort();

    const controllers = [];
    for (const match of clean.matchAll(/\bdata-controller\s*=\s*(?:"([^"]*)"|'([^']*)')/gi)) {
        controllers.push(`attr:${normalizeSpace(match[1] ?? match[2] ?? '')}`);
    }
    for (const match of clean.matchAll(/(['"])data-controller\1\s*:\s*/gi)) {
        const start = match.index + match[0].length;
        const expr = readUntilTopLevel(clean, start, [',', '}', '%']).text;
        controllers.push(`hash:${normalizeSpace(expr)}`);
    }
    controllers.sort();

    const uxorAttrs = [];
    for (const match of clean.matchAll(/\b(data-uxor-[a-z0-9-]+-(?:value|target|outlet))(?:\s*=\s*(?:"([^"]*)"|'([^']*)'))?/gi)) {
        const name = match[1].toLowerCase();
        const val = match[2] ?? match[3];
        uxorAttrs.push(val === undefined ? `attr:${name}` : `attr:${name}=${normalizeSpace(val)}`);
    }
    for (const match of clean.matchAll(/(['"])(data-uxor-[a-z0-9-]+-(?:value|target|outlet))\1\s*:\s*/gi)) {
        const name = match[2].toLowerCase();
        const start = match.index + match[0].length;
        const expr = readUntilTopLevel(clean, start, [',', '}', '%']).text;
        uxorAttrs.push(`hash:${name}=${normalizeSpace(expr)}`);
    }
    uxorAttrs.sort();

    const safeFilters = [];
    for (const match of clean.matchAll(/\|\s*(uxor_safe_(?:url|attributes))\b/g)) {
        const name = match[1];
        let cursor = match.index + match[0].length;
        while (cursor < clean.length && /\s/.test(clean[cursor])) cursor++;
        if (clean[cursor] === '(') {
            const args = readBalancedDelim(clean, cursor, '(', ')').text;
            safeFilters.push(`${name}${normalizeSpace(args)}`);
        } else {
            safeFilters.push(name);
        }
    }
    safeFilters.sort();

    return { props, blocks, controllers, uxorAttrs, safeFilters };
}

/**
 * Extract the public documented surface of a Stimulus controller (`assets/controllers/*.js`):
 * `static values`, `static targets`, `static outlets`, `static classes`, and dispatched custom event names.
 */
export function extractControllerSurface(source) {
    const clean = stripJsComments(source);
    const statics = { values: [], targets: [], outlets: [], classes: [] };

    for (const match of clean.matchAll(/\bstatic\s+(values|targets|outlets|classes)\s*=\s*/g)) {
        const field = match[1];
        const start = match.index + match[0].length;
        const first = clean[start];
        let value;
        if (first === '{') {
            value = readBalancedDelim(clean, start, '{', '}').text;
        } else if (first === '[') {
            value = readBalancedDelim(clean, start, '[', ']').text;
        } else {
            value = readUntilTopLevel(clean, start, [';', '\n']).text;
        }
        statics[field].push(normalizeSpace(value));
    }
    for (const key of Object.keys(statics)) {
        statics[key].sort();
    }

    const events = new Set();
    for (const match of clean.matchAll(/\bthis\s*\.\s*dispatch\s*\(/g)) {
        const arg = readUntilTopLevel(clean, match.index + match[0].length, [',', ')']).text;
        events.add(`dispatch:${normalizeSpace(arg)}`);
    }
    for (const match of clean.matchAll(/\bnew\s+CustomEvent\s*\(/g)) {
        const arg = readUntilTopLevel(clean, match.index + match[0].length, [',', ')']).text;
        events.add(`custom:${normalizeSpace(arg)}`);
    }

    return {
        values: statics.values,
        targets: statics.targets,
        outlets: statics.outlets,
        classes: statics.classes,
        events: [...events].sort(),
    };
}

/**
 * Extract the public exported declarations of a shared JS module (`assets/lib/*.js`).
 */
export function extractModuleExportsSurface(source) {
    const clean = stripJsComments(source);
    const exports = [];

    for (const match of clean.matchAll(/(?:^|[;\n])\s*export\s+(?:default\s+)?(?:(async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(|(class)\s+([A-Za-z_$][\w$]*)(?:\s+extends\s+[A-Za-z_$][\w$.]*)?|(const|let|var)\s+([A-Za-z_$][\w$]*)\s*=|(\*|\{))/g)) {
        const idx = match.index;
        const head = match[0].replace(/^[;\s]+/, '');
        if (match[2]) {
            const parenIdx = idx + match[0].length - 1;
            const params = readBalancedDelim(clean, parenIdx, '(', ')').text;
            const prefix = head.slice(0, -1);
            exports.push(normalizeSpace(`${prefix}${params}`));
        } else if (match[4]) {
            exports.push(normalizeSpace(head));
        } else if (match[6]) {
            const valueStart = idx + match[0].length;
            const rawVal = readUntilTopLevel(clean, valueStart, [';', '\n']).text.trim();
            // Include primitive literal values (e.g. exported attribute name constants); omit complex bodies.
            const literal = /^(?:'[^']*'|"[^"]*"|`[^`]*`|\d+(?:\.\d+)?|true|false|null)$/.test(rawVal) ? ` = ${rawVal}` : '';
            exports.push(normalizeSpace(`export ${match[5]} ${match[6]}${literal}`));
        } else if (match[7]) {
            const clause = readUntilTopLevel(clean, idx + match[0].length - 1, [';', '\n']).text;
            exports.push(normalizeSpace(`export ${clause}`));
        }
    }

    exports.sort();
    return { exports };
}

/**
 * Extract the public documented surface of a PHP recipe source file (under `src/`):
 * `public` method/property/constant signatures, `#[AsTwigComponent]`, `#[AsLiveComponent]`,
 * `#[LiveProp]`, `#[LiveAction]`, and Twig filter/function/test registration names.
 */
export function extractPhpSurface(source) {
    const clean = stripPhpComments(source);

    const componentAttrs = [];
    for (const match of clean.matchAll(/#\[\s*(?:\\?[A-Za-z_\\]*\\)?(?:AsTwigComponent|AsLiveComponent|LiveProp|LiveAction)\b/g)) {
        const attr = readBalancedDelim(clean, match.index + 1, '[', ']');
        let rest = clean.slice(attr.end);
        // Skip any sibling PHP attributes stacked before the target class/method/property.
        while (/^\s*#\[/.test(rest)) {
            const nextBracket = rest.indexOf('[');
            const skipped = readBalancedDelim(rest, nextBracket, '[', ']');
            rest = rest.slice(skipped.end);
        }
        const targetMatch = rest.match(
            /^\s*(?:(?:final|abstract|readonly|static|public|protected|private)\s+)*(?:(?:class|interface|trait|enum)\s+([A-Za-z_]\w*)|function\s+([A-Za-z_]\w*)|const\s+([A-Za-z_]\w*)|(?:\??[\\A-Za-z_(][\w\\|&()?]*\s+)?(\$[A-Za-z_]\w*))/,
        );
        const target = targetMatch ? (targetMatch[1] ?? targetMatch[2] ?? targetMatch[3] ?? targetMatch[4] ?? '') : '';
        componentAttrs.push(normalizeSpace(target ? `#${attr.text} @ ${target}` : `#${attr.text}`));
    }
    componentAttrs.sort();

    const twigRegistrations = new Set();
    for (const match of clean.matchAll(/\bnew\s+(?:\\?Twig\\)?Twig(Filter|Function|Test)\s*\(\s*(['"])([^'"]+)\2/g)) {
        twigRegistrations.add(`Twig${match[1]}:${match[3]}`);
    }
    for (const match of clean.matchAll(/#\[\s*(?:\\?[A-Za-z_\\]*\\)?AsTwig(Filter|Function|Test)\s*\(\s*(['"])([^'"]+)\2/g)) {
        twigRegistrations.add(`AsTwig${match[1]}:${match[3]}`);
    }

    const publicSignatures = [];
    const memberRe = /\b((?:(?:final|abstract|static|readonly|public|protected|private)\s+)+)(function\s+[A-Za-z_]\w*\s*\(|const\b|(?:\??[\\A-Za-z_(][\w\\|&()?]*\s+)?\$[A-Za-z_]\w*)/g;
    let cursor = 0;
    while (cursor < clean.length) {
        memberRe.lastIndex = cursor;
        const match = memberRe.exec(clean);
        if (!match) {
            break;
        }
        const modifiers = match[1];
        const kind = match[2];
        const isPublic = /\bpublic\b/.test(modifiers);
        const start = match.index;

        if (/^function\b/.test(kind)) {
            const parenIdx = match.index + match[0].length - 1;
            const params = readBalancedDelim(clean, parenIdx, '(', ')');
            const tail = readUntilTopLevel(clean, params.end, ['{', ';']);
            if (isPublic) {
                const sig = clean.slice(start, tail.end);
                publicSignatures.push(normalizeSpace(sig));
            }
            if (clean[tail.end] === '{') {
                cursor = readBalancedDelim(clean, tail.end, '{', '}').end;
            } else {
                cursor = tail.end + 1;
            }
            continue;
        }

        const stmt = readUntilTopLevel(clean, start, [';', '{']);
        if (isPublic) {
            publicSignatures.push(normalizeSpace(stmt.text));
        }
        if (clean[stmt.end] === '{') {
            cursor = readBalancedDelim(clean, stmt.end, '{', '}').end;
        } else {
            cursor = stmt.end + 1;
        }
    }
    publicSignatures.sort();

    return {
        publicSignatures,
        componentAttrs,
        twigRegistrations: [...twigRegistrations].sort(),
    };
}

/**
 * Determine which public-surface reasons require README pairing for a single recipe code change.
 * Returns an empty array when the change is internal-only and needs no README update or Docs-waiver.
 *
 * @param {{ path: string, status?: string, before?: string|null, after?: string|null }} entry
 * @returns {string[]}
 */
export function publicSurfaceReasons(entry) {
    const { path, status = 'M', before = null, after = null } = entry;
    const slash = path.indexOf('/');
    const inside = slash >= 0 ? path.slice(slash + 1) : path;

    if (inside === 'manifest.json') {
        return ['manifest.json'];
    }
    if (status === 'A') {
        return ['file added'];
    }
    if (status === 'D') {
        return ['file deleted'];
    }
    if (status.startsWith('R')) {
        return ['file renamed'];
    }
    if (status !== 'M' && status !== '') {
        return [`file ${status}`];
    }
    // Without before/after blobs (e.g. path-only caller), fail closed and require pairing.
    if (before === null && after === null) {
        return ['changed'];
    }

    const prev = before ?? '';
    const next = after ?? '';
    const reasons = [];

    if (inside.startsWith('templates/') && inside.endsWith('.twig')) {
        const a = extractTwigSurface(prev);
        const b = extractTwigSurface(next);
        if (!arraysEqual(a.props, b.props)) reasons.push('props');
        if (!arraysEqual(a.blocks, b.blocks)) reasons.push('blocks');
        if (!arraysEqual(a.controllers, b.controllers)) reasons.push('data-controller');
        if (!arraysEqual(a.uxorAttrs, b.uxorAttrs)) reasons.push('data-uxor-* attributes');
        if (!arraysEqual(a.safeFilters, b.safeFilters)) reasons.push('uxor_safe_* contract');
        return reasons;
    }

    if (inside.startsWith('assets/controllers/') && inside.endsWith('.js')) {
        const a = extractControllerSurface(prev);
        const b = extractControllerSurface(next);
        if (!arraysEqual(a.values, b.values)) reasons.push('static values');
        if (!arraysEqual(a.targets, b.targets)) reasons.push('static targets');
        if (!arraysEqual(a.outlets, b.outlets)) reasons.push('static outlets');
        if (!arraysEqual(a.classes, b.classes)) reasons.push('static classes');
        if (!arraysEqual(a.events, b.events)) reasons.push('custom events');
        return reasons;
    }

    if (inside.startsWith('assets/lib/') && inside.endsWith('.js')) {
        const a = extractModuleExportsSurface(prev);
        const b = extractModuleExportsSurface(next);
        if (!arraysEqual(a.exports, b.exports)) reasons.push('module exports');
        return reasons;
    }

    if (inside.startsWith('src/') && inside.endsWith('.php')) {
        const a = extractPhpSurface(prev);
        const b = extractPhpSurface(next);
        if (!arraysEqual(a.publicSignatures, b.publicSignatures)) reasons.push('public PHP signature');
        if (!arraysEqual(a.componentAttrs, b.componentAttrs)) reasons.push('component attributes');
        if (!arraysEqual(a.twigRegistrations, b.twigRegistrations)) reasons.push('Twig registration');
        return reasons;
    }

    return [];
}

/**
 * The pairing of the changed paths or rich change descriptors:
 * `{ changed: Map<recipe, string[]>, reasons: Map<recipe, string[]>, skippedInternal: string[],
 *    paired: string[], waived: [{ recipe, sha, reason }], unused: [waiver], problems: [message] }`.
 *
 * Accepts either plain `string[]` paths (each code path treated as a surface change) or change descriptors
 * `{ path, status, before, after }` inspected by `publicSurfaceReasons()`.
 */
export function pairing(entries, recipes, commits) {
    const normalized = entries.map((entry) => (typeof entry === 'string' ? { path: entry, legacy: true } : entry));
    const readmeChanged = new Set(
        normalized
            .map((entry) => entry.path)
            .filter((path) => /^[^/]+\/README\.md$/.test(path))
            .map((path) => path.split('/')[0]),
    );

    const changed = new Map();
    const reasonsByRecipe = new Map();
    const touchedRecipes = new Set();

    for (const entry of normalized) {
        const recipe = recipeCode(entry.path, recipes);
        if (recipe === null) {
            continue;
        }
        touchedRecipes.add(recipe);
        if (entry.legacy) {
            changed.set(recipe, [...(changed.get(recipe) ?? []), entry.path]);
            continue;
        }
        const reasons = publicSurfaceReasons(entry);
        if (reasons.length === 0) {
            continue;
        }
        changed.set(recipe, [...(changed.get(recipe) ?? []), entry.path]);
        const existing = reasonsByRecipe.get(recipe) ?? new Set();
        for (const reason of reasons) {
            existing.add(reason);
        }
        reasonsByRecipe.set(recipe, existing);
    }

    const skippedInternal = [...touchedRecipes].filter((recipe) => !changed.has(recipe)).sort();
    const { waivers, problems } = parseWaivers(commits, recipes);
    const paired = [];
    const waived = [];
    for (const [recipe, code] of [...changed].sort(([a], [b]) => a.localeCompare(b))) {
        if (readmeChanged.has(recipe)) {
            paired.push(recipe);
            continue;
        }
        const own = waivers.filter((waiver) => waiver.recipe === recipe);
        if (own.length > 0) {
            waived.push(...own);
            continue;
        }
        const list = code.length > 3 ? `${code.slice(0, 3).join(', ')} and ${code.length - 3} more` : code.join(', ');
        const reasons = reasonsByRecipe.get(recipe);
        const detail = reasons && reasons.size > 0 ? ` (${[...reasons].sort().join(', ')})` : '';
        problems.push(`${recipe}: ${list} changed${detail}, ${recipe}/README.md did not.`);
    }
    const unused = waivers.filter((waiver) => !waived.includes(waiver));
    return {
        changed,
        reasons: new Map([...reasonsByRecipe].map(([k, v]) => [k, [...v].sort()])),
        skippedInternal,
        paired,
        waived,
        unused,
        problems,
    };
}

/** Parse `git diff --name-status --no-renames -z <base> HEAD` output into `{ status, path }` records. */
export function parseGitNameStatusZ(raw) {
    const tokens = raw.split('\0');
    const records = [];
    let i = 0;
    while (i < tokens.length) {
        const status = tokens[i++];
        if (!status) {
            continue;
        }
        if (status.startsWith('R') || status.startsWith('C')) {
            const oldPath = tokens[i++] ?? '';
            const newPath = tokens[i++] ?? '';
            if (oldPath) records.push({ status, path: oldPath });
            if (newPath) records.push({ status, path: newPath });
        } else {
            const path = tokens[i++] ?? '';
            if (path) records.push({ status, path });
        }
    }
    return records;
}

/** The Markdown for $GITHUB_STEP_SUMMARY. */
export function summary(base, result) {
    const lines = [`### README pairing since \`${base.slice(0, 7)}\``, ''];
    lines.push(`${result.changed.size} recipe(s) with public-surface changes: ${result.paired.length} with their README, ${result.waived.length} waiver(s) accepted.`);
    if (result.skippedInternal.length > 0) {
        lines.push(`Internal-only changes skipped (no waiver needed): ${result.skippedInternal.map((r) => `\`${r}\``).join(', ')}.`);
    }
    if (result.waived.length > 0) {
        lines.push('', '| Recipe | Commit | Reason |', '|---|---|---|');
        for (const { recipe, sha, reason } of result.waived) {
            lines.push(`| \`${recipe}\` | ${sha.slice(0, 7)} | ${reason.replaceAll('|', '\\|')} |`);
        }
    }
    if (result.problems.length > 0) {
        lines.push('', ...result.problems.map((problem) => `- ${problem}`));
    }
    return `${lines.join('\n')}\n`;
}

function main() {
    const git = (...args) => execFileSync('git', args, { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'], maxBuffer: 32 * 1024 * 1024 });
    const index = process.argv.indexOf('--base');
    let base;
    if (index !== -1) {
        base = process.argv[index + 1] ?? '';
    } else {
        // the rule CI's Changes job applies, which computes the base in the workflow itself, out of the branch's reach
        let branch = '';
        try {
            branch = git('symbolic-ref', '-q', 'HEAD').trim();
        } catch {}
        base = '';
        if (branch !== 'refs/heads/main' && branch !== 'refs/heads/dev') {
            try {
                base = git('merge-base', 'HEAD', 'origin/dev').trim();
            } catch {}
        }
    }
    if (base === '') {
        console.log('README pairing: no base (a push to main or dev, a run by hand, or no history shared with origin/dev): nothing to compare.');
        return;
    }
    try {
        base = git('rev-parse', '--verify', '--quiet', `${base}^{commit}`).trim();
    } catch {
        console.error(`README pairing: the base "${base}" is not a commit here (a shallow clone? fetch the history).`);
        process.exit(1);
    }
    const recipesAt = (rev) => git('ls-tree', '-r', '--name-only', rev).split('\n')
        .map((path) => path.match(/^([^/]+)\/manifest\.json$/)?.[1]).filter(Boolean);
    const recipes = new Set([...recipesAt(base), ...recipesAt('HEAD')]);

    const readBlob = (rev, path) => {
        try {
            return git('show', `${rev}:${path}`);
        } catch {
            return '';
        }
    };

    const rawStatus = git('diff', '--name-status', '--no-renames', '-z', base, 'HEAD');
    const diffRecords = parseGitNameStatusZ(rawStatus);
    const entries = diffRecords.map(({ status, path }) => {
        const recipe = recipeCode(path, recipes);
        if (recipe === null || status !== 'M' || path === `${recipe}/manifest.json`) {
            return { status, path };
        }
        return {
            status,
            path,
            before: readBlob(base, path),
            after: readBlob('HEAD', path),
        };
    });

    const commits = git('log', '--format=%H%x00%B%x1e', `${base}..HEAD`).split('\x1e')
        .map((record) => record.replace(/^\n/, '')).filter(Boolean)
        .map((record) => {
            const [sha, message = ''] = record.split('\x00');
            return { sha, message };
        });

    const result = pairing(entries, recipes, commits);
    const internalNote = result.skippedInternal.length > 0
        ? `, ${result.skippedInternal.length} internal-only skipped`
        : '';
    console.log(
        `README pairing since ${base.slice(0, 7)} (${commits.length} commit(s)): ${result.changed.size} recipe(s) with public-surface changes, ${result.paired.length} with their README, ${result.waived.length} waiver(s) accepted${internalNote}.`,
    );
    for (const { recipe, sha, reason } of result.waived) {
        console.log(`Waived: ${recipe} (${sha.slice(0, 7)}): ${reason}`);
    }
    for (const { recipe, sha } of result.unused) {
        console.log(`Not needed: the waiver for ${recipe} in ${sha.slice(0, 7)} (its README changed, or its public surface did not).`);
    }
    if (process.env.GITHUB_STEP_SUMMARY) {
        appendFileSync(process.env.GITHUB_STEP_SUMMARY, summary(base, result));
    }
    if (result.problems.length > 0) {
        console.error(result.problems.join('\n'));
        console.error(HOW);
        process.exit(1);
    }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
    main();
}
