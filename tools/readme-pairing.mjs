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
// - in Twig templates (templates/**/*.twig): changes to {% props %}, {% block %} names, data-controller or
//   data-action attributes, data-uxor-*-(value|target|outlet|param|class) attributes, <form> attributes/guards,
//   CSRF tokens/hidden inputs/guards, or uxor_safe_url / uxor_safe_attributes contracts;
// - in Stimulus controllers (assets/controllers/*.js): changes to static values, targets, outlets, classes,
//   dispatched custom event names (this.dispatch / new CustomEvent), or public controller method/member signatures;
// - in shared JS modules (assets/lib/*.js): changes to exported declarations and exported class public members;
// - in PHP (src/**/*.php): changes to namespace-qualified class/interface/trait/enum declarations, public signatures
//   (including implicit-public methods/constants, properties, enum cases, top-level functions/constants), PHP attributes
//   (#[AsTwigComponent], #[AsLiveComponent], #[LiveProp], #[LiveAction], #[Route], ...), or Twig filter/function/test
//   registrations (extracted via PHP's real tokenizer in tools/php-surface.php);
// - any unclassified recipe file (outside the explicitly recognized internal-exempt paths such as assets/styles/*.css)
//   or any parser/extractor failure fails closed and requires README pairing or a Docs-waiver.
//
// Pure internal styling tweaks, private JS helpers, internal Twig rendering bugfixes, PHP method body fixes, and CSS
// tweaks under assets/styles/*.css that leave the public surface intact pass without a waiver.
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
import { fileURLToPath, pathToFileURL } from 'node:url';

const KEY = /^docs-waiver[ \t]*:(.*)$/i;
const HOW = 'Update the README, or add "Docs-waiver: <recipe> <reason>" to the last paragraph of a commit message in the range.';
const PHP_SURFACE_SCRIPT = fileURLToPath(new URL('./php-surface.php', import.meta.url));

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
    throw new SyntaxError(`Unclosed delimiter '${openChar}'`);
}

// --- Twig validation and public-surface extraction ---

const TWIG_KEYWORDS = new Set([
    'and', 'or', 'not', 'is', 'in', 'true', 'false', 'null', 'none', 'empty', 'defined', 'same', 'as',
    'if', 'else', 'elseif', 'for', 'set', 'with', 'only', 'by', 'matches', 'starts', 'ends',
    'b-and', 'b-or', 'b-xor', 'divisible', 'even', 'odd', 'iterable', 'constant', 'loop',
]);

const FORM_SECURITY_ATTRS = new Set([
    'action', 'method', 'enctype', 'target', 'novalidate', 'accept-charset', 'rel',
    'data-controller', 'data-action',
]);

/** Scan a Twig delimiter block (`{% ... %}` or `{{ ... }}`) starting at `start`, returning the index after the closer. */
function scanTwigDelimiterEnd(source, start, closeSeq, isPropsTag = false) {
    let i = start + 2;
    let quote = null;
    let lineStart = false;
    let braceDepth = 0;
    while (i < source.length) {
        const ch = source[i];
        if (!quote) {
            if (isPropsTag && lineStart && ch === '#' && source[i + 1] === '#') {
                while (i < source.length && source[i] !== '\n') i++;
                lineStart = true;
                continue;
            }
            if (braceDepth === 0 && source.startsWith(closeSeq, i)) {
                return i + 2;
            }
            if (ch === '{') {
                braceDepth++;
                lineStart = false;
                i++;
                continue;
            }
            if (ch === '}' && braceDepth > 0) {
                braceDepth--;
                lineStart = false;
                i++;
                continue;
            }
            if (ch === "'" || ch === '"') {
                quote = ch;
                lineStart = false;
                i++;
                continue;
            }
            if (ch === '\n') {
                lineStart = true;
            } else if (ch !== ' ' && ch !== '\t' && ch !== '\r') {
                lineStart = false;
            }
            i++;
        } else {
            if (ch === '\\') {
                i += 2;
                continue;
            }
            if (quote === '"' && ch === '#' && source[i + 1] === '{') {
                i += 2;
                let depth = 1;
                let innerQuote = null;
                while (i < source.length && depth > 0) {
                    const ic = source[i];
                    if (innerQuote) {
                        if (ic === '\\') { i += 2; continue; }
                        if (ic === innerQuote) innerQuote = null;
                        i++;
                        continue;
                    }
                    if (ic === "'" || ic === '"') innerQuote = ic;
                    else if (ic === '{') depth++;
                    else if (ic === '}') depth--;
                    i++;
                }
                if (depth !== 0) {
                    throw new SyntaxError('Unclosed string interpolation in Twig expression');
                }
                continue;
            }
            if (ch === quote) {
                quote = null;
            }
            i++;
        }
    }
    throw new SyntaxError(`Unclosed Twig delimiter (expected ${closeSeq})`);
}

/** Validate quotes and balanced `()`, `[]`, `{}` inside a Twig tag or print expression. */
function validateTwigExpr(expr, isProps = false) {
    const text = isProps ? expr.replace(/^[ \t]*##.*$/gm, '') : expr;
    const stack = [];
    const closeFor = { '(': ')', '[': ']', '{': '}' };
    let quote = null;

    for (let i = 0; i < text.length; i++) {
        const ch = text[i];
        if (quote) {
            if (ch === '\\') {
                i++;
                continue;
            }
            if (quote === '"' && ch === '#' && text[i + 1] === '{') {
                stack.push({ close: '}', resumeQuote: '"' });
                quote = null;
                i++;
                continue;
            }
            if (ch === quote) {
                quote = null;
            }
            continue;
        }
        if (ch === "'" || ch === '"') {
            quote = ch;
        } else if (ch === '(' || ch === '[' || ch === '{') {
            stack.push({ close: closeFor[ch], resumeQuote: null });
        } else if (ch === ')' || ch === ']' || ch === '}') {
            if (stack.length === 0 || stack.at(-1).close !== ch) {
                throw new SyntaxError(`Unbalanced '${ch}' in Twig expression`);
            }
            const frame = stack.pop();
            if (frame.resumeQuote) {
                quote = frame.resumeQuote;
            }
        }
    }
    if (quote !== null) {
        throw new SyntaxError('Unterminated string literal in Twig expression');
    }
    if (stack.length > 0) {
        throw new SyntaxError(`Unclosed delimiter in Twig expression (expected '${stack.at(-1).close}')`);
    }
}

/** Extract Twig variable identifiers referenced in a Twig expression (ignoring string literals and keywords). */
function extractTwigVars(expr) {
    const noStrings = expr.replace(/'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"/g, ' ');
    const vars = new Set();
    for (const match of noStrings.matchAll(/(?<![.\w])([A-Za-z_]\w*)\b/g)) {
        const name = match[1];
        if (!TWIG_KEYWORDS.has(name.toLowerCase())) {
            vars.add(name);
        }
    }
    return vars;
}

/** Scan an HTML/Twig-component opening tag body starting right after `<tagName`, returning `{ body, end }`. */
function scanHtmlTagBody(source, bodyStart) {
    let i = bodyStart;
    let quote = null;
    while (i < source.length) {
        if (source.startsWith('{#', i)) {
            const close = source.indexOf('#}', i + 2);
            if (close === -1) throw new SyntaxError('Unclosed Twig comment inside HTML tag');
            i = close + 2;
            continue;
        }
        if (source.startsWith('{%', i)) {
            i = scanTwigDelimiterEnd(source, i, '%}', false);
            continue;
        }
        if (source.startsWith('{{', i)) {
            i = scanTwigDelimiterEnd(source, i, '}}', false);
            continue;
        }
        const ch = source[i];
        if (quote) {
            if (ch === quote) {
                quote = null;
            }
            i++;
            continue;
        }
        if (ch === '"' || ch === "'") {
            quote = ch;
            i++;
            continue;
        }
        if (ch === '>') {
            return { body: source.slice(bodyStart, i), end: i + 1 };
        }
        i++;
    }
    throw new SyntaxError(quote ? 'Unterminated quoted attribute in HTML tag' : 'Unclosed HTML opening tag');
}

/** Parse attributes and embedded Twig directives inside an HTML opening tag body. */
function parseHtmlTagAttributes(body) {
    const attrs = [];
    const twigParts = [];
    let i = 0;

    while (i < body.length) {
        while (i < body.length && /\s/.test(body[i])) i++;
        if (i >= body.length) break;
        if (body[i] === '/' && (i + 1 >= body.length || /\s/.test(body[i + 1]))) {
            i++;
            continue;
        }
        if (body.startsWith('{#', i)) {
            const close = body.indexOf('#}', i + 2);
            if (close === -1) throw new SyntaxError('Unclosed Twig comment inside HTML tag');
            i = close + 2;
            continue;
        }
        if (body.startsWith('{%', i)) {
            const end = scanTwigDelimiterEnd(body, i, '%}', false);
            const inner = body.slice(i + 2, end - 2).replace(/^-|-$/g, '').trim();
            validateTwigExpr(inner, false);
            twigParts.push(normalizeSpace(inner));
            i = end;
            continue;
        }
        if (body.startsWith('{{', i)) {
            const end = scanTwigDelimiterEnd(body, i, '}}', false);
            const inner = body.slice(i + 2, end - 2).replace(/^-|-$/g, '').trim();
            validateTwigExpr(inner, false);
            twigParts.push(`{{ ${normalizeSpace(inner)} }}`);
            i = end;
            continue;
        }

        const nameMatch = /^[:@A-Za-z_][A-Za-z0-9_.:-]*/.exec(body.slice(i));
        if (!nameMatch) {
            i++;
            continue;
        }
        const name = nameMatch[0].toLowerCase();
        i += nameMatch[0].length;
        while (i < body.length && /\s/.test(body[i])) i++;
        let value = null;
        if (body[i] === '=') {
            i++;
            while (i < body.length && /\s/.test(body[i])) i++;
            if (body[i] === '"' || body[i] === "'") {
                const q = body[i++];
                const valStart = i;
                while (i < body.length) {
                    if (body.startsWith('{{', i)) {
                        i = scanTwigDelimiterEnd(body, i, '}}', false);
                        continue;
                    }
                    if (body.startsWith('{%', i)) {
                        i = scanTwigDelimiterEnd(body, i, '%}', false);
                        continue;
                    }
                    if (body[i] === q) break;
                    i++;
                }
                if (i >= body.length) {
                    throw new SyntaxError('Unterminated quoted attribute value');
                }
                value = body.slice(valStart, i);
                i++;
            } else {
                const valStart = i;
                while (i < body.length && !/[\s>]/.test(body[i])) {
                    if (body.startsWith('{{', i)) {
                        i = scanTwigDelimiterEnd(body, i, '}}', false);
                        continue;
                    }
                    if (body.startsWith('{%', i)) {
                        i = scanTwigDelimiterEnd(body, i, '%}', false);
                        continue;
                    }
                    i++;
                }
                value = body.slice(valStart, i);
            }
        }
        attrs.push({ name, value });
    }

    return { attrs, twigParts };
}

/** Format the enclosing Twig `if`/`elseif`/`else` guard stack into a canonical string. */
function formatGuardStack(controlStack) {
    const parts = [];
    for (const frame of controlStack) {
        if (frame.kind !== 'if') continue;
        if (frame.inElse) {
            parts.push(`else(${frame.prevConds.join(' || ')})`);
        } else if (frame.prevConds.length > 0) {
            parts.push(`elseif(${frame.cond};!${frame.prevConds.join('||')})`);
        } else {
            parts.push(`if(${frame.cond})`);
        }
    }
    return parts.join(' && ');
}

/** Iterate over Twig `{{ ... }}` and `{% ... %}` blocks embedded inside an HTML attribute value. */
function forEachTwigInAttr(value, { onPrint, onTag }) {
    let i = 0;
    while (i < value.length) {
        if (value.startsWith('{#', i)) {
            const close = value.indexOf('#}', i + 2);
            if (close === -1) throw new SyntaxError('Unclosed Twig comment inside attribute');
            i = close + 2;
            continue;
        }
        if (value.startsWith('{{', i)) {
            const end = scanTwigDelimiterEnd(value, i, '}}', false);
            const inner = value.slice(i + 2, end - 2).replace(/^-|-$/g, '').trim();
            onPrint?.(inner);
            i = end;
            continue;
        }
        if (value.startsWith('{%', i)) {
            const end = scanTwigDelimiterEnd(value, i, '%}', false);
            const inner = value.slice(i + 2, end - 2).replace(/^-|-$/g, '').trim();
            onTag?.(inner);
            i = end;
            continue;
        }
        i++;
    }
}

/** Extract `uxor_safe_url`/`uxor_safe_attributes`, `csrf_token(...)`, and Stimulus hash keys from a Twig expr. */
function collectTwigExprContracts(expr, { controllers, actions, uxorAttrs, safeFilters, csrfCalls }) {
    for (const match of expr.matchAll(/(['"])data-controller\1\s*:\s*/gi)) {
        const start = match.index + match[0].length;
        const val = readUntilTopLevel(expr, start, [',', '}']).text;
        controllers.push(`hash:${normalizeSpace(val)}`);
    }
    for (const match of expr.matchAll(/(['"])data-action\1\s*:\s*/gi)) {
        const start = match.index + match[0].length;
        const val = readUntilTopLevel(expr, start, [',', '}']).text;
        actions.push(`hash:${normalizeSpace(val)}`);
    }
    for (const match of expr.matchAll(/(['"])(data-uxor-[a-z0-9-]+-(?:value|target|outlet|param|class))\1\s*:\s*/gi)) {
        const name = match[2].toLowerCase();
        const start = match.index + match[0].length;
        const val = readUntilTopLevel(expr, start, [',', '}']).text;
        uxorAttrs.push(`hash:${name}=${normalizeSpace(val)}`);
    }
    for (const match of expr.matchAll(/\|\s*(uxor_safe_(?:url|attributes))\b/g)) {
        const name = match[1];
        let cursor = match.index + match[0].length;
        while (cursor < expr.length && /\s/.test(expr[cursor])) cursor++;
        if (expr[cursor] === '(') {
            const args = readBalancedDelim(expr, cursor, '(', ')').text;
            safeFilters.push(`${name}${normalizeSpace(args)}`);
        } else {
            safeFilters.push(name);
        }
    }
    for (const match of expr.matchAll(/\bcsrf_token\s*\(/g)) {
        const parenStart = match.index + match[0].length - 1;
        const args = readBalancedDelim(expr, parenStart, '(', ')').text;
        csrfCalls.push(`csrf_token${normalizeSpace(args)}`);
    }
}

/**
 * Extract the public documented surface of a Twig recipe template:
 * `{% props ... %}`, `{% block ... %}` names, `data-controller` and `data-action` attributes/entries,
 * `data-uxor-*-(value|target|outlet|param|class)` attributes/entries, `<form>` attributes and guards,
 * CSRF token/hidden-input/guard structure, and `uxor_safe_url`/`uxor_safe_attributes` contracts.
 * Throws a `SyntaxError` on malformed/unclosed Twig or HTML structures so callers fail closed.
 */
export function extractTwigSurface(source) {
    const props = [];
    const blocks = new Set();
    const controllers = [];
    const actions = [];
    const uxorAttrs = [];
    const safeFilters = [];
    const forms = [];
    const csrf = [];
    const csrfCalls = [];
    const setAssignments = [];
    const formGuardVars = new Set();
    const csrfGuardVars = new Set();
    const controlStack = [];

    const addVars = (targetSet, text) => {
        for (const v of extractTwigVars(text)) {
            targetSet.add(v);
        }
    };

    const handleTwigTag = (inner) => {
        const normalized = normalizeSpace(inner);
        const propsMatch = /^props\b([\s\S]*)$/.exec(inner);
        if (propsMatch) {
            validateTwigExpr(inner, true);
            const lines = propsMatch[1]
                .split('\n')
                .map((line) => normalizeSpace(line))
                .filter(Boolean);
            props.push(lines.join('\n'));
            return;
        }

        validateTwigExpr(inner, false);

        const blockMatch = /^block\s+([A-Za-z_]\w*)\b/.exec(inner);
        if (blockMatch) {
            blocks.add(blockMatch[1]);
        }

        if (/^if\b/.test(inner)) {
            const cond = normalizeSpace(inner.replace(/^if\b/, ''));
            controlStack.push({ kind: 'if', cond, prevConds: [], inElse: false });
        } else if (/^elseif\b/.test(inner)) {
            const top = controlStack.at(-1);
            if (!top || top.kind !== 'if' || top.inElse) {
                throw new SyntaxError('Unexpected Twig {% elseif %}');
            }
            top.prevConds.push(top.cond);
            top.cond = normalizeSpace(inner.replace(/^elseif\b/, ''));
        } else if (/^else\b/.test(inner)) {
            const top = controlStack.at(-1);
            if (!top || (top.kind !== 'if' && top.kind !== 'for') || top.inElse) {
                throw new SyntaxError('Unexpected Twig {% else %}');
            }
            if (top.kind === 'if') {
                top.prevConds.push(top.cond);
            }
            top.inElse = true;
        } else if (/^endif\b/.test(inner)) {
            const top = controlStack.at(-1);
            if (!top || top.kind !== 'if') {
                throw new SyntaxError('Unexpected Twig {% endif %}');
            }
            controlStack.pop();
        } else if (/^for\b/.test(inner)) {
            controlStack.push({ kind: 'for', inElse: false });
        } else if (/^endfor\b/.test(inner)) {
            const top = controlStack.at(-1);
            if (!top || top.kind !== 'for') {
                throw new SyntaxError('Unexpected Twig {% endfor %}');
            }
            controlStack.pop();
        }

        const setMatch = /^set\s+([A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)*)\s*=\s*([\s\S]+)$/.exec(inner);
        if (setMatch) {
            const lhsList = setMatch[1].split(',').map((name) => name.trim()).filter(Boolean);
            const rhs = normalizeSpace(setMatch[2]);
            setAssignments.push({ lhsList, rhs });
            if (/\buxor_safe_(?:url|attributes)\b/.test(rhs)) {
                safeFilters.push(`set:${lhsList.join(',')}=${rhs}`);
            }
        }

        collectTwigExprContracts(normalized, { controllers, actions, uxorAttrs, safeFilters, csrfCalls });
    };

    const handleTwigPrint = (inner) => {
        validateTwigExpr(inner, false);
        collectTwigExprContracts(inner, { controllers, actions, uxorAttrs, safeFilters, csrfCalls });
    };

    let i = 0;
    while (i < source.length) {
        if (source.startsWith('{#', i)) {
            const close = source.indexOf('#}', i + 2);
            if (close === -1) throw new SyntaxError('Unclosed Twig comment');
            i = close + 2;
            continue;
        }
        if (source.startsWith('{%', i)) {
            const peek = source.slice(i + 2, i + 16).replace(/^-/, '').trimStart();
            const isProps = /^props\b/.test(peek);
            const end = scanTwigDelimiterEnd(source, i, '%}', isProps);
            const inner = source.slice(i + 2, end - 2).replace(/^-|-$/g, '').trim();
            handleTwigTag(inner);
            i = end;
            continue;
        }
        if (source.startsWith('{{', i)) {
            const end = scanTwigDelimiterEnd(source, i, '}}', false);
            const inner = source.slice(i + 2, end - 2).replace(/^-|-$/g, '').trim();
            handleTwigPrint(inner);
            i = end;
            continue;
        }
        if (source[i] === '<' && /[A-Za-z]/.test(source[i + 1] ?? '')) {
            const tagNameMatch = /^<([A-Za-z][A-Za-z0-9_:-]*)(?=[\s/>{]|$)/.exec(source.slice(i));
            if (tagNameMatch) {
                const tagName = tagNameMatch[1].toLowerCase();
                const { body, end } = scanHtmlTagBody(source, i + tagNameMatch[0].length);
                const { attrs, twigParts } = parseHtmlTagAttributes(body);

                // Extract Twig expressions inside attribute values and top-level tag directives.
                for (const attr of attrs) {
                    if (attr.value !== null) {
                        forEachTwigInAttr(attr.value, {
                            onPrint: (inner) => handleTwigPrint(inner),
                            onTag: (inner) => {
                                validateTwigExpr(inner, false);
                                collectTwigExprContracts(inner, { controllers, actions, uxorAttrs, safeFilters, csrfCalls });
                            },
                        });
                    }
                    if (attr.name === 'data-controller' && attr.value !== null) {
                        controllers.push(`attr:${normalizeSpace(attr.value)}`);
                    } else if (attr.name === 'data-action' && attr.value !== null) {
                        actions.push(`attr:${normalizeSpace(attr.value)}`);
                    } else if (/^data-uxor-[a-z0-9-]+-(?:value|target|outlet|param|class)$/.test(attr.name)) {
                        uxorAttrs.push(
                            attr.value === null ? `attr:${attr.name}` : `attr:${attr.name}=${normalizeSpace(attr.value)}`,
                        );
                    }
                }
                for (const part of twigParts) {
                    collectTwigExprContracts(part, { controllers, actions, uxorAttrs, safeFilters, csrfCalls });
                }

                const guard = formatGuardStack(controlStack);
                if (tagName === 'form') {
                    const kept = [];
                    for (const attr of attrs) {
                        if (
                            FORM_SECURITY_ATTRS.has(attr.name)
                            || attr.name.startsWith('data-turbo')
                            || attr.name.startsWith('data-uxor-')
                        ) {
                            const formatted = attr.value === null ? attr.name : `${attr.name}=${normalizeSpace(attr.value)}`;
                            kept.push(formatted);
                            if (attr.value !== null) {
                                forEachTwigInAttr(attr.value, {
                                    onPrint: (inner) => addVars(formGuardVars, inner),
                                    onTag: (inner) => addVars(formGuardVars, inner),
                                });
                            }
                        }
                    }
                    for (const part of twigParts) {
                        kept.push(`twig:${part}`);
                        addVars(formGuardVars, part);
                    }
                    kept.sort();
                    if (guard) {
                        addVars(formGuardVars, guard);
                    }
                    forms.push(`form[${guard}]<${kept.join(' ')}>`);
                } else if (tagName === 'input') {
                    const typeAttr = attrs.find((a) => a.name === 'type');
                    const nameAttr = attrs.find((a) => a.name === 'name');
                    const valueAttr = attrs.find((a) => a.name === 'value');
                    const ctrlAttr = attrs.find((a) => a.name === 'data-controller');
                    const isHidden = typeAttr?.value !== null && typeAttr?.value?.trim().toLowerCase() === 'hidden';
                    const isCsrf = /csrf|token/i.test(
                        `${nameAttr?.value ?? ''} ${valueAttr?.value ?? ''} ${ctrlAttr?.value ?? ''}`,
                    );
                    if (isHidden || isCsrf) {
                        const kept = [];
                        for (const attr of attrs) {
                            if (
                                attr.name === 'type'
                                || attr.name === 'name'
                                || attr.name === 'value'
                                || attr.name === 'data-controller'
                                || attr.name === 'data-action'
                                || attr.name.startsWith('data-uxor-')
                            ) {
                                kept.push(attr.value === null ? attr.name : `${attr.name}=${normalizeSpace(attr.value)}`);
                            }
                        }
                        for (const part of twigParts) {
                            kept.push(`twig:${part}`);
                        }
                        kept.sort();
                        const summary = `input[${guard}]<${kept.join(' ')}>`;
                        if (isHidden) {
                            forms.push(summary);
                            for (const item of kept) addVars(formGuardVars, item);
                            if (guard) addVars(formGuardVars, guard);
                        }
                        if (isCsrf) {
                            csrf.push(summary);
                            for (const item of kept) addVars(csrfGuardVars, item);
                            if (guard) addVars(csrfGuardVars, guard);
                        }
                    }
                }

                i = end;
                continue;
            }
        }
        i++;
    }

    if (controlStack.length > 0) {
        throw new SyntaxError(`Unclosed Twig control block ({% ${controlStack.at(-1).kind} %})`);
    }

    // Transitive closure of `{% set %}` assignments feeding `<form>` / hidden inputs or CSRF guards.
    const resolveTrackedSets = (varSet) => {
        const tracked = [];
        const seen = new Set();
        let grew = true;
        while (grew) {
            grew = false;
            for (let idx = 0; idx < setAssignments.length; idx++) {
                if (seen.has(idx)) continue;
                const { lhsList, rhs } = setAssignments[idx];
                if (lhsList.some((name) => varSet.has(name))) {
                    seen.add(idx);
                    tracked.push(`set:${lhsList.join(',')}=${rhs}`);
                    const beforeSize = varSet.size;
                    addVars(varSet, rhs);
                    if (varSet.size > beforeSize) grew = true;
                }
            }
        }
        return tracked;
    };

    forms.push(...resolveTrackedSets(formGuardVars));
    for (const call of csrfCalls) {
        csrf.push(call);
        addVars(csrfGuardVars, call);
    }
    csrf.push(...resolveTrackedSets(csrfGuardVars));

    controllers.sort();
    actions.sort();
    uxorAttrs.sort();
    safeFilters.sort();
    forms.sort();
    csrf.sort();

    return {
        props,
        blocks: [...blocks].sort(),
        controllers,
        actions,
        uxorAttrs,
        safeFilters,
        forms,
        csrf,
    };
}

// --- JavaScript tokenizer and class/export surface extraction ---

const REGEX_PREFIX_KEYWORDS = new Set([
    'return', 'case', 'throw', 'in', 'instanceof', 'typeof', 'void', 'delete',
    'new', 'yield', 'await', 'of', 'else', 'do',
]);

const MULTI_CHAR_PUNCTS = [
    '>>>=', '===', '!==', '>>>', '<<=', '>>=', '**=', '&&=', '||=', '??=',
    '...', '=>', '?.', '??', '&&', '||', '<=', '>=', '==', '!=', '++', '--',
    '**', '<<', '>>', '+=', '-=', '*=', '/=', '%=', '&=', '|=', '^=',
];

const JS_CONTINUATION_PREV = new Set([
    '=', '+', '-', '*', '/', '%', '**', '&&', '||', '??', '?', ':', ',', '.', '?.', '=>',
    '!', '~', '&', '|', '^', '<<', '>>', '>>>', '==', '!=', '===', '!==', '<', '>', '<=', '>=',
    '+=', '-=', '*=', '/=', '%=', '**=', '&&=', '||=', '??=', '&=', '|=', '^=', '<<=', '>>=', '>>>=',
    'typeof', 'void', 'delete', 'new', 'await', 'in', 'instanceof',
]);

const JS_CONTINUATION_NEXT = new Set([
    '.', '?.', '?', ':', ',', '&&', '||', '??', '=>', '===', '!==', '==', '!=',
    '<=', '>=', '<', '>', 'in', 'instanceof',
]);

/**
 * Lexical tokenizer for modern ES modules (handles comments, strings, nested template literals `${...}`,
 * regex literals, private `#identifiers`, and validates full delimiter balance).
 * Throws `SyntaxError` on unterminated literals/comments or unbalanced delimiters so callers fail closed.
 */
function tokenizeJs(source) {
    const tokens = [];
    const pairs = new Map();
    const delimStack = [];
    const templateBraceDepths = [];
    let braceDepth = 0;
    let i = 0;
    let line = 1;

    if (source.startsWith('#!')) {
        while (i < source.length && source[i] !== '\n') i++;
    }

    const scanTemplatePart = (startQuoteIndex, isHead) => {
        const startLine = line;
        let idx = startQuoteIndex + 1;
        while (idx < source.length) {
            const ch = source[idx];
            if (ch === '\\') {
                if (source[idx + 1] === '\n') line++;
                idx += 2;
                continue;
            }
            if (ch === '`') {
                const value = source.slice(startQuoteIndex, idx + 1);
                tokens.push({ type: isHead ? 'template' : 'template_tail', value, line: startLine });
                return idx + 1;
            }
            if (ch === '$' && source[idx + 1] === '{') {
                const value = source.slice(startQuoteIndex, idx + 2);
                tokens.push({ type: isHead ? 'template_head' : 'template_middle', value, line: startLine });
                templateBraceDepths.push(braceDepth);
                braceDepth++;
                return idx + 2;
            }
            if (ch === '\n') line++;
            idx++;
        }
        throw new SyntaxError('Unterminated template literal');
    };

    const canStartRegex = (prev) => {
        if (!prev) return true;
        if (prev.type === 'template_head' || prev.type === 'template_middle') return true;
        if (prev.type === 'ident') return REGEX_PREFIX_KEYWORDS.has(prev.value);
        if (prev.type === 'punct') {
            return prev.value !== ')' && prev.value !== ']' && prev.value !== '++' && prev.value !== '--';
        }
        return false;
    };

    while (i < source.length) {
        const ch = source[i];
        const next = source[i + 1];

        if (/\s/.test(ch)) {
            if (ch === '\n') line++;
            i++;
            continue;
        }
        if (ch === '/' && next === '/') {
            i += 2;
            while (i < source.length && source[i] !== '\n') i++;
            continue;
        }
        if (ch === '/' && next === '*') {
            i += 2;
            let closed = false;
            while (i < source.length) {
                if (source[i] === '*' && source[i + 1] === '/') {
                    i += 2;
                    closed = true;
                    break;
                }
                if (source[i] === '\n') line++;
                i++;
            }
            if (!closed) throw new SyntaxError('Unterminated block comment');
            continue;
        }
        if (ch === "'" || ch === '"') {
            const start = i;
            const startLine = line;
            const quote = ch;
            i++;
            let closed = false;
            while (i < source.length) {
                const c = source[i];
                if (c === '\\') {
                    if (source[i + 1] === '\n') line++;
                    i += 2;
                    continue;
                }
                if (c === '\n') {
                    throw new SyntaxError('Unterminated string literal');
                }
                i++;
                if (c === quote) {
                    closed = true;
                    break;
                }
            }
            if (!closed) throw new SyntaxError('Unterminated string literal');
            tokens.push({ type: 'string', value: source.slice(start, i), line: startLine });
            continue;
        }
        if (ch === '`') {
            i = scanTemplatePart(i, true);
            continue;
        }
        if (ch === '/' && canStartRegex(tokens.at(-1))) {
            const start = i;
            const startLine = line;
            i++;
            let inClass = false;
            let closed = false;
            while (i < source.length) {
                const c = source[i];
                if (c === '\\') {
                    if (i + 1 >= source.length || source[i + 1] === '\n') {
                        throw new SyntaxError('Unterminated regex literal');
                    }
                    i += 2;
                    continue;
                }
                if (c === '\n') throw new SyntaxError('Unterminated regex literal');
                if (c === '[') inClass = true;
                else if (c === ']') inClass = false;
                else if (c === '/' && !inClass) {
                    i++;
                    closed = true;
                    break;
                }
                i++;
            }
            if (!closed) throw new SyntaxError('Unterminated regex literal');
            while (i < source.length && /[A-Za-z]/.test(source[i])) i++;
            tokens.push({ type: 'regex', value: source.slice(start, i), line: startLine });
            continue;
        }
        if (ch === '}' && templateBraceDepths.length > 0 && braceDepth - 1 === templateBraceDepths.at(-1)) {
            templateBraceDepths.pop();
            braceDepth--;
            i = scanTemplatePart(i, false);
            continue;
        }
        if (ch === '#' && /[A-Za-z_$]/.test(next ?? '')) {
            const m = /^#[A-Za-z_$][\w$]*/.exec(source.slice(i));
            tokens.push({ type: 'private', value: m[0], line });
            i += m[0].length;
            continue;
        }
        if (/[A-Za-z_$]/.test(ch)) {
            const m = /^[A-Za-z_$][\w$]*/.exec(source.slice(i));
            tokens.push({ type: 'ident', value: m[0], line });
            i += m[0].length;
            continue;
        }
        if (/\d/.test(ch) || (ch === '.' && /\d/.test(next ?? ''))) {
            const m = /^(?:0[xX][\da-fA-F_]+n?|0[bB][01_]+n?|0[oO][0-7_]+n?|(?:\d[\d_]*(?:\.[\d_]*)?|\.\d[\d_]*)(?:[eE][+-]?[\d_]+)?n?)/.exec(source.slice(i));
            tokens.push({ type: 'number', value: m[0], line });
            i += m[0].length;
            continue;
        }

        let matched = null;
        for (const op of MULTI_CHAR_PUNCTS) {
            if (source.startsWith(op, i)) {
                matched = op;
                break;
            }
        }
        const value = matched ?? ch;
        const tokIdx = tokens.length;
        tokens.push({ type: 'punct', value, line });
        i += value.length;

        if (value === '(' || value === '[' || value === '{') {
            if (value === '{') braceDepth++;
            delimStack.push({ open: value, index: tokIdx });
        } else if (value === ')' || value === ']' || value === '}') {
            const expected = value === ')' ? '(' : value === ']' ? '[' : '{';
            const top = delimStack.pop();
            if (!top || top.open !== expected) {
                throw new SyntaxError(`Unbalanced delimiter '${value}'`);
            }
            if (value === '}') braceDepth--;
            pairs.set(top.index, tokIdx);
        }
    }

    if (templateBraceDepths.length > 0) {
        throw new SyntaxError('Unclosed template interpolation');
    }
    if (delimStack.length > 0) {
        throw new SyntaxError(`Unclosed delimiter '${delimStack.at(-1).open}'`);
    }

    return { tokens, pairs };
}

/** Format a slice of JS tokens canonically (ignoring layout whitespace and trailing commas before `)`/`]`/`}`). */
function formatJsTokens(slice) {
    const filtered = [];
    for (let i = 0; i < slice.length; i++) {
        const tok = slice[i];
        const next = slice[i + 1];
        if (tok.type === 'punct' && tok.value === ',' && next && next.type === 'punct' && (next.value === ')' || next.value === ']' || next.value === '}')) {
            continue;
        }
        filtered.push(tok);
    }

    let out = '';
    let prev = null;
    for (const curr of filtered) {
        if (prev && jsNeedsSpace(prev, curr)) {
            out += ' ';
        }
        out += curr.value;
        prev = curr;
    }
    return out;
}

function jsNeedsSpace(prev, curr) {
    const p = prev.value;
    const c = curr.value;
    if (prev.type === 'template_head' || prev.type === 'template_middle' || curr.type === 'template_middle' || curr.type === 'template_tail') {
        return false;
    }
    if (curr.type === 'punct' && [')', ']', ',', ';', ':', '.', '?.', '++', '--'].includes(c)) {
        return false;
    }
    if (prev.type === 'punct' && ['(', '[', '.', '?.', '...', '!', '~'].includes(p)) {
        return false;
    }
    if (curr.type === 'punct' && c === '(') {
        if (prev.type === 'ident' && !['if', 'for', 'while', 'switch', 'catch', 'return', 'typeof', 'void', 'delete', 'new', 'await', 'yield', 'in', 'of', 'case'].includes(p)) {
            return false;
        }
        if (prev.type === 'private' || (prev.type === 'punct' && (p === ')' || p === ']' || p === '*'))) {
            return false;
        }
    }
    if (curr.type === 'punct' && c === '[' && (prev.type === 'ident' || prev.type === 'private' || (prev.type === 'punct' && (p === ')' || p === ']')))) {
        return false;
    }
    if (prev.type === 'punct' && p === '*' && (curr.type === 'ident' || curr.type === 'private' || (curr.type === 'punct' && curr.value === '['))) {
        return false;
    }
    return true;
}

/** Summarize an initializer token slice for an exported constant or class field, omitting complex bodies. */
function summarizeJsInitializer(initTokens, pairsOffset, pairs, includeLiteralsAndCollections = false) {
    if (initTokens.length === 0) return '';
    if (initTokens.length === 1) {
        const t = initTokens[0];
        if (
            t.type === 'string'
            || t.type === 'number'
            || t.type === 'template'
            || (t.type === 'ident' && ['true', 'false', 'null', 'undefined'].includes(t.value))
        ) {
            return ` = ${t.value}`;
        }
    }
    // Arrow function: `[async] (params) => ...` or `[async] param => ...`
    let idx = 0;
    const isAsync = initTokens[idx]?.type === 'ident' && initTokens[idx].value === 'async';
    if (isAsync) idx++;
    if (initTokens[idx]?.type === 'punct' && initTokens[idx].value === '(') {
        const closeParenGlobal = pairs.get(pairsOffset + idx);
        if (closeParenGlobal !== undefined) {
            const closeParenLocal = closeParenGlobal - pairsOffset;
            if (initTokens[closeParenLocal + 1]?.type === 'punct' && initTokens[closeParenLocal + 1].value === '=>') {
                const params = formatJsTokens(initTokens.slice(idx, closeParenLocal + 1));
                return ` = ${isAsync ? 'async ' : ''}${params} =>`;
            }
        }
    } else if (initTokens[idx]?.type === 'ident' && initTokens[idx + 1]?.type === 'punct' && initTokens[idx + 1].value === '=>') {
        return ` = ${isAsync ? 'async ' : ''}(${initTokens[idx].value}) =>`;
    }
    // Function expression: `[async] function [*][name](params) { ... }`
    if (initTokens[idx]?.type === 'ident' && initTokens[idx].value === 'function') {
        let cur = idx + 1;
        let gen = false;
        if (initTokens[cur]?.type === 'punct' && initTokens[cur].value === '*') { gen = true; cur++; }
        if (initTokens[cur]?.type === 'ident') cur++;
        if (initTokens[cur]?.type === 'punct' && initTokens[cur].value === '(') {
            const closeParenGlobal = pairs.get(pairsOffset + cur);
            if (closeParenGlobal !== undefined) {
                const closeParenLocal = closeParenGlobal - pairsOffset;
                const params = formatJsTokens(initTokens.slice(cur, closeParenLocal + 1));
                return ` = ${isAsync ? 'async ' : ''}function${gen ? '*' : ''}${params}`;
            }
        }
    }
    if (includeLiteralsAndCollections) {
        const first = initTokens[0];
        if (first.type === 'punct' && (first.value === '{' || first.value === '[')) {
            const closeGlobal = pairs.get(pairsOffset);
            if (closeGlobal === pairsOffset + initTokens.length - 1) {
                return ` = ${formatJsTokens(initTokens)}`;
            }
        }
    }
    return '';
}

/** Consume an expression until statement end (`;` or ASI newline at depth 0), stopping before `limit`. */
function consumeJsStatementExpr(tokens, pairs, start, limit) {
    let i = start;
    while (i < limit) {
        const tok = tokens[i];
        if (tok.type === 'punct' && tok.value === ';') {
            break;
        }
        if (i > start && tok.line > tokens[i - 1].line) {
            const prev = tokens[i - 1];
            const prevContinues = (prev.type === 'punct' || prev.type === 'ident') && JS_CONTINUATION_PREV.has(prev.value);
            const currContinues = (tok.type === 'punct' || tok.type === 'ident') && JS_CONTINUATION_NEXT.has(tok.value);
            if (!prevContinues && !currContinues) {
                break;
            }
        }
        if (tok.type === 'punct' && (tok.value === '(' || tok.value === '[' || tok.value === '{')) {
            const close = pairs.get(i);
            if (close === undefined || close >= limit) {
                throw new SyntaxError(`Unbalanced '${tok.value}' in JS statement`);
            }
            i = close + 1;
            continue;
        }
        i++;
    }
    return i;
}

/**
 * Extract public members from a JS class body `{ ... }` (excluding `#private` and `_`-prefixed helpers
 * and method bodies). Returns `{ stimulusStatics, members }`.
 */
function extractClassMembers(tokens, pairs, openBraceIdx) {
    const closeBraceIdx = pairs.get(openBraceIdx);
    if (closeBraceIdx === undefined) {
        throw new SyntaxError('Unclosed JS class body');
    }

    const stimulusStatics = { values: [], targets: [], outlets: [], classes: [] };
    const members = [];
    let i = openBraceIdx + 1;

    while (i < closeBraceIdx) {
        if (tokens[i].type === 'punct' && tokens[i].value === ';') {
            i++;
            continue;
        }

        // Static initialization block: `static { ... }`
        if (
            tokens[i].type === 'ident' && tokens[i].value === 'static'
            && tokens[i + 1]?.type === 'punct' && tokens[i + 1].value === '{'
        ) {
            const endBlock = pairs.get(i + 1);
            if (endBlock === undefined || endBlock >= closeBraceIdx) {
                throw new SyntaxError('Unclosed static initialization block');
            }
            i = endBlock + 1;
            continue;
        }

        const isModifierFollowedByName = (idx, allowNewline = true) => {
            const next = tokens[idx + 1];
            if (!next || idx + 1 >= closeBraceIdx) return false;
            if (!allowNewline && next.line !== tokens[idx].line) return false;
            if (next.type === 'punct' && ['(', '=', ';', '}'].includes(next.value)) return false;
            return true;
        };

        let isStatic = false;
        let isAsync = false;
        let isGenerator = false;
        let accessor = '';

        if (tokens[i].type === 'ident' && tokens[i].value === 'static' && isModifierFollowedByName(i, true)) {
            isStatic = true;
            i++;
        }
        if (tokens[i]?.type === 'ident' && tokens[i].value === 'async' && isModifierFollowedByName(i, false)) {
            isAsync = true;
            i++;
        }
        if (tokens[i]?.type === 'punct' && tokens[i].value === '*') {
            isGenerator = true;
            i++;
        }
        if (
            !isAsync && !isGenerator
            && tokens[i]?.type === 'ident' && (tokens[i].value === 'get' || tokens[i].value === 'set')
            && isModifierFollowedByName(i, true)
        ) {
            accessor = tokens[i].value;
            i++;
        }

        const nameTok = tokens[i];
        if (!nameTok || i >= closeBraceIdx) {
            throw new SyntaxError('Unexpected end of JS class member');
        }
        let name;
        let isPrivate = false;
        if (nameTok.type === 'private') {
            name = nameTok.value;
            isPrivate = true;
            i++;
        } else if (nameTok.type === 'ident') {
            name = nameTok.value;
            isPrivate = name.startsWith('_');
            i++;
        } else if (nameTok.type === 'string' || nameTok.type === 'number') {
            name = nameTok.value;
            i++;
        } else if (nameTok.type === 'punct' && nameTok.value === '[') {
            const closeBracket = pairs.get(i);
            if (closeBracket === undefined || closeBracket >= closeBraceIdx) {
                throw new SyntaxError('Unclosed computed class member name');
            }
            name = formatJsTokens(tokens.slice(i, closeBracket + 1));
            i = closeBracket + 1;
        } else {
            throw new SyntaxError(`Unexpected token '${nameTok.value}' in JS class body`);
        }

        // Method / getter / setter
        if (tokens[i]?.type === 'punct' && tokens[i].value === '(') {
            const closeParen = pairs.get(i);
            if (closeParen === undefined || closeParen >= closeBraceIdx) {
                throw new SyntaxError('Unclosed method parameter list');
            }
            const bodyOpen = closeParen + 1;
            if (tokens[bodyOpen]?.type !== 'punct' || tokens[bodyOpen].value !== '{') {
                throw new SyntaxError(`Expected '{' after method signature '${name}'`);
            }
            const bodyClose = pairs.get(bodyOpen);
            if (bodyClose === undefined || bodyClose >= closeBraceIdx) {
                throw new SyntaxError(`Unclosed method body for '${name}'`);
            }
            if (!isPrivate) {
                const params = formatJsTokens(tokens.slice(i, closeParen + 1));
                const prefix = [
                    isStatic ? 'static' : '',
                    isAsync ? 'async' : '',
                    accessor,
                    `${isGenerator ? '*' : ''}${name}`,
                ].filter(Boolean).join(' ');
                members.push(`${prefix}${params}`);
            }
            i = bodyClose + 1;
            continue;
        }

        // Class field (`field = init;` or `field;`)
        if (isAsync || isGenerator || accessor) {
            throw new SyntaxError(`Invalid modifiers on class field '${name}'`);
        }

        let initStart = i;
        let initEnd = i;
        if (tokens[i]?.type === 'punct' && tokens[i].value === '=') {
            i++;
            initStart = i;
            initEnd = consumeJsStatementExpr(tokens, pairs, initStart, closeBraceIdx);
            i = initEnd;
        } else if (tokens[i] && !(tokens[i].type === 'punct' && tokens[i].value === ';') && tokens[i].line === nameTok.line && i < closeBraceIdx) {
            throw new SyntaxError(`Unexpected token '${tokens[i].value}' after class field '${name}'`);
        }
        if (tokens[i]?.type === 'punct' && tokens[i].value === ';') {
            i++;
        }

        if (!isPrivate) {
            const initSlice = tokens.slice(initStart, initEnd);
            if (isStatic && Object.hasOwn(stimulusStatics, name)) {
                stimulusStatics[name].push(formatJsTokens(initSlice));
            } else {
                const summary = summarizeJsInitializer(initSlice, initStart, pairs, isStatic);
                members.push(`${isStatic ? 'static ' : ''}${name}${summary}`);
            }
        }
    }

    return { stimulusStatics, members };
}

/** Find a class header starting at `classIdx` (`class [Name] [extends Expr] { ... }`). */
function readClassDeclaration(tokens, pairs, classIdx) {
    let cur = classIdx + 1;
    let name = null;
    if (tokens[cur]?.type === 'ident' && tokens[cur].value !== 'extends') {
        name = tokens[cur].value;
        cur++;
    }
    let braceIdx = cur;
    while (braceIdx < tokens.length) {
        if (tokens[braceIdx].type === 'punct' && tokens[braceIdx].value === '{') {
            break;
        }
        if (tokens[braceIdx].type === 'punct' && (tokens[braceIdx].value === '(' || tokens[braceIdx].value === '[')) {
            const close = pairs.get(braceIdx);
            if (close === undefined) throw new SyntaxError('Unbalanced class extends expression');
            braceIdx = close + 1;
            continue;
        }
        braceIdx++;
    }
    if (braceIdx >= tokens.length || tokens[braceIdx].value !== '{') {
        throw new SyntaxError('Missing class body');
    }
    const closeBraceIdx = pairs.get(braceIdx);
    if (closeBraceIdx === undefined) {
        throw new SyntaxError('Unclosed class body');
    }
    const header = formatJsTokens(tokens.slice(classIdx, braceIdx));
    return { name, header, openBraceIdx: braceIdx, closeBraceIdx };
}

/**
 * Extract the public documented surface of a Stimulus controller (`assets/controllers/*.js`):
 * `static values`, `static targets`, `static outlets`, `static classes`, dispatched custom event names,
 * and public method/member signatures on exported controller classes.
 */
export function extractControllerSurface(source) {
    if (!source.trim()) {
        return { values: [], targets: [], outlets: [], classes: [], events: [], actions: [] };
    }
    const { tokens, pairs } = tokenizeJs(source);
    const statics = { values: [], targets: [], outlets: [], classes: [] };
    const actions = [];
    const topLevelClasses = new Map();
    const exportedClasses = [];
    const exportedNames = new Set();

    // Walk top-level statements to collect classes and exports.
    let i = 0;
    while (i < tokens.length) {
        const tok = tokens[i];
        if (tok.type === 'ident' && tok.value === 'export') {
            let cur = i + 1;
            let isDefault = false;
            if (tokens[cur]?.type === 'ident' && tokens[cur].value === 'default') {
                isDefault = true;
                cur++;
            }
            if (tokens[cur]?.type === 'ident' && tokens[cur].value === 'class') {
                const cls = readClassDeclaration(tokens, pairs, cur);
                exportedClasses.push(cls);
                i = cls.closeBraceIdx + 1;
                continue;
            }
            if (isDefault && tokens[cur]?.type === 'ident' && tokens[cur].value !== 'function' && tokens[cur].value !== 'async') {
                const end = consumeJsStatementExpr(tokens, pairs, cur, tokens.length);
                if (end === cur + 1) {
                    exportedNames.add(tokens[cur].value);
                }
                i = tokens[end]?.value === ';' ? end + 1 : end;
                continue;
            }
            if (!isDefault && tokens[cur]?.type === 'punct' && tokens[cur].value === '{') {
                const close = pairs.get(cur);
                const nextAfter = tokens[close + 1];
                if (!(nextAfter?.type === 'ident' && nextAfter.value === 'from')) {
                    for (let j = cur + 1; j < close; j++) {
                        if (tokens[j].type === 'ident') {
                            if (tokens[j].value === 'as') { j++; continue; }
                            exportedNames.add(tokens[j].value);
                        }
                    }
                }
                i = close + 1;
                continue;
            }
        }
        if (tok.type === 'ident' && tok.value === 'class') {
            const cls = readClassDeclaration(tokens, pairs, i);
            if (cls.name) topLevelClasses.set(cls.name, cls);
            i = cls.closeBraceIdx + 1;
            continue;
        }
        if (tok.type === 'punct' && (tok.value === '{' || tok.value === '(' || tok.value === '[')) {
            i = (pairs.get(i) ?? i) + 1;
            continue;
        }
        i++;
    }

    for (const name of exportedNames) {
        if (topLevelClasses.has(name)) {
            exportedClasses.push(topLevelClasses.get(name));
        }
    }
    const classesToInspect = exportedClasses.length > 0 ? exportedClasses : [...topLevelClasses.values()];
    for (const cls of classesToInspect) {
        const { stimulusStatics, members } = extractClassMembers(tokens, pairs, cls.openBraceIdx);
        for (const key of Object.keys(statics)) {
            statics[key].push(...stimulusStatics[key]);
        }
        actions.push(...members);
    }

    for (const key of Object.keys(statics)) {
        statics[key].sort();
    }

    const events = new Set();
    for (let idx = 0; idx < tokens.length; idx++) {
        if (
            tokens[idx].type === 'ident' && tokens[idx].value === 'this'
            && tokens[idx + 1]?.type === 'punct' && tokens[idx + 1].value === '.'
            && tokens[idx + 2]?.type === 'ident' && tokens[idx + 2].value === 'dispatch'
            && tokens[idx + 3]?.type === 'punct' && tokens[idx + 3].value === '('
        ) {
            const closeParen = pairs.get(idx + 3);
            const argEnd = findFirstTopLevelComma(tokens, pairs, idx + 4, closeParen);
            events.add(`dispatch:${formatJsTokens(tokens.slice(idx + 4, argEnd))}`);
        }
        if (
            tokens[idx].type === 'ident' && tokens[idx].value === 'new'
            && tokens[idx + 1]?.type === 'ident' && tokens[idx + 1].value === 'CustomEvent'
            && tokens[idx + 2]?.type === 'punct' && tokens[idx + 2].value === '('
        ) {
            const closeParen = pairs.get(idx + 2);
            const argEnd = findFirstTopLevelComma(tokens, pairs, idx + 3, closeParen);
            events.add(`custom:${formatJsTokens(tokens.slice(idx + 3, argEnd))}`);
        }
    }

    return {
        values: statics.values,
        targets: statics.targets,
        outlets: statics.outlets,
        classes: statics.classes,
        events: [...events].sort(),
        actions: [...new Set(actions)].sort(),
    };
}

function findFirstTopLevelComma(tokens, pairs, start, end) {
    let i = start;
    while (i < end) {
        const tok = tokens[i];
        if (tok.type === 'punct' && tok.value === ',') {
            return i;
        }
        if (tok.type === 'punct' && (tok.value === '(' || tok.value === '[' || tok.value === '{')) {
            i = (pairs.get(i) ?? i) + 1;
            continue;
        }
        i++;
    }
    return end;
}

/**
 * Extract the public exported declarations and exported class public members of a shared JS module (`assets/lib/*.js`).
 */
export function extractModuleExportsSurface(source) {
    if (!source.trim()) {
        return { exports: [] };
    }
    const { tokens, pairs } = tokenizeJs(source);
    const exportsSet = new Set();
    const localClasses = new Map();
    const localFunctions = new Map();

    const recordClassExport = (prefix, cls) => {
        exportsSet.add(`${prefix}${cls.header}`);
        const classLabel = cls.name ?? 'default';
        const { stimulusStatics, members } = extractClassMembers(tokens, pairs, cls.openBraceIdx);
        for (const [key, vals] of Object.entries(stimulusStatics)) {
            for (const val of vals) {
                exportsSet.add(`${classLabel}::static ${key} = ${val}`);
            }
        }
        for (const sig of members) {
            exportsSet.add(`${classLabel}::${sig}`);
        }
    };

    const readFunctionDecl = (startIdx) => {
        let cur = startIdx;
        let isAsync = false;
        if (tokens[cur]?.type === 'ident' && tokens[cur].value === 'async') {
            isAsync = true;
            cur++;
        }
        if (tokens[cur]?.type !== 'ident' || tokens[cur].value !== 'function') {
            return null;
        }
        cur++;
        let isGen = false;
        if (tokens[cur]?.type === 'punct' && tokens[cur].value === '*') {
            isGen = true;
            cur++;
        }
        let name = null;
        if (tokens[cur]?.type === 'ident') {
            name = tokens[cur].value;
            cur++;
        }
        if (tokens[cur]?.type !== 'punct' || tokens[cur].value !== '(') {
            throw new SyntaxError('Expected parameter list in function declaration');
        }
        const closeParen = pairs.get(cur);
        const bodyOpen = closeParen + 1;
        if (tokens[bodyOpen]?.type !== 'punct' || tokens[bodyOpen].value !== '{') {
            throw new SyntaxError('Expected function body');
        }
        const bodyClose = pairs.get(bodyOpen);
        const params = formatJsTokens(tokens.slice(cur, closeParen + 1));
        const sig = `${isAsync ? 'async ' : ''}function${isGen ? '*' : ''}${name ? ` ${name}` : ''}${params}`;
        return { name, sig, end: bodyClose + 1 };
    };

    // First pass: record non-exported top-level classes/functions for indirect `export { Foo }` / `export default Foo`.
    for (let i = 0; i < tokens.length; ) {
        const tok = tokens[i];
        if (tok.type === 'ident' && tok.value === 'export') {
            i++;
            if (tokens[i]?.type === 'ident' && tokens[i].value === 'default') i++;
            if (tokens[i]?.type === 'ident' && tokens[i].value === 'class') {
                const cls = readClassDeclaration(tokens, pairs, i);
                i = cls.closeBraceIdx + 1;
                continue;
            }
            const fn = readFunctionDecl(i);
            if (fn) { i = fn.end; continue; }
            continue;
        }
        if (tok.type === 'ident' && tok.value === 'class') {
            const cls = readClassDeclaration(tokens, pairs, i);
            if (cls.name) localClasses.set(cls.name, cls);
            i = cls.closeBraceIdx + 1;
            continue;
        }
        if (
            (tok.type === 'ident' && tok.value === 'function')
            || (tok.type === 'ident' && tok.value === 'async' && tokens[i + 1]?.type === 'ident' && tokens[i + 1].value === 'function')
        ) {
            const fn = readFunctionDecl(i);
            if (fn) {
                if (fn.name) localFunctions.set(fn.name, fn.sig);
                i = fn.end;
                continue;
            }
        }
        if (tok.type === 'punct' && (tok.value === '{' || tok.value === '(' || tok.value === '[')) {
            i = (pairs.get(i) ?? i) + 1;
            continue;
        }
        i++;
    }

    // Second pass: extract all top-level exports.
    for (let i = 0; i < tokens.length; ) {
        const tok = tokens[i];
        if (tok.type === 'ident' && tok.value === 'export') {
            let cur = i + 1;
            let isDefault = false;
            if (tokens[cur]?.type === 'ident' && tokens[cur].value === 'default') {
                isDefault = true;
                cur++;
            }

            // `export [default] class ...`
            if (tokens[cur]?.type === 'ident' && tokens[cur].value === 'class') {
                const cls = readClassDeclaration(tokens, pairs, cur);
                recordClassExport(isDefault ? 'export default ' : 'export ', cls);
                i = cls.closeBraceIdx + 1;
                continue;
            }

            // `export [default] [async] function [*] [name](...) { ... }`
            if (
                (tokens[cur]?.type === 'ident' && tokens[cur].value === 'function')
                || (tokens[cur]?.type === 'ident' && tokens[cur].value === 'async' && tokens[cur + 1]?.type === 'ident' && tokens[cur + 1].value === 'function')
            ) {
                const fn = readFunctionDecl(cur);
                exportsSet.add(`${isDefault ? 'export default ' : 'export '}${fn.sig}`);
                i = fn.end;
                continue;
            }

            // `export const|let|var ...`
            if (!isDefault && tokens[cur]?.type === 'ident' && ['const', 'let', 'var'].includes(tokens[cur].value)) {
                const declKind = tokens[cur].value;
                cur++;
                while (cur < tokens.length) {
                    const nameStart = cur;
                    if (tokens[cur]?.type === 'punct' && (tokens[cur].value === '{' || tokens[cur].value === '[')) {
                        cur = (pairs.get(cur) ?? cur) + 1;
                    } else if (tokens[cur]?.type === 'ident') {
                        cur++;
                    } else {
                        throw new SyntaxError(`Unexpected token '${tokens[cur]?.value ?? 'EOF'}' in export ${declKind}`);
                    }
                    const binding = formatJsTokens(tokens.slice(nameStart, cur));
                    let summary = '';
                    if (tokens[cur]?.type === 'punct' && tokens[cur].value === '=') {
                        cur++;
                        const initStart = cur;
                        // Stop at top-level `,`, `;`, or ASI newline.
                        let initEnd = initStart;
                        while (initEnd < tokens.length) {
                            const t = tokens[initEnd];
                            if (t.type === 'punct' && (t.value === ',' || t.value === ';')) break;
                            if (initEnd > initStart && t.line > tokens[initEnd - 1].line) {
                                const prev = tokens[initEnd - 1];
                                const prevCont = (prev.type === 'punct' || prev.type === 'ident') && JS_CONTINUATION_PREV.has(prev.value);
                                const currCont = (t.type === 'punct' || t.type === 'ident') && JS_CONTINUATION_NEXT.has(t.value);
                                if (!prevCont && !currCont) break;
                            }
                            if (t.type === 'punct' && (t.value === '(' || t.value === '[' || t.value === '{')) {
                                initEnd = (pairs.get(initEnd) ?? initEnd) + 1;
                                continue;
                            }
                            initEnd++;
                        }
                        summary = summarizeJsInitializer(tokens.slice(initStart, initEnd), initStart, pairs, false);
                        cur = initEnd;
                    }
                    exportsSet.add(`export ${declKind} ${binding}${summary}`);
                    if (tokens[cur]?.type === 'punct' && tokens[cur].value === ',') {
                        cur++;
                        continue;
                    }
                    if (tokens[cur]?.type === 'punct' && tokens[cur].value === ';') cur++;
                    break;
                }
                i = cur;
                continue;
            }

            // `export { ... } [from '...']` or `export * [as ns] from '...'`
            if (!isDefault && tokens[cur]?.type === 'punct' && (tokens[cur].value === '{' || tokens[cur].value === '*')) {
                const clauseStart = cur;
                const isBraceExport = tokens[cur].value === '{';
                const closeBrace = isBraceExport ? pairs.get(cur) : null;
                const end = consumeJsStatementExpr(tokens, pairs, cur, tokens.length);
                exportsSet.add(`export ${formatJsTokens(tokens.slice(clauseStart, end))}`);
                if (isBraceExport && !(tokens[closeBrace + 1]?.type === 'ident' && tokens[closeBrace + 1].value === 'from')) {
                    for (let j = clauseStart + 1; j < closeBrace; j++) {
                        if (tokens[j].type === 'ident') {
                            if (tokens[j].value === 'as') { j++; continue; }
                            const localName = tokens[j].value;
                            if (localClasses.has(localName)) {
                                recordClassExport('export ', localClasses.get(localName));
                            } else if (localFunctions.has(localName)) {
                                exportsSet.add(`export ${localFunctions.get(localName)}`);
                            }
                        }
                    }
                }
                i = tokens[end]?.value === ';' ? end + 1 : end;
                continue;
            }

            // `export default <expr>`
            if (isDefault) {
                const exprEnd = consumeJsStatementExpr(tokens, pairs, cur, tokens.length);
                const exprSlice = tokens.slice(cur, exprEnd);
                if (exprSlice.length === 1 && exprSlice[0].type === 'ident') {
                    const localName = exprSlice[0].value;
                    if (localClasses.has(localName)) {
                        recordClassExport('export default ', localClasses.get(localName));
                    } else if (localFunctions.has(localName)) {
                        exportsSet.add(`export default ${localFunctions.get(localName)}`);
                    } else {
                        exportsSet.add(`export default ${localName}`);
                    }
                } else {
                    const summary = summarizeJsInitializer(exprSlice, cur, pairs, false);
                    exportsSet.add(`export default${summary || ' <expr>'}`);
                }
                i = tokens[exprEnd]?.value === ';' ? exprEnd + 1 : exprEnd;
                continue;
            }
        }
        if (tok.type === 'punct' && (tok.value === '{' || tok.value === '(' || tok.value === '[')) {
            i = (pairs.get(i) ?? i) + 1;
            continue;
        }
        i++;
    }

    return { exports: [...exportsSet].sort() };
}

/**
 * Extract the public documented surface of a PHP recipe source file (under `src/`) using PHP's real
 * lexical tokenizer (`tools/php-surface.php`, `PhpToken::tokenize(..., TOKEN_PARSE)`).
 */
export function extractPhpSurface(source) {
    if (!source.trim()) {
        return { declarations: [], attributes: [], publicSignatures: [], twigRegistrations: [] };
    }
    const php = process.env.PHP_BINARY || 'php';
    const raw = execFileSync(php, [PHP_SURFACE_SCRIPT], {
        input: source,
        encoding: 'utf8',
        stdio: ['pipe', 'pipe', 'pipe'],
        maxBuffer: 16 * 1024 * 1024,
    });
    const parsed = JSON.parse(raw);
    const requiredKeys = ['declarations', 'attributes', 'publicSignatures', 'twigRegistrations'];
    if (
        !parsed || typeof parsed !== 'object' || Array.isArray(parsed)
        || !requiredKeys.every((key) => Array.isArray(parsed[key]) && parsed[key].every((v) => typeof v === 'string'))
    ) {
        throw new Error('tools/php-surface.php returned unexpected JSON shape');
    }
    return parsed;
}

/**
 * Determine which public-surface reasons require README pairing for a single recipe code change.
 * Returns an empty array only when the change is demonstrably internal-only; unclassified recipe
 * file types and parser/extractor failures fail closed with an explicit surface reason.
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
        let a;
        let b;
        try {
            a = extractTwigSurface(prev);
            b = extractTwigSurface(next);
        } catch {
            return ['unparseable Twig template'];
        }
        if (!arraysEqual(a.props, b.props)) reasons.push('props');
        if (!arraysEqual(a.blocks, b.blocks)) reasons.push('blocks');
        if (!arraysEqual(a.controllers, b.controllers)) reasons.push('data-controller');
        if (!arraysEqual(a.actions, b.actions)) reasons.push('data-action');
        if (!arraysEqual(a.uxorAttrs, b.uxorAttrs)) reasons.push('data-uxor-* attributes');
        if (!arraysEqual(a.safeFilters, b.safeFilters)) reasons.push('uxor_safe_* contract');
        if (!arraysEqual(a.forms, b.forms)) reasons.push('form contract');
        if (!arraysEqual(a.csrf, b.csrf)) reasons.push('CSRF guard');
        return reasons;
    }

    if (inside.startsWith('assets/controllers/') && inside.endsWith('.js')) {
        let a;
        let b;
        try {
            a = extractControllerSurface(prev);
            b = extractControllerSurface(next);
        } catch {
            return ['unparseable JS controller'];
        }
        if (!arraysEqual(a.values, b.values)) reasons.push('static values');
        if (!arraysEqual(a.targets, b.targets)) reasons.push('static targets');
        if (!arraysEqual(a.outlets, b.outlets)) reasons.push('static outlets');
        if (!arraysEqual(a.classes, b.classes)) reasons.push('static classes');
        if (!arraysEqual(a.events, b.events)) reasons.push('custom events');
        if (!arraysEqual(a.actions, b.actions)) reasons.push('controller actions');
        return reasons;
    }

    if (inside.startsWith('assets/lib/') && inside.endsWith('.js')) {
        let a;
        let b;
        try {
            a = extractModuleExportsSurface(prev);
            b = extractModuleExportsSurface(next);
        } catch {
            return ['unparseable JS module'];
        }
        if (!arraysEqual(a.exports, b.exports)) reasons.push('module exports');
        return reasons;
    }

    if (inside.startsWith('src/') && inside.endsWith('.php')) {
        let a;
        let b;
        try {
            a = extractPhpSurface(prev);
            b = extractPhpSurface(next);
        } catch {
            return ['PHP surface extraction failed'];
        }
        if (!arraysEqual(a.declarations, b.declarations) || !arraysEqual(a.publicSignatures, b.publicSignatures)) {
            reasons.push('public PHP signature');
        }
        if (!arraysEqual(a.attributes, b.attributes)) reasons.push('PHP attributes');
        if (!arraysEqual(a.twigRegistrations, b.twigRegistrations)) reasons.push('Twig registration');
        return reasons;
    }

    if (inside.startsWith('assets/styles/') && inside.endsWith('.css')) {
        return [];
    }

    // Fail closed on any other recipe file type (e.g. config/*.yaml, images, scripts outside known paths).
    return ['unclassified recipe file'];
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
