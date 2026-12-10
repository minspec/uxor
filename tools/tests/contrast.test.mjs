import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { checkContrast } from '../contrast/check.mjs';

const root = fileURLToPath(new URL('../../', import.meta.url));
const kitCss = () => readFileSync(`${root}theme/assets/styles/uxor.css`, 'utf8');

test('theme/assets/styles/uxor.css passes every WCAG contrast pair in light and dark modes', () => {
    const { failures, results } = checkContrast(kitCss());
    assert.equal(failures, 0, results.filter((r) => !r.ok).map((r) => `${r.theme} ${r.pair.fg}/${r.pair.bg}=${r.value.toFixed(2)}`).join('\n'));
    assert.ok(results.length > 0);
});

test('overriding only --uxor-brand re-themes brand roles and preserves WCAG contrast across hues', () => {
    const css = kitCss();
    const baseResults = checkContrast(css).results;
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
        const { failures, results } = checkContrast(css, undefined, { root: { 'uxor-brand': hue } });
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
