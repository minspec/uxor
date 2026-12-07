#!/usr/bin/env node
/*
 * Token contrast gate: resolves the color roles of theme/assets/styles/uxor.css (root seed, light: @theme, dark: .dark) through
 * Tailwind's palette (tailwindcss/theme.css, OKLCH) and CSS color-mix(in oklch, ...), converts them to sRGB and
 * checks every pair of pairs.json against its WCAG 2 contrast minimum, in both themes. Exits 1 on any failure.
 *
 * Usage: node tools/contrast/check.mjs [theme/assets/styles/uxor.css]
 */
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../../', import.meta.url));
const require = createRequire(import.meta.url);
const defaultPairs = JSON.parse(readFileSync(new URL('./pairs.json', import.meta.url), 'utf8'));

let cachedPalette = null;
function defaultPalette() {
    if (cachedPalette === null) {
        const themeCss = readFileSync(require.resolve('tailwindcss/theme.css'), 'utf8');
        cachedPalette = declarations(themeCss);
    }
    return cachedPalette;
}

const stripComments = (css) => css.replace(/\/\*[\s\S]*?\*\//g, '');
const declarations = (css) =>
    Object.fromEntries([...stripComments(css).matchAll(/--([\w-]+)\s*:\s*([^;]+);/g)].map((m) => [m[1], m[2].trim()]));

const block = (css, selector, { optional = false } = {}) => {
    const clean = stripComments(css);
    const match = clean.match(new RegExp(`(?:^|[\\s{};])${selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\s*\\{`));
    if (!match) {
        if (optional) return '';
        throw new Error(`No "${selector} {" block in stylesheet`);
    }
    const open = clean.indexOf('{', match.index);
    let depth = 0;
    for (let i = open; i < clean.length; i++) {
        if (clean[i] === '{') depth++;
        if (clean[i] === '}' && --depth === 0) return clean.slice(open, i + 1);
    }
    throw new Error(`Unclosed "${selector}" block`);
};

const srgbToLinear = (c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
const linearToSrgb = (c) => Math.min(1, Math.max(0, c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055));

function rgbToOklch([r, g, b]) {
    const [lr, lg, lb] = [srgbToLinear(r), srgbToLinear(g), srgbToLinear(b)];
    const l = Math.cbrt(0.4122214708 * lr + 0.5363325363 * lg + 0.0514459929 * lb);
    const m = Math.cbrt(0.2119034982 * lr + 0.6806995451 * lg + 0.1073969566 * lb);
    const s = Math.cbrt(0.0883024619 * lr + 0.2817188376 * lg + 0.6299787005 * lb);
    const L = 0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s;
    const a = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s;
    const bv = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s;
    const C = Math.hypot(a, bv);
    const H = C < 1e-6 ? Number.NaN : ((Math.atan2(bv, a) * 180) / Math.PI + 360) % 360;
    return [L, C, H];
}

function oklchToRgb([L, C, H]) {
    const h = Number.isNaN(H) ? 0 : (H * Math.PI) / 180;
    const [a, bv] = [C * Math.cos(h), C * Math.sin(h)];
    const l = (L + 0.3963377774 * a + 0.2158037573 * bv) ** 3;
    const m = (L - 0.1055613458 * a - 0.0638541728 * bv) ** 3;
    const s = (L - 0.0894841775 * a - 1.291485548 * bv) ** 3;
    return [
        linearToSrgb(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s),
        linearToSrgb(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s),
        linearToSrgb(-0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s),
    ];
}

function splitTopLevel(str) {
    const parts = [];
    let depth = 0;
    let start = 0;
    for (let i = 0; i < str.length; i++) {
        if (str[i] === '(') depth++;
        else if (str[i] === ')') depth--;
        else if (str[i] === ',' && depth === 0) {
            parts.push(str.slice(start, i).trim());
            start = i + 1;
        }
    }
    parts.push(str.slice(start).trim());
    return parts;
}

function parseMixArg(arg) {
    // Handles "<color>", "<color> <pct>%", or "<pct>% <color>"
    const trailing = arg.match(/^(.*\S)\s+(-?[\d.]+)%$/);
    if (trailing) return { color: trailing[1].trim(), pct: Number(trailing[2]) };
    const leading = arg.match(/^(-?[\d.]+)%\s+(\S.*)$/);
    if (leading) return { color: leading[2].trim(), pct: Number(leading[1]) };
    return { color: arg.trim(), pct: null };
}

function mixOklch(c1, w1, c2, w2) {
    const total = w1 + w2;
    const p1 = w1 / total;
    const p2 = w2 / total;
    const L = c1[0] * p1 + c2[0] * p2;
    const C = c1[1] * p1 + c2[1] * p2;
    let H;
    if (Number.isNaN(c1[2]) && Number.isNaN(c2[2])) H = Number.NaN;
    else if (Number.isNaN(c1[2])) H = c2[2];
    else if (Number.isNaN(c2[2])) H = c1[2];
    else {
        let d = c2[2] - c1[2];
        if (d > 180) d -= 360;
        if (d < -180) d += 360;
        H = (c1[2] + d * p2 + 360) % 360;
    }
    return [L, C, H];
}

function evalToOklch(value, scope, palette, seen) {
    const trimmed = value.trim();
    if (trimmed === 'white') return [1, 0, Number.NaN];
    if (trimmed === 'black') return [0, 0, Number.NaN];

    let m;
    if ((m = trimmed.match(/^var\(\s*--([\w-]+)\s*\)$/))) {
        return resolveOklch(m[1], scope, palette, new Set(seen));
    }
    if ((m = trimmed.match(/^color-mix\(\s*in\s+oklch\s*,([\s\S]+)\)$/i))) {
        const args = splitTopLevel(m[1]);
        if (args.length !== 2) throw new Error(`Unsupported color-mix arguments "${trimmed}"`);
        const a = parseMixArg(args[0]);
        const b = parseMixArg(args[1]);
        let p1 = a.pct;
        let p2 = b.pct;
        if (p1 === null && p2 === null) [p1, p2] = [50, 50];
        else if (p1 === null) p1 = 100 - p2;
        else if (p2 === null) p2 = 100 - p1;
        if (!Number.isFinite(p1) || !Number.isFinite(p2) || p1 < 0 || p2 < 0 || p1 > 100 || p2 > 100) {
            throw new Error(`Invalid color-mix percentages in "${trimmed}"`);
        }
        if (p1 + p2 < 100) {
            throw new Error(`Unsupported translucent color-mix (weights sum to ${p1 + p2}% < 100%) in "${trimmed}"`);
        }
        return mixOklch(evalToOklch(a.color, scope, palette, seen), p1, evalToOklch(b.color, scope, palette, seen), p2);
    }
    if ((m = trimmed.match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/i))) {
        const hex = m[1].length === 3 ? [...m[1]].map((c) => c + c).join('') : m[1];
        return rgbToOklch([0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255));
    }
    if ((m = trimmed.match(/^oklch\(\s*([\d.]+)%\s+([\d.]+)\s+([\d.]+)\s*\)$/))) {
        return [Number(m[1]) / 100, Number(m[2]), Number(m[3])];
    }
    throw new Error(`Unsupported color value "${trimmed}"`);
}

function resolveOklch(propName, scope, palette, seen = new Set()) {
    if (seen.has(propName)) throw new Error(`Circular color "${propName}"`);
    seen.add(propName);
    const value = scope[propName] ?? palette[propName];
    if (value === undefined) throw new Error(`Unknown color "${propName}"`);
    return evalToOklch(value, scope, palette, seen);
}

const luminance = (rgb) => {
    const [r, g, b] = rgb.map(srgbToLinear);
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};

const ratio = (fgOklch, bgOklch) => {
    const [a, b] = [luminance(oklchToRgb(fgOklch)), luminance(oklchToRgb(bgOklch))].sort((x, y) => y - x);
    return (a + 0.05) / (b + 0.05);
};

export function checkContrast(kitCss, pairs = defaultPairs, overrides = {}, palette = defaultPalette()) {
    const rootVars = declarations(block(kitCss, ':root', { optional: true }));
    const themeVars = declarations(block(kitCss, '@theme'));
    const darkVars = declarations(block(kitCss, '.dark'));
    const light = { ...rootVars, ...themeVars, ...(overrides.root ?? {}), ...(overrides.light ?? {}) };
    const scopes = {
        light,
        dark: { ...light, ...darkVars, ...(overrides.root ?? {}), ...(overrides.dark ?? {}) },
    };

    const results = [];
    let failures = 0;
    for (const pair of pairs) {
        for (const theme of pair.themes ?? ['light', 'dark']) {
            const value = ratio(
                resolveOklch(`color-${pair.fg}`, scopes[theme], palette),
                resolveOklch(`color-${pair.bg}`, scopes[theme], palette),
            );
            const ok = value >= pair.min;
            if (!ok) failures++;
            results.push({ ok, theme, value, pair });
        }
    }
    return { failures, results };
}

if (process.argv[1] && fileURLToPath(import.meta.url) === resolve(process.argv[1])) {
    const kitCss = readFileSync(process.argv[2] ?? `${root}theme/assets/styles/uxor.css`, 'utf8');
    const { failures, results } = checkContrast(kitCss);
    for (const { ok, theme, value, pair } of results) {
        console.log(`${ok ? 'ok  ' : 'FAIL'} ${theme.padEnd(5)} ${value.toFixed(2).padStart(5)} ≥ ${pair.min}  ${pair.fg} on ${pair.bg}  (${pair.usage})`);
    }
    console.log(failures ? `\n${failures} pair(s) below their minimum.` : `\nAll ${defaultPairs.length} pairs pass in both themes.`);
    process.exit(failures ? 1 : 0);
}
