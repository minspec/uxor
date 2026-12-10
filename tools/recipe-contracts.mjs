#!/usr/bin/env node
// Static contract checker for UXor recipes (templates, manifests, and README Twig examples).
// Catches cross-recipe defects that the test host (which installs every recipe and package globally)
// and Twig syntax linting cannot detect on their own:
//
// - Direct manifest.json dependencies.recipe & dependencies.composer completeness (including twig/extra-bundle
//   for html_cva() and constraint compatibility with test-host/composer.lock);
// - Valid <twig:Component prop="value"> enum / CVA variant literals, boolean `:prop="true"` bindings,
//   and `in [...]` allowlists feeding child component variants;
// - POST <form> actions sanitized with uxor_safe_url('same_origin', null) AND enclosed in an action guard;
// - No duplicate `form_errors(form)` alongside `form_widget(form)` on the same rendering path;
// - No `app.flashes` inside templates or README examples extending `layouts/*` (base.html.twig drains flashes into toasts);
// - No `data-turbo-temporary` in recipe templates (use `uxor-ephemeral`; see docs/NOTES.md);
// - No `logout_path(` in recipe templates or README examples (leaks CSRF token in query string);
// - No `uxor-ephemeral` or secret-like expressions inside ARIA live regions (`role="status"`, `role="alert"`, `aria-live`);
// - No secret-like expressions or capability URLs in `<twig:CopyButton value="...">` (templates and READMEs);
// - No dynamic `querySelector(this.*Value)` in recipe Stimulus controllers (require exact-single-match `querySelectorAll`);
// - No shadowed outer component props referenced inside nested `<twig:Child>` blocks without passing them through.
//
//   node tools/recipe-contracts.mjs
import { existsSync, readFileSync, statSync } from 'node:fs';
import { join, posix } from 'node:path';
import { pathToFileURL } from 'node:url';
import { REPO_ROOT, listRecipes, walkFiles } from './lib/kit.mjs';

/** Strip Twig comments `{# ... #}` while keeping doc comments `{## ... #}` only where requested. */
function stripTwigComments(source) {
    return source.replace(/\{#[\s\S]*?#\}/g, '');
}

/** Replace single- and double-quoted Twig string literals with spaces in a single O(n) pass. */
function stripQuotedStrings(source) {
    let out = '';
    let quote = null;
    for (let i = 0; i < source.length; i++) {
        const ch = source[i];
        if (quote) {
            if (ch === '\\') {
                i++;
            } else if (ch === quote) {
                quote = null;
                out += ' ';
            }
            continue;
        }
        if (ch === "'" || ch === '"') {
            quote = ch;
            continue;
        }
        out += ch;
    }
    return out;
}

/** Extract `{%- props ... -%}` and `html_cva(variants: { ... })` schemas from a component template. */
export function parseComponentSchema(source) {
    const props = new Map();
    const cvaVariants = new Map();

    const propsMatch = source.match(/\{%-?\s*props\b([\s\S]*?)-?%\}/);
    if (propsMatch) {
        const lines = propsMatch[1].split('\n');
        let docType = null;
        for (const rawLine of lines) {
            const line = rawLine.trim();
            if (!line) {
                continue;
            }
            const docMatch = line.match(/^##\s+(\S+)/);
            if (docMatch) {
                docType = docMatch[1];
                continue;
            }
            const propMatch = line.match(/^([A-Za-z_]\w*)(?:\s*=|,|$)/);
            if (propMatch) {
                const name = propMatch[1];
                let enumValues = null;
                let isBoolean = false;
                if (docType) {
                    isBoolean = docType === 'boolean' || docType === 'bool';
                    const parts = docType.split('|').filter((p) => p !== 'null');
                    if (parts.length > 0 && parts.every((p) => /^'[^']+'$/.test(p))) {
                        enumValues = new Set(parts.map((p) => p.slice(1, -1)));
                    }
                }
                props.set(name, { enumValues, isBoolean });
                docType = null;
            }
        }
    }

    // Parse `variants: { propName: { key1: '...', 'key-2': '...' }, ... }` inside `html_cva(...)`.
    const cvaStart = source.search(/\b(?:html_)?cva\s*\(/);
    if (cvaStart >= 0) {
        const variantsIdx = source.indexOf('variants:', cvaStart);
        if (variantsIdx >= 0) {
            const openBrace = source.indexOf('{', variantsIdx);
            if (openBrace >= 0) {
                const variantsBlock = extractBalancedBraces(source, openBrace);
                if (variantsBlock !== null) {
                    parseTopLevelCvaVariants(variantsBlock, cvaVariants);
                }
            }
        }
    }

    return { props, cvaVariants };
}

function extractBalancedBraces(source, openIndex) {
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
        if (ch === "'" || ch === '"') {
            quote = ch;
        } else if (ch === '{') {
            depth++;
        } else if (ch === '}') {
            depth--;
            if (depth === 0) {
                return source.slice(openIndex + 1, i);
            }
        }
    }
    return null;
}

function parseTopLevelCvaVariants(block, outMap) {
    let i = 0;
    while (i < block.length) {
        while (i < block.length && /[\s,]/.test(block[i])) {
            i++;
        }
        if (i >= block.length) {
            break;
        }
        // Match key: { ... }
        const rest = block.slice(i);
        const keyMatch = rest.match(/^(?:'([^']+)'|"([^"]+)"|([A-Za-z_][\w-]*))\s*:\s*\{/);
        if (!keyMatch) {
            i++;
            continue;
        }
        const propName = keyMatch[1] ?? keyMatch[2] ?? keyMatch[3];
        const braceIdx = i + keyMatch[0].length - 1;
        const inner = extractBalancedBraces(block, braceIdx);
        if (inner === null) {
            break;
        }
        const keys = new Set();
        let j = 0;
        while (j < inner.length) {
            while (j < inner.length && /[\s,]/.test(inner[j])) {
                j++;
            }
            if (j >= inner.length) {
                break;
            }
            const sub = inner.slice(j);
            const kMatch = sub.match(/^(?:'([^']+)'|"([^"]+)"|([A-Za-z_][\w-]*))\s*:/);
            if (!kMatch) {
                j++;
                continue;
            }
            keys.add(kMatch[1] ?? kMatch[2] ?? kMatch[3]);
            j += kMatch[0].length;
            // Skip value expression until top-level comma
            let q = null;
            let paren = 0;
            let bracket = 0;
            let brace = 0;
            while (j < inner.length) {
                const c = inner[j];
                if (q) {
                    if (c === '\\') {
                        j += 2;
                        continue;
                    }
                    if (c === q) {
                        q = null;
                    }
                    j++;
                    continue;
                }
                if (c === "'" || c === '"') {
                    q = c;
                } else if (c === '(') {
                    paren++;
                } else if (c === ')') {
                    paren--;
                } else if (c === '[') {
                    bracket++;
                } else if (c === ']') {
                    bracket--;
                } else if (c === '{') {
                    brace++;
                } else if (c === '}') {
                    brace--;
                } else if (c === ',' && paren === 0 && bracket === 0 && brace === 0) {
                    j++;
                    break;
                }
                j++;
            }
        }
        if (keys.size > 0) {
            outMap.set(propName, keys);
        }
        i = braceIdx + inner.length + 2;
    }
}

/** Extract `<twig:ComponentName ...>` opening tags (name + attribute string), ignoring `<twig:block` and `<twig:ux:`. */
export function extractTwigComponentTags(source) {
    const clean = stripTwigComments(source);
    const tags = [];
    const re = /<twig:([A-Z][A-Za-z0-9:_-]*)\b/g;
    let match;
    while ((match = re.exec(clean)) !== null) {
        const name = match[1];
        let i = match.index + match[0].length;
        let quote = null;
        let twigDepth = 0;
        while (i < clean.length) {
            const two = clean.slice(i, i + 2);
            if (!quote && (two === '{{' || two === '{%')) {
                twigDepth++;
                i += 2;
                continue;
            }
            if (!quote && twigDepth > 0 && (two === '}}' || two === '%}')) {
                twigDepth--;
                i += 2;
                continue;
            }
            const ch = clean[i];
            if (quote) {
                if (ch === '\\') {
                    i += 2;
                    continue;
                }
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
            if (ch === '>' && twigDepth === 0) {
                const rawBetween = clean.slice(match.index + match[0].length, i);
                const selfClosing = /\/\s*$/.test(rawBetween);
                const rawAttrs = rawBetween.replace(/\/\s*$/, '');
                tags.push({ name, rawAttrs, index: match.index, endIndex: i + 1, selfClosing });
                break;
            }
            i++;
        }
    }
    return tags;
}

/** Extract paired `<twig:ComponentName ...>body</twig:ComponentName>` elements, preserving arbitrary nesting. */
function extractTwigComponentElements(source) {
    const clean = stripTwigComments(source);
    const tokens = [];
    for (const tag of extractTwigComponentTags(clean)) {
        if (!tag.selfClosing) {
            tokens.push({ type: 'open', name: tag.name, rawAttrs: tag.rawAttrs, index: tag.index, bodyStart: tag.endIndex });
        }
    }
    const closeRe = /<\/twig:([A-Z][A-Za-z0-9:_-]*)\s*>/g;
    let m;
    while ((m = closeRe.exec(clean)) !== null) {
        tokens.push({ type: 'close', name: m[1], index: m.index });
    }
    tokens.sort((a, b) => a.index - b.index);

    const elements = [];
    const stack = [];
    for (const tok of tokens) {
        if (tok.type === 'open') {
            stack.push(tok);
            continue;
        }
        for (let i = stack.length - 1; i >= 0; i--) {
            if (stack[i].name === tok.name) {
                const open = stack.splice(i, 1)[0];
                elements.push({ name: open.name, rawAttrs: open.rawAttrs, body: clean.slice(open.bodyStart, tok.index) });
                break;
            }
        }
    }
    return elements;
}

/** Parse attributes from a `<twig:Comp ...>` opening tag string. */
function parseTagAttrs(rawAttrs) {
    const attrs = [];
    // Parse attributes on rawAttrs directly so `{{ ... }}` inside quoted values stays visible as dynamic.
    let i = 0;
    while (i < rawAttrs.length) {
        while (i < rawAttrs.length && /\s/.test(rawAttrs[i])) {
            i++;
        }
        if (i >= rawAttrs.length) {
            break;
        }
        const two = rawAttrs.slice(i, i + 2);
        if (two === '{{' || two === '{%') {
            const close = two === '{{' ? '}}' : '%}';
            const end = rawAttrs.indexOf(close, i + 2);
            i = end >= 0 ? end + 2 : rawAttrs.length;
            continue;
        }
        const nameMatch = rawAttrs.slice(i).match(/^(:?[A-Za-z_][\w:-]*)(?:\s*=\s*)?/);
        if (!nameMatch) {
            i++;
            continue;
        }
        const rawName = nameMatch[1];
        const hasEq = nameMatch[0].includes('=');
        i += nameMatch[0].length;
        if (!hasEq) {
            continue;
        }
        const quote = rawAttrs[i];
        if (quote !== '"' && quote !== "'") {
            while (i < rawAttrs.length && !/\s/.test(rawAttrs[i])) {
                i++;
            }
            continue;
        }
        i++;
        const start = i;
        while (i < rawAttrs.length) {
            if (rawAttrs[i] === '\\') {
                i += 2;
                continue;
            }
            if (rawAttrs[i] === quote) {
                break;
            }
            i++;
        }
        const value = rawAttrs.slice(start, i);
        i++;
        attrs.push({
            bound: rawName.startsWith(':'),
            name: rawName.startsWith(':') ? rawName.slice(1) : rawName,
            value,
        });
    }
    return attrs;
}

/** Extract `set _var = expr in ['a', 'b', ...]` allowlists in a Twig template. */
function extractAllowlists(source) {
    const allowlists = new Map();
    const re = /\{%-?\s*set\s+([A-Za-z_]\w*)\s*=\s*[^%]*?\bin\s*\[([^\]]+)\]/g;
    let m;
    while ((m = re.exec(source)) !== null) {
        const varName = m[1];
        const rawItems = m[2];
        const literals = [...rawItems.matchAll(/'([^']+)'|"([^"]+)"/g)].map((x) => x[1] ?? x[2]);
        if (literals.length > 0) {
            allowlists.set(varName, literals);
        }
    }
    return allowlists;
}

/** Extract fenced code blocks from Markdown (`lang` + `body`). */
function extractMarkdownFences(markdown) {
    const fences = [];
    const re = /^```([a-z0-9_-]*)(?:[^\n]*)\n([\s\S]*?)^```/gm;
    let m;
    while ((m = re.exec(markdown)) !== null) {
        fences.push({ lang: m[1], body: m[2] });
    }
    return fences;
}

function hasComposerPkg(composerList, pkgName) {
    return (composerList ?? []).some((entry) => entry === pkgName || entry.startsWith(`${pkgName}:`));
}

/** Map `templates/components/Card/Header.html.twig` -> `Card:Header`. */
function componentNameFromTemplatePath(relPath) {
    const prefix = 'templates/components/';
    if (!relPath.startsWith(prefix) || !relPath.endsWith('.html.twig')) {
        return null;
    }
    return relPath.slice(prefix.length, -'.html.twig'.length).replaceAll('/', ':');
}

function allowedValuesFor(schema, propName) {
    const docEnum = schema.props.get(propName)?.enumValues ?? null;
    const cva = schema.cvaVariants.get(propName) ?? null;
    if (docEnum && cva) {
        return new Set([...docEnum, ...cva]);
    }
    return docEnum ?? cva;
}

/**
 * Validate contracts across a kit.
 * `kit` maps each recipe name to `{ manifest, files: { '<appPath>': '<content>' }, readme: '<content|null>' }`.
 * Optional `options.lockedComposer` (`Map<string, string>`) checks that manifest Composer constraints accept
 * the locked package versions verified by `test-host/composer.lock`.
 */
export function checkRecipeContracts(kit, options = {}) {
    const problems = [];
    const lockedComposer = options.lockedComposer ?? null;

    // 1. Index every component -> owning recipe + parsed prop/CVA schema
    const components = new Map();
    for (const [recipeName, recipe] of Object.entries(kit)) {
        for (const [appPath, content] of Object.entries(recipe.files)) {
            const compName = componentNameFromTemplatePath(appPath);
            if (compName) {
                components.set(compName, { recipe: recipeName, schema: parseComponentSchema(content), appPath });
            }
        }
    }

    const validateTagAttrs = (where, tag, allowlists, { isReadme = false } = {}) => {
        const info = components.get(tag.name);
        if (!info) {
            return;
        }
        const { schema } = info;
        for (const attr of parseTagAttrs(tag.rawAttrs)) {
            const propDef = schema.props.get(attr.name);
            const allowed = allowedValuesFor(schema, attr.name);
            if (!attr.bound) {
                if (propDef?.isBoolean && (attr.value === 'true' || attr.value === 'false')) {
                    problems.push(
                        `${where}: <twig:${tag.name} ${attr.name}="${attr.value}"> passes a string to a boolean prop; use :${attr.name}="${attr.value}"`,
                    );
                    continue;
                }
                // README API synopses write `variant="a | b | c"` to document choices.
                if (isReadme && attr.value.includes('|')) {
                    continue;
                }
                if (allowed && !attr.value.includes('{{') && !attr.value.includes('{%') && !allowed.has(attr.value)) {
                    problems.push(
                        `${where}: <twig:${tag.name} ${attr.name}="${attr.value}"> is not a valid value (expected one of: ${[...allowed].join(', ')})`,
                    );
                }
            } else if (allowed && allowlists) {
                const ref = attr.value.trim();
                const list = allowlists.get(ref);
                if (list) {
                    const bad = list.filter((v) => !allowed.has(v));
                    if (bad.length > 0) {
                        problems.push(
                            `${where}: <twig:${tag.name} :${attr.name}="${ref}"> forwards unsupported value(s) [${bad.join(', ')}] (expected one of: ${[...allowed].join(', ')})`,
                        );
                    }
                }
            }
        }
    };

    for (const [recipeName, recipe] of Object.entries(kit)) {
        const recipeDeps = new Set(recipe.manifest.dependencies?.recipe ?? []);
        const composerDeps = recipe.manifest.dependencies?.composer ?? [];
        const neededRecipes = new Set();
        const neededComposer = new Set();

        for (const [appPath, content] of Object.entries(recipe.files)) {
            const where = `${recipeName}/${appPath}`;
            if (appPath.endsWith('.php')) {
                if (/#\[AsLiveComponent\b/.test(content)) {
                    neededComposer.add('symfony/ux-live-component');
                }
                continue;
            }
            if (appPath.endsWith('.js')) {
                const js = stripJsComments(content);
                for (const match of js.matchAll(/\bquerySelector\s*\(\s*(this\.[A-Za-z_]\w*Value)\b/g)) {
                    problems.push(
                        `${where}: calls querySelector(${match[1]}) on a dynamic Stimulus value (vulnerable to duplicate-selector DOM clobbering); use querySelectorAll(...) and fail closed unless matches.length === 1, or use a scoped Stimulus target`,
                    );
                }
                continue;
            }
            if (!appPath.endsWith('.twig')) {
                continue;
            }

            const clean = stripTwigComments(content);
            const allowlists = extractAllowlists(clean);

            // Direct component dependencies + prop/CVA enum validation
            const tags = extractTwigComponentTags(content);
            for (const tag of tags) {
                const owner = components.get(tag.name)?.recipe;
                if (owner && owner !== recipeName) {
                    neededRecipes.add(owner);
                }
                validateTagAttrs(where, tag, allowlists);
            }

            // Direct filter / helper / icon / form-theme dependencies
            if (/\|uxor_safe_(?:attributes|url)\b/.test(clean) && recipeName !== 'attributes') {
                neededRecipes.add('attributes');
            }
            if (/form\/uxor_layout\.html\.twig/.test(clean) && recipeName !== 'form-theme') {
                neededRecipes.add('form-theme');
            }
            if (/<twig:ux:icon\b|\bux_icon\s*\(/.test(clean)) {
                neededComposer.add('symfony/ux-icons');
            }
            if (/\b(?:html_)?cva\s*\(/.test(clean)) {
                neededComposer.add('twig/html-extra');
                neededComposer.add('twig/extra-bundle');
            }
            if (/\|tailwind_(?:classes|merge)\b/.test(clean)) {
                neededComposer.add('tales-from-a-dev/twig-tailwind-extra');
            }
            if (appPath.startsWith('templates/components/') && (/\{%-?\s*props\b/.test(clean) || tags.length > 0)) {
                neededComposer.add('symfony/ux-twig-component');
            }

            // Structural template anti-patterns
            if (/\bdata-turbo-temporary\b/.test(clean)) {
                problems.push(
                    `${where}: do not use data-turbo-temporary in recipe templates (Turbo 8 removes it from the live page on promoted frames while caching the earlier copy; use data-controller="uxor-ephemeral" from turbo)`,
                );
            }
            if (/\blogout_(?:path|url)\s*\(/.test(clean)) {
                problems.push(
                    `${where}: do not use logout_path() or logout_url() (appends CSRF token in URL query string); use path('app_logout') with a POST form`,
                );
            }

            // Every POST <form> in a recipe template must bind action to a value validated with uxor_safe_url('same_origin', null)
            const sameOriginPattern = /\|\s*uxor_safe_url\s*\(\s*['"]same_origin['"]\s*,\s*null\s*\)/;
            for (const formTag of extractHtmlOpeningTags(clean, 'form')) {
                if (!/\bmethod\s*=\s*["']post["']/i.test(formTag.tag)) {
                    continue;
                }
                const actionMatch = formTag.tag.match(/\baction\s*=\s*(?:"([^"]*)"|'([^']*)')/i);
                const actionRaw = actionMatch ? (actionMatch[1] ?? actionMatch[2] ?? '').trim() : '';
                const exprMatch = actionRaw.match(/^\{\{-?\s*([\s\S]*?)\s*-?\}\}$/);
                if (!exprMatch) {
                    problems.push(
                        `${where}: POST <form> must bind action to an expression validated with uxor_safe_url('same_origin', null) (got ${JSON.stringify(actionRaw)})`,
                    );
                    continue;
                }
                const expr = exprMatch[1].trim();
                let safe = sameOriginPattern.test(expr);
                if (!safe && /^[A-Za-z_]\w*$/.test(expr)) {
                    const before = clean.slice(0, formTag.start);
                    const assignRe = new RegExp(`\\{%-?\\s*set\\s+${expr}\\s*=([\\s\\S]*?)-?%\\}`, 'g');
                    let lastRhs = null;
                    for (const assign of before.matchAll(assignRe)) {
                        lastRhs = assign[1];
                    }
                    if (null !== lastRhs && sameOriginPattern.test(lastRhs)) {
                        safe = true;
                    }
                }
                if (!safe) {
                    problems.push(
                        `${where}: POST <form action="{{ ${expr} }}"> must sanitize its action with uxor_safe_url('same_origin', null) so cross-origin, scheme-relative, and backslash actions omit both form and token`,
                    );
                } else if (!hasEnclosingActionGuard(clean, formTag.start, expr)) {
                    problems.push(
                        `${where}: POST <form action="{{ ${expr} }}"> must sit inside an enclosing Twig {% if %} guard checking "${expr}" so rejected or null actions omit both <form> and hidden CSRF token`,
                    );
                }
            }

            // CopyButton literal `value` stays in DOM/Turbo snapshots; secrets and capability URLs must use `target` inside an ephemeral container
            for (const tag of tags) {
                checkCopyButtonValue(where, tag, problems);
            }

            // Ephemeral containers and plaintext secrets must never sit on or inside an ARIA live region
            // (native HTML live regions as well as live-region components Alert, Toast, and Toast:Stream)
            const liveRegions = [
                ...extractLiveRegionElements(clean),
                ...extractTwigComponentElements(clean)
                    .filter((el) => LIVE_REGION_COMPONENTS.has(el.name))
                    .map((el) => ({ openTag: `<twig:${el.name}${el.rawAttrs}>`, body: el.body, marker: `<twig:${el.name}>` })),
            ];
            for (const live of liveRegions) {
                const liveHtml = `${live.openTag}\n${live.body}`;
                for (const ctrlMatch of liveHtml.matchAll(/\bdata-controller\s*=\s*(?:"([^"]*)"|'([^']*)')/gi)) {
                    const controllers = ctrlMatch[1] ?? ctrlMatch[2] ?? '';
                    if (/\buxor-ephemeral\b/i.test(controllers)) {
                        problems.push(
                            `${where}: ARIA live region (${live.marker}) must not wrap data-controller="uxor-ephemeral" (assistive technology can announce one-time secrets automatically); use a labelled non-live region with a separate non-secret status node`,
                        );
                        break;
                    }
                }
                for (const expr of extractTwigOutputExpressions(live.body)) {
                    const secretId = findSecretIdentifier(expr);
                    if (secretId) {
                        problems.push(
                            `${where}: ARIA live region (${live.marker}) outputs secret-like expression "${secretId}" (assistive technology can announce credentials automatically); move the secret outside the live region`,
                        );
                    }
                }
            }

            // Shadowed outer props inside nested <twig:Child> bodies/blocks: Symfony TwigComponent binds Child's own
            // `{% props %}` inside its block scope, silently overriding an outer prop of the same name unless passed
            // through or aliased beforehand.
            const selfCompName = componentNameFromTemplatePath(appPath);
            const outerSchema = selfCompName ? components.get(selfCompName)?.schema ?? null : null;
            if (outerSchema && outerSchema.props.size > 0) {
                for (const elem of extractTwigComponentElements(clean)) {
                    const childSchema = components.get(elem.name)?.schema ?? null;
                    if (!childSchema || childSchema.props.size === 0) {
                        continue;
                    }
                    const passedAttrs = new Set(parseTagAttrs(elem.rawAttrs).map((a) => a.name));
                    const exprChunks = [];
                    for (const em of elem.body.matchAll(/\{\{([\s\S]*?)\}\}|\{%([\s\S]*?)%\}/g)) {
                        exprChunks.push(em[1] ?? em[2]);
                    }
                    for (const nestedTag of extractTwigComponentTags(elem.body)) {
                        for (const attr of parseTagAttrs(nestedTag.rawAttrs)) {
                            if (attr.bound && attr.value) {
                                exprChunks.push(attr.value);
                            }
                        }
                    }
                    const strippedExprs = stripQuotedStrings(exprChunks.join(' '));
                    for (const propName of childSchema.props.keys()) {
                        if (!outerSchema.props.has(propName) || passedAttrs.has(propName)) {
                            continue;
                        }
                        if (new RegExp(`(?<![.\\w:])${propName}(?![\\w]|\\s*:)`).test(strippedExprs)) {
                            problems.push(
                                `${where}: references outer prop "${propName}" inside <twig:${elem.name}>, which declares its own "${propName}" prop (shadowing the outer value); pass :${propName} through or alias it before <twig:${elem.name}>`,
                            );
                        }
                    }
                }
            }

            // Duplicate form_errors(form) alongside form_widget(form) on the same branch
            if (/\{\{\s*form_errors\(\s*form\s*\)\s*\}\}/.test(clean) && /\{\{\s*form_widget\(\s*form\s*\)\s*\}\}/.test(clean)) {
                // Allowed only when separated by {% else %} / {% elseif %} (e.g., FormPage custom fields block vs default widget)
                const between = clean.match(/\{\{\s*form_errors\(\s*form\s*\)\s*\}\}([\s\S]*?)\{\{\s*form_widget\(\s*form\s*\)\s*\}\}/);
                if (between && !/\{%-?\s*else(?:if)?\b/.test(between[1])) {
                    problems.push(
                        `${where}: calls form_errors(form) alongside form_widget(form) in the same branch; form_widget(form) already renders root form errors via form/uxor_layout.html.twig`,
                    );
                }
            }
        }

        for (const dep of [...neededRecipes].sort()) {
            if (!recipeDeps.has(dep)) {
                problems.push(`${recipeName}/manifest.json: missing direct recipe dependency "${dep}"`);
            }
        }
        for (const pkg of [...neededComposer].sort()) {
            if (!hasComposerPkg(composerDeps, pkg)) {
                problems.push(`${recipeName}/manifest.json: missing direct composer dependency "${pkg}"`);
            }
        }
        if (lockedComposer) {
            for (const entry of composerDeps) {
                const colon = entry.indexOf(':');
                if (-1 === colon) {
                    continue;
                }
                const pkg = entry.slice(0, colon);
                const constraint = entry.slice(colon + 1).trim();
                const locked = lockedComposer.get(pkg);
                if (locked && !satisfiesComposerConstraint(locked, constraint)) {
                    problems.push(
                        `${recipeName}/manifest.json: composer constraint "${entry}" excludes test-host locked version ${locked}`,
                    );
                }
            }
        }

        // README Twig fence checks
        if (recipe.readme) {
            const fences = extractMarkdownFences(recipe.readme);
            fences.forEach((fence, idx) => {
                if (fence.lang !== 'twig') {
                    return;
                }
                const where = `${recipeName}/README.md#fence-${idx + 1}`;
                const clean = stripTwigComments(fence.body);
                for (const tag of extractTwigComponentTags(fence.body)) {
                    validateTagAttrs(where, tag, null, { isReadme: true });
                    checkCopyButtonValue(where, tag, problems);
                }
                if (/\{%-?\s*extends\s+['"]layouts\//.test(clean) && /\bapp\.flashes\b/.test(clean)) {
                    problems.push(
                        `${where}: uses app.flashes inside a template extending layouts/*; layouts/base.html.twig drains app.flashes into toasts before the page body renders`,
                    );
                }
                if (/\blogout_(?:path|url)\s*\(/.test(clean)) {
                    problems.push(
                        `${where}: uses logout_path() or logout_url() (leaks CSRF token in query string); use path('app_logout') with a POST form`,
                    );
                }
            });
        }
    }

    return problems;
}

/** Check `<twig:CopyButton value="...">` for secret expressions or capability-style URLs. */
const LIVE_REGION_COMPONENTS = new Set(['Alert', 'Toast', 'Toast:Stream']);
const SECRET_ID_RE = /(?:token|secret|password|api_?key)/i;
const NON_SECRET_SUFFIX_RE = /(?:Title|Description|Label|Placeholder|Hint|Help|Count|Length|Name|Strength|Status|Message|Error|Errors|Heading|Text|Prompt|Action|Href|Url|Path|Prefix|Id|Ids)$/i;
const CAPABILITY_LITERAL_RE = /\/(?:invite|invitations?|reset(?:-?password)?|verify(?:-?email)?|magic-?link|confirm-?email|oauth|callback|one-?time)(?:\/|\?|#|$)|[?&](?:token|sig|signature|secret|key|api_?key|auth|code|password|access_token)=|\b(?:ux_live_|sk_live_|sk_test_|ghp_|gho_)/i;

function findSecretIdentifier(expr) {
    const cleaned = stripQuotedStrings(expr);
    for (const match of cleaned.matchAll(/\b[A-Za-z_]\w*\b/g)) {
        const id = match[0];
        if (SECRET_ID_RE.test(id) && !NON_SECRET_SUFFIX_RE.test(id)) {
            return id;
        }
    }
    return null;
}

function checkCopyButtonValue(where, tag, problems) {
    if ('CopyButton' !== tag.name) {
        return;
    }
    const valAttr = parseTagAttrs(tag.rawAttrs).find((a) => 'value' === a.name);
    if (!valAttr) {
        return;
    }
    const raw = valAttr.value ?? '';
    if (valAttr.bound || raw.includes('{{')) {
        if (SECRET_ID_RE.test(raw)) {
            problems.push(
                `${where}: <twig:CopyButton> passes secret-like expression ${JSON.stringify(raw)} to value (kept in DOM/Turbo snapshots); use target="#..." inside a uxor-ephemeral element instead`,
            );
        }
        return;
    }
    if (CAPABILITY_LITERAL_RE.test(raw)) {
        problems.push(
            `${where}: <twig:CopyButton> passes capability-style URL or secret ${JSON.stringify(raw)} to literal value (use value for public URLs and non-secret text only; render secrets or capability URLs inside uxor-ephemeral and copy via target="#...")`,
        );
    }
}

/** Strip JS line (`//`) and block (`/* ... *\/`) comments while preserving strings in a single O(n) pass. */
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
                    if (i < source.length) {
                        out += source[i];
                    }
                    i++;
                    continue;
                }
                i++;
                if (c === quote) {
                    break;
                }
            }
            continue;
        }
        if (ch === '/' && next === '/') {
            i += 2;
            while (i < source.length && source[i] !== '\n') {
                i++;
            }
            continue;
        }
        if (ch === '/' && next === '*') {
            i += 2;
            while (i < source.length && !(source[i] === '*' && source[i + 1] === '/')) {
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

/** Extract Twig `{{ ... }}` output expressions in a single linear scan (ignoring strings inside expressions). */
function extractTwigOutputExpressions(source) {
    const out = [];
    let i = 0;
    while (i < source.length) {
        const start = source.indexOf('{{', i);
        if (-1 === start) {
            break;
        }
        let j = start + 2;
        let quote = null;
        while (j < source.length) {
            const ch = source[j];
            if (quote) {
                if ('\\' === ch) {
                    j += 2;
                    continue;
                }
                if (ch === quote) {
                    quote = null;
                }
                j++;
                continue;
            }
            if ('"' === ch || "'" === ch) {
                quote = ch;
                j++;
                continue;
            }
            if (source.startsWith('}}', j)) {
                out.push(source.slice(start + 2, j).replace(/^-|-$/g, '').trim());
                i = j + 2;
                break;
            }
            j++;
        }
        if (j >= source.length) {
            break;
        }
    }
    return out;
}

/** Find HTML elements carrying `role="status"`, `role="alert"`, or active `aria-live="polite"|"assertive"` along with their body. */
function extractLiveRegionElements(source) {
    const out = [];
    const liveRe = /\b(?:role\s*=\s*(?:"(?:status|alert)"|'(?:status|alert)')|aria-live\s*=\s*(?:"(?:polite|assertive)"|'(?:polite|assertive)'))/i;
    const tagRe = /<([a-z][a-z0-9-]*)(?=[\s/>])/gi;
    let match;
    while (null !== (match = tagRe.exec(source))) {
        const tagName = match[1].toLowerCase();
        const tagEnd = findHtmlTagEnd(source, match.index + match[0].length);
        if (-1 === tagEnd) {
            break;
        }
        const openTag = source.slice(match.index, tagEnd + 1);
        const liveMatch = openTag.match(liveRe);
        if (!liveMatch) {
            tagRe.lastIndex = tagEnd + 1;
            continue;
        }
        if (/\/\s*>$/.test(openTag)) {
            out.push({ openTag, body: '', marker: liveMatch[0] });
            tagRe.lastIndex = tagEnd + 1;
            continue;
        }
        const closeStart = findMatchingHtmlClose(source, tagName, tagEnd + 1);
        const body = -1 === closeStart ? source.slice(tagEnd + 1) : source.slice(tagEnd + 1, closeStart);
        out.push({ openTag, body, marker: liveMatch[0] });
        tagRe.lastIndex = tagEnd + 1;
    }
    return out;
}

function findHtmlTagEnd(source, startIndex) {
    let i = startIndex;
    let quote = null;
    while (i < source.length) {
        if (!quote && source.startsWith('{{', i)) {
            const close = source.indexOf('}}', i + 2);
            i = -1 === close ? source.length : close + 2;
            continue;
        }
        if (!quote && source.startsWith('{%', i)) {
            const close = source.indexOf('%}', i + 2);
            i = -1 === close ? source.length : close + 2;
            continue;
        }
        const ch = source[i];
        if (quote) {
            if ('\\' === ch) {
                i += 2;
                continue;
            }
            if (ch === quote) {
                quote = null;
            }
        } else if ('"' === ch || "'" === ch) {
            quote = ch;
        } else if ('>' === ch) {
            return i;
        }
        i++;
    }
    return -1;
}

function findMatchingHtmlClose(source, tagName, fromIndex) {
    const tokenRe = new RegExp(`<(\\/?)${tagName}(?=[\\s/>])`, 'gi');
    tokenRe.lastIndex = fromIndex;
    let depth = 1;
    let m;
    while (null !== (m = tokenRe.exec(source))) {
        const end = findHtmlTagEnd(source, m.index + m[0].length);
        if (-1 === end) {
            return -1;
        }
        const raw = source.slice(m.index, end + 1);
        if ('/' === m[1]) {
            depth--;
            if (0 === depth) {
                return m.index;
            }
        } else if (!/\/\s*>$/.test(raw)) {
            depth++;
        }
        tokenRe.lastIndex = end + 1;
    }
    return -1;
}

/**
 * Extract every `<tagName ...>` opening tag from a Twig template, skipping quoted strings and Twig `{{ ... }}` / `{% ... %}`
 * blocks so `>` inside expressions or attributes never truncates the opening tag.
 *
 * @param {string} source
 * @param {string} tagName
 * @returns {Array<{ tag: string, start: number }>}
 */
function extractHtmlOpeningTags(source, tagName) {
    const out = [];
    const re = new RegExp(`<${tagName}(?=[\\s/>])`, 'gi');
    let match;
    while (null !== (match = re.exec(source))) {
        let i = match.index + match[0].length;
        let quote = null;
        while (i < source.length) {
            if (source.startsWith('{{', i)) {
                const close = source.indexOf('}}', i + 2);
                i = -1 === close ? source.length : close + 2;
                continue;
            }
            if (source.startsWith('{%', i)) {
                const close = source.indexOf('%}', i + 2);
                i = -1 === close ? source.length : close + 2;
                continue;
            }
            const ch = source[i];
            if (quote) {
                if ('\\' === ch) {
                    i += 2;
                    continue;
                }
                if (ch === quote) {
                    quote = null;
                }
            } else if ('"' === ch || "'" === ch) {
                quote = ch;
            } else if ('>' === ch) {
                out.push({ tag: source.slice(match.index, i + 1), start: match.index });
                break;
            }
            i++;
        }
    }
    return out;
}

/** Check whether `position` in a Twig template sits inside an `{% if %}` / `{% elseif %}` / `{% else %}` block guarding `expr`. */
function hasEnclosingActionGuard(source, position, expr) {
    const before = source.slice(0, position);
    const idRe = /^[A-Za-z_]\w*$/.test(expr) ? new RegExp(`(?<![.\\w])${expr}(?!\\w)`) : null;
    // Collect local boolean/helper variables whose `{% set name = ... %}` definition mentions `expr`.
    const derivedGuards = new Set();
    if (idRe) {
        for (const assign of before.matchAll(/\{%-?\s*set\s+([A-Za-z_]\w*)\s*=([\s\S]*?)-?%\}/g)) {
            if (idRe.test(assign[2])) {
                derivedGuards.add(assign[1]);
            }
        }
    }

    const stack = [];
    for (const tag of before.matchAll(/\{%-?\s*(if|elseif|else|endif)\b([\s\S]*?)-?%\}/g)) {
        const kw = tag[1];
        const cond = tag[2].trim();
        if ('if' === kw) {
            stack.push([cond]);
        } else if ('elseif' === kw && stack.length > 0) {
            stack[stack.length - 1].push(cond);
        } else if ('else' === kw && stack.length > 0) {
            // Keep prior branch conditions on the frame so `{% if _disabled %}...{% else %}<form>` sees `_disabled`.
        } else if ('endif' === kw && stack.length > 0) {
            stack.pop();
        }
    }

    for (const frame of stack) {
        for (const cond of frame) {
            if (idRe ? idRe.test(cond) : cond.includes(expr)) {
                return true;
            }
            for (const helper of derivedGuards) {
                if (new RegExp(`(?<![.\\w])${helper}(?!\\w)`).test(cond)) {
                    return true;
                }
            }
        }
    }
    return false;
}

/** Parse a `v?X.Y(.Z)?` version string into `[major, minor, patch]`, or `null` if non-semver (e.g., `dev-main`). */
function parseSemver(raw) {
    const m = String(raw).trim().replace(/^v/i, '').match(/^(\d+)(?:\.(\d+))?(?:\.(\d+))?/);
    return m ? [Number(m[1]), Number(m[2] ?? 0), Number(m[3] ?? 0)] : null;
}

function compareSemver(a, b) {
    for (let i = 0; i < 3; i++) {
        if (a[i] !== b[i]) {
            return a[i] - b[i];
        }
    }
    return 0;
}

/** Evaluate whether a locked Composer version satisfies a standard Composer version constraint (`^`, `~`, `>=`, `|`, etc.). */
export function satisfiesComposerConstraint(version, constraint) {
    const v = parseSemver(version);
    if (!v) {
        return true;
    }
    const branches = constraint.split(/\|\|?/).map((s) => s.trim()).filter(Boolean);
    if (0 === branches.length) {
        return true;
    }
    return branches.some((branch) => {
        const parts = branch.split(/[,\s]+/).map((s) => s.trim()).filter(Boolean);
        return parts.every((part) => {
            if ('*' === part) {
                return true;
            }
            if (part.startsWith('^')) {
                const base = parseSemver(part.slice(1));
                if (!base) return true;
                const upper = base[0] > 0 ? [base[0] + 1, 0, 0] : base[1] > 0 ? [0, base[1] + 1, 0] : [0, 0, base[2] + 1];
                return compareSemver(v, base) >= 0 && compareSemver(v, upper) < 0;
            }
            if (part.startsWith('~')) {
                const raw = part.slice(1);
                const base = parseSemver(raw);
                if (!base) return true;
                const dots = (raw.match(/\./g) ?? []).length;
                const upper = dots >= 2 ? [base[0], base[1] + 1, 0] : [base[0] + 1, 0, 0];
                return compareSemver(v, base) >= 0 && compareSemver(v, upper) < 0;
            }
            const opMatch = part.match(/^(>=|<=|>|<|==|=)(.+)$/);
            if (opMatch) {
                const target = parseSemver(opMatch[2]);
                if (!target) return true;
                const cmp = compareSemver(v, target);
                return '>=' === opMatch[1] ? cmp >= 0 : '<=' === opMatch[1] ? cmp <= 0 : '>' === opMatch[1] ? cmp > 0 : '<' === opMatch[1] ? cmp < 0 : 0 === cmp;
            }
            const exact = parseSemver(part);
            return exact ? 0 === compareSemver(v, exact) : true;
        });
    });
}

/** Load locked Composer package versions from `test-host/composer.lock` (if present). */
export function loadLockedComposerVersions(root) {
    const lockPath = join(root, 'test-host', 'composer.lock');
    if (!existsSync(lockPath)) {
        return new Map();
    }
    const lock = JSON.parse(readFileSync(lockPath, 'utf8'));
    const map = new Map();
    for (const pkg of [...(lock.packages ?? []), ...(lock['packages-dev'] ?? [])]) {
        if (pkg?.name && pkg?.version) {
            map.set(pkg.name, String(pkg.version));
        }
    }
    return map;
}

/** Load every recipe's manifest, copy-files, and README from `root`. */
export function loadKitContracts(root) {
    const kit = {};
    for (const recipe of listRecipes(root)) {
        const manifest = JSON.parse(readFileSync(join(root, recipe, 'manifest.json'), 'utf8'));
        const files = {};
        for (const [source, destination] of Object.entries(manifest['copy-files'] ?? {})) {
            const from = join(root, recipe, source);
            if (existsSync(from) && statSync(from).isDirectory()) {
                for (const rel of walkFiles(from, '', () => true, { skipDotDirs: true, skipDotFiles: true })) {
                    files[posix.join(destination, rel)] = readFileSync(join(from, rel), 'utf8');
                }
            }
        }
        const readmePath = join(root, recipe, 'README.md');
        const readme = existsSync(readmePath) ? readFileSync(readmePath, 'utf8') : null;
        kit[recipe] = { manifest, files, readme };
    }
    return kit;
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? '').href) {
    const problems = checkRecipeContracts(loadKitContracts(REPO_ROOT), {
        lockedComposer: loadLockedComposerVersions(REPO_ROOT),
    });
    problems.forEach((problem) => console.error(problem));
    if (problems.length > 0) {
        process.exit(1);
    }
    console.log(`recipe-contracts: ${listRecipes(REPO_ROOT).length} recipes checked, all manifest dependencies, component props, and template contracts valid`);
}
