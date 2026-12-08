// Tests for tools/recipe-contracts.mjs: proves detection of missing direct manifest dependencies,
// invalid component prop/CVA values, forwarded allowlist mismatches, string booleans, duplicate
// form_errors(form) alongside form_widget(form), app.flashes under layouts/*, data-turbo-temporary,
// and logout_path() leaks — plus verifies the real kit passes cleanly.
// Run: node --test tools/tests/*.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { checkRecipeContracts, loadKitContracts, parseComponentSchema } from '../recipe-contracts.mjs';

const baseBadge = {
    manifest: {
        dependencies: {
            recipe: ['attributes'],
            composer: ['symfony/ux-twig-component:^3.5', 'twig/html-extra:^3.24.0', 'tales-from-a-dev/twig-tailwind-extra:^1.3.0'],
        },
    },
    files: {
        'templates/components/Badge.html.twig': `
{%- props
    ## 'brand'|'gray'|'success' Variant.
    variant = 'brand',
    ## 'default'|'lg' Size.
    size = 'default',
    ## boolean Dismissible flag.
    dismissible = false
-%}
{%- set attributes = attributes|uxor_safe_attributes -%}
{%- set style = html_cva(base: 'inline-flex', variants: { variant: { brand: 'a', gray: 'b', success: 'c' }, size: { default: 'px-1.5', lg: 'px-2' } }) -%}
<span class="{{ style.apply({variant: variant, size: size})|tailwind_classes }}"></span>`,
    },
    readme: null,
};

const baseAttributes = { manifest: {}, files: {}, readme: null };

test('parseComponentSchema reads props doc enums, boolean flags, and CVA variant keys', () => {
    const schema = parseComponentSchema(baseBadge.files['templates/components/Badge.html.twig']);
    assert.deepEqual([...schema.props.get('size').enumValues], ['default', 'lg']);
    assert.equal(schema.props.get('dismissible').isBoolean, true);
    assert.deepEqual([...schema.cvaVariants.get('variant')], ['brand', 'gray', 'success']);
});

test('healthy kit passes with zero problems', () => {
    const kit = {
        attributes: baseAttributes,
        badge: baseBadge,
        card: {
            manifest: {
                dependencies: {
                    recipe: ['badge'],
                    composer: ['symfony/ux-twig-component:^3.5', 'symfony/ux-icons'],
                },
            },
            files: {
                'templates/components/Card.html.twig': `
{%- props variant = 'brand' -%}
{%- set _v = variant in ['brand', 'gray'] ? variant : 'brand' -%}
<twig:Badge :variant="_v" size="default" :dismissible="true" />
<twig:ux:icon name="lucide:check" />`,
            },
            readme: '```twig\n<twig:Badge variant="gray" size="lg" :dismissible="false" />\n```',
        },
    };
    assert.deepEqual(checkRecipeContracts(kit), []);
});

test('catches invalid literal prop enum values (e.g. Badge size="sm") in templates and READMEs', () => {
    const kit = {
        attributes: baseAttributes,
        badge: baseBadge,
        panel: {
            manifest: { dependencies: { recipe: ['badge'], composer: ['symfony/ux-twig-component:^3.5'] } },
            files: { 'templates/components/Panel.html.twig': '<twig:Badge variant="brand" size="sm" />' },
            readme: '```twig\n<twig:Badge size="sm" />\n```',
        },
    };
    const problems = checkRecipeContracts(kit);
    assert.equal(problems.length, 2);
    assert.match(problems[0], /size="sm".*expected one of: default, lg/);
    assert.match(problems[1], /README\.md#fence-1.*size="sm"/);
});

test('catches invalid values inside allowlists forwarded to a child component (e.g. Alert info)', () => {
    const kit = {
        attributes: baseAttributes,
        badge: baseBadge,
        panel: {
            manifest: { dependencies: { recipe: ['badge'], composer: ['symfony/ux-twig-component:^3.5'] } },
            files: {
                'templates/components/Panel.html.twig': `
{%- set _v = feedbackVariant in ['brand', 'info'] ? feedbackVariant : 'brand' -%}
<twig:Badge :variant="_v" />`,
            },
            readme: null,
        },
    };
    const problems = checkRecipeContracts(kit);
    assert.equal(problems.length, 1);
    assert.match(problems[0], /forwards unsupported value\(s\) \[info\]/);
});

test('catches string "true"/"false" passed to boolean props', () => {
    const kit = {
        attributes: baseAttributes,
        badge: baseBadge,
        panel: {
            manifest: { dependencies: { recipe: ['badge'], composer: ['symfony/ux-twig-component:^3.5'] } },
            files: { 'templates/components/Panel.html.twig': '<twig:Badge dismissible="true" />' },
            readme: null,
        },
    };
    const problems = checkRecipeContracts(kit);
    assert.equal(problems.length, 1);
    assert.match(problems[0], /use :dismissible="true"/);
});

test('catches missing direct recipe and composer dependencies (including symfony/ux-icons)', () => {
    const kit = {
        attributes: baseAttributes,
        badge: baseBadge,
        panel: {
            manifest: { dependencies: { recipe: [], composer: [] } },
            files: {
                'templates/components/Panel.html.twig': `
{%- set attributes = attributes|uxor_safe_attributes -%}
<twig:Badge /><twig:ux:icon name="lucide:check" /><div class="{{ 'p-4'|tailwind_classes }}"></div>`,
            },
            readme: null,
        },
    };
    const problems = checkRecipeContracts(kit);
    assert.ok(problems.some((p) => p.includes('missing direct recipe dependency "attributes"')));
    assert.ok(problems.some((p) => p.includes('missing direct recipe dependency "badge"')));
    assert.ok(problems.some((p) => p.includes('missing direct composer dependency "symfony/ux-icons"')));
    assert.ok(problems.some((p) => p.includes('missing direct composer dependency "symfony/ux-twig-component"')));
    assert.ok(problems.some((p) => p.includes('missing direct composer dependency "tales-from-a-dev/twig-tailwind-extra"')));
});

test('catches duplicate form_errors(form) alongside form_widget(form), app.flashes in layouts/*, data-turbo-temporary, and logout_path()', () => {
    const kit = {
        attributes: baseAttributes,
        bad: {
            manifest: { dependencies: { recipe: [], composer: [] } },
            files: {
                'templates/components/Bad.html.twig': `
<div data-turbo-temporary>{{ form_errors(form) }}{{ form_widget(form) }}</div>`,
            },
            readme: [
                '```twig',
                "{% extends 'layouts/settings.html.twig' %}",
                '<twig:Bad :feedback="app.flashes(\'success\')|first" :logoutAction="logout_path()" />',
                '```',
            ].join('\n'),
        },
    };
    const problems = checkRecipeContracts(kit);
    assert.ok(problems.some((p) => p.includes('data-turbo-temporary')));
    assert.ok(problems.some((p) => p.includes('form_errors(form) alongside form_widget(form)')));
    assert.ok(problems.some((p) => p.includes('app.flashes inside a template extending layouts/*')));
    assert.ok(problems.some((p) => p.includes('logout_path()')));
});

test('the real kit passes all recipe contract checks', () => {
    const kit = loadKitContracts(fileURLToPath(new URL('../..', import.meta.url)));
    assert.deepEqual(checkRecipeContracts(kit), []);
});
