import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { checkContrast } from '../contrast/check.mjs';

const root = fileURLToPath(new URL('../../', import.meta.url));
const require = createRequire(import.meta.url);
const kitCss = () => readFileSync(`${root}theme/assets/styles/uxor.css`, 'utf8');

// Tailwind CSS v4 OKLCH palette subset used when tools-cases runs before `npm ci`.
const fallbackPalette = {
    'color-blue-500': 'oklch(62.3% 0.214 259.815)',
    'color-blue-700': 'oklch(48.8% 0.243 264.376)',
    'color-emerald-50': 'oklch(97.9% 0.021 166.113)',
    'color-emerald-100': 'oklch(95% 0.052 163.051)',
    'color-emerald-200': 'oklch(90.5% 0.093 164.15)',
    'color-emerald-300': 'oklch(84.5% 0.143 164.978)',
    'color-emerald-600': 'oklch(59.6% 0.145 163.225)',
    'color-emerald-700': 'oklch(50.8% 0.118 165.612)',
    'color-emerald-800': 'oklch(43.2% 0.095 166.913)',
    'color-emerald-900': 'oklch(37.8% 0.077 168.94)',
    'color-emerald-950': 'oklch(26.2% 0.051 172.552)',
    'color-gray-50': 'oklch(98.5% 0.002 247.839)',
    'color-gray-100': 'oklch(96.7% 0.003 264.542)',
    'color-gray-200': 'oklch(92.8% 0.006 264.531)',
    'color-gray-300': 'oklch(87.2% 0.01 258.338)',
    'color-gray-400': 'oklch(70.7% 0.022 261.325)',
    'color-gray-500': 'oklch(55.1% 0.027 264.364)',
    'color-gray-600': 'oklch(44.6% 0.03 256.802)',
    'color-gray-700': 'oklch(37.3% 0.034 259.733)',
    'color-gray-800': 'oklch(27.8% 0.033 256.848)',
    'color-gray-900': 'oklch(21% 0.034 264.665)',
    'color-gray-950': 'oklch(13% 0.028 261.692)',
    'color-indigo-700': 'oklch(45.7% 0.24 277.023)',
    'color-lime-600': 'oklch(64.8% 0.2 131.684)',
    'color-lime-700': 'oklch(53.2% 0.157 131.589)',
    'color-orange-50': 'oklch(98% 0.016 73.684)',
    'color-orange-100': 'oklch(95.4% 0.038 75.164)',
    'color-orange-200': 'oklch(90.1% 0.076 70.697)',
    'color-orange-300': 'oklch(83.7% 0.128 66.29)',
    'color-orange-500': 'oklch(70.5% 0.213 47.604)',
    'color-orange-600': 'oklch(64.6% 0.222 41.116)',
    'color-orange-700': 'oklch(55.3% 0.195 38.402)',
    'color-orange-800': 'oklch(47% 0.157 37.304)',
    'color-orange-900': 'oklch(40.8% 0.123 38.172)',
    'color-orange-950': 'oklch(26.6% 0.079 36.259)',
    'color-pink-500': 'oklch(65.6% 0.241 354.308)',
    'color-pink-600': 'oklch(59.2% 0.249 0.584)',
    'color-purple-500': 'oklch(62.7% 0.265 303.9)',
    'color-purple-600': 'oklch(55.8% 0.288 302.321)',
    'color-rose-50': 'oklch(96.9% 0.015 12.422)',
    'color-rose-100': 'oklch(94.1% 0.03 12.58)',
    'color-rose-200': 'oklch(89.2% 0.058 10.001)',
    'color-rose-300': 'oklch(81% 0.117 11.638)',
    'color-rose-500': 'oklch(64.5% 0.246 16.439)',
    'color-rose-700': 'oklch(51.4% 0.222 16.935)',
    'color-rose-800': 'oklch(45.5% 0.188 13.697)',
    'color-rose-900': 'oklch(41% 0.159 10.272)',
    'color-rose-950': 'oklch(27.1% 0.105 12.094)',
    'color-teal-500': 'oklch(70.4% 0.14 182.503)',
    'color-teal-600': 'oklch(60% 0.118 184.704)',
    'color-teal-700': 'oklch(51.1% 0.096 186.391)',
    'color-violet-700': 'oklch(49.1% 0.27 292.581)',
    'color-white': '#fff',
};

function testPalette() {
    try {
        require.resolve('tailwindcss/theme.css');
        return undefined;
    } catch {
        return fallbackPalette;
    }
}

test('theme/assets/styles/uxor.css passes every WCAG contrast pair in light and dark modes', () => {
    const { failures, results } = checkContrast(kitCss(), undefined, {}, testPalette());
    assert.equal(failures, 0, results.filter((r) => !r.ok).map((r) => `${r.theme} ${r.pair.fg}/${r.pair.bg}=${r.value.toFixed(2)}`).join('\n'));
    assert.ok(results.length > 0);
});

test('overriding only --uxor-brand re-themes brand roles and preserves WCAG contrast across hues', () => {
    const css = kitCss();
    const palette = testPalette();
    const baseResults = checkContrast(css, undefined, {}, palette).results;
    const baseLight = baseResults.find((r) => r.theme === 'light' && r.pair.fg === 'fg-on-brand' && r.pair.bg === 'brand');
    const baseDark = baseResults.find((r) => r.theme === 'dark' && r.pair.fg === 'fg-on-brand' && r.pair.bg === 'brand');
    const hues = [
        'var(--color-emerald-700)',
        'var(--color-teal-700)',
        'var(--color-indigo-700)',
        'var(--color-violet-700)',
        'var(--color-rose-700)',
        'var(--color-orange-700)',
        '#0f766e',
        '#6d28d9',
    ];
    for (const hue of hues) {
        const { failures, results } = checkContrast(css, undefined, { root: { 'uxor-brand': hue } }, palette);
        const bad = results.filter((r) => !r.ok).map((r) => `${r.theme} ${r.pair.fg}/${r.pair.bg}=${r.value.toFixed(2)}<${r.pair.min}`);
        assert.equal(failures, 0, `${hue} failed:\n${bad.join('\n')}`);
        const curLight = results.find((r) => r.theme === 'light' && r.pair.fg === 'fg-on-brand' && r.pair.bg === 'brand');
        const curDark = results.find((r) => r.theme === 'dark' && r.pair.fg === 'fg-on-brand' && r.pair.bg === 'brand');
        assert.notEqual(curLight.value.toFixed(4), baseLight.value.toFixed(4), `--uxor-brand=${hue} must change light brand contrast`);
        assert.notEqual(curDark.value.toFixed(4), baseDark.value.toFixed(4), `--uxor-brand=${hue} must change dark brand contrast`);
    }
});

test('color-mix(in oklch, ...) rejects low-contrast pairs', () => {
    const css = `
        :root { --uxor-brand: #ffffff; }
        @theme {
            --color-brand: var(--uxor-brand);
            --color-fg-on-brand: color-mix(in oklch, var(--color-brand) 90%, black);
        }
        .dark {
            --color-brand: var(--uxor-brand);
        }
    `;
    const pairs = [{ fg: 'fg-on-brand', bg: 'brand', min: 4.5, usage: 'synthetic low-contrast check' }];
    const { failures } = checkContrast(css, pairs, {}, {});
    assert.equal(failures, 2);
});

test('color-mix(in oklch, ...) rejects translucent and out-of-range weights', () => {
    const pairs = [{ fg: 'fg', bg: 'bg', min: 4.5, usage: 'synthetic weight validation' }];
    for (const [label, mix, pattern] of [
        ['translucent sum < 100%', 'color-mix(in oklch, black 1%, black 1%)', /translucent/i],
        ['zero weights', 'color-mix(in oklch, black 0%, white 0%)', /translucent/i],
        ['percentage > 100%', 'color-mix(in oklch, black 120%, white)', /invalid.*percentage/i],
        ['negative percentage', 'color-mix(in oklch, black -10%, white 100%)', /invalid.*percentage/i],
    ]) {
        const css = `@theme { --color-fg: ${mix}; --color-bg: white; } .dark {}`;
        assert.throws(() => checkContrast(css, pairs, {}, {}), pattern, label);
    }
    const over100 = `@theme { --color-fg: color-mix(in oklch, black 80%, black 80%); --color-bg: white; } .dark {}`;
    assert.equal(checkContrast(over100, pairs, {}, {}).failures, 0);
});
