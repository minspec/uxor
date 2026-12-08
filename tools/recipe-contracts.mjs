#!/usr/bin/env node
// Static contract checker for UXor recipes (templates, manifests, and README Twig examples).
// Catches cross-recipe defects that the test host (which installs every recipe and package globally)
// and Twig syntax linting cannot detect on their own:
//
// - Direct manifest.json dependencies.recipe & dependencies.composer completeness (no accidental transitive reliance);
// - Valid <twig:Component prop="value"> enum / CVA variant literals, boolean `:prop="true"` bindings,
//   and `in [...]` allowlists feeding child component variants;
// - No duplicate `form_errors(form)` alongside `form_widget(form)` on the same rendering path;
// - No `app.flashes` inside templates or README examples extending `layouts/*` (base.html.twig drains flashes into toasts);
// - No `data-turbo-temporary` in recipe templates (use `uxor-ephemeral`; see docs/NOTES.md);
// - No `logout_path(` in recipe templates or README examples (leaks CSRF token in query string).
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
                const rawAttrs = clean.slice(match.index + match[0].length, i).replace(/\/\s*$/, '');
                tags.push({ name, rawAttrs, index: match.index });
                break;
            }
            i++;
        }
    }
    return tags;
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
 */
export function checkRecipeContracts(kit) {
    const problems = [];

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
            if (/\blogout_path\s*\(/.test(clean)) {
                problems.push(
                    `${where}: do not use logout_path() (appends CSRF token in URL query string); use path('app_logout') with a POST form`,
                );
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
                }
                if (/\{%-?\s*extends\s+['"]layouts\//.test(clean) && /\bapp\.flashes\b/.test(clean)) {
                    problems.push(
                        `${where}: uses app.flashes inside a template extending layouts/*; layouts/base.html.twig drains app.flashes into toasts before the page body renders`,
                    );
                }
                if (/\blogout_path\s*\(/.test(clean)) {
                    problems.push(
                        `${where}: uses logout_path() (leaks CSRF token in query string); use path('app_logout') with a POST form`,
                    );
                }
            });
        }
    }

    return problems;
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
    const problems = checkRecipeContracts(loadKitContracts(REPO_ROOT));
    problems.forEach((problem) => console.error(problem));
    if (problems.length > 0) {
        process.exit(1);
    }
    console.log(`recipe-contracts: ${listRecipes(REPO_ROOT).length} recipes checked, all manifest dependencies, component props, and template contracts valid`);
}
