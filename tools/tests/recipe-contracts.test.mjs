// Tests for tools/recipe-contracts.mjs: proves detection of missing direct manifest dependencies,
// invalid component prop/CVA values, forwarded allowlist mismatches, string booleans, duplicate
// form_errors(form) alongside form_widget(form), app.flashes under layouts/*, data-turbo-temporary,
// and logout_path() leaks — plus verifies the real kit passes cleanly.
// Run: node --test tools/tests/*.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { checkRecipeContracts, loadKitContracts, loadLockedComposerVersions, parseComponentSchema, satisfiesComposerConstraint } from '../recipe-contracts.mjs';

const baseBadge = {
    manifest: {
        dependencies: {
            recipe: ['attributes'],
            composer: ['twig/extra-bundle', 'symfony/ux-twig-component:^3.5', 'twig/html-extra:^3.24.0', 'tales-from-a-dev/twig-tailwind-extra:^1.3.0'],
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

test('catches duplicate form_errors(form) alongside form_widget(form), app.flashes in layouts/*, data-turbo-temporary, and logout_path()/logout_url()', () => {
    const kit = {
        attributes: baseAttributes,
        bad: {
            manifest: { dependencies: { recipe: [], composer: [] } },
            files: {
                'templates/components/Bad.html.twig': `
<div data-turbo-temporary>{{ form_errors(form) }}{{ form_widget(form) }}<a href="{{ logout_url() }}">Out</a></div>`,
            },
            readme: [
                '```twig',
                "{% extends 'layouts/settings.html.twig' %}",
                '<twig:Bad :feedback="app.flashes(\'success\')|first" :logoutAction="logout_path()" />',
                '```',
                '```twig',
                '<a href="{{ logout_url() }}">Sign out</a>',
                '```',
            ].join('\n'),
        },
    };
    const problems = checkRecipeContracts(kit);
    assert.ok(problems.some((p) => p.includes('data-turbo-temporary')));
    assert.ok(problems.some((p) => p.includes('form_errors(form) alongside form_widget(form)')));
    assert.ok(problems.some((p) => p.includes('app.flashes inside a template extending layouts/*')));
    assert.ok(problems.some((p) => p.includes('Bad.html.twig') && p.includes('logout_url()')));
    assert.ok(problems.some((p) => p.includes('README.md#fence-1') && p.includes('logout_path()')));
    assert.ok(problems.some((p) => p.includes('README.md#fence-2') && p.includes('logout_url()')));
});

test('enforces same_origin policy on POST <form> actions and blocks secret values in CopyButton value prop', () => {
    const baseCopy = {
        manifest: { dependencies: { recipe: ['attributes'], composer: ['symfony/ux-twig-component:^3.5'] } },
        files: {
            'templates/components/CopyButton.html.twig': '{%- props value = null, target = null -%}<span></span>',
        },
        readme: null,
    };
    const failingKit = {
        attributes: baseAttributes,
        'copy-button': baseCopy,
        badform: {
            manifest: { dependencies: { recipe: ['attributes', 'copy-button'], composer: ['symfony/ux-twig-component:^3.5'] } },
            files: {
                'templates/components/BadForm.html.twig': `
{%- set _http_action = action|uxor_safe_url('http', null) -%}
{%- if _http_action is not null -%}
<form action="{{ _http_action }}" method="post"><input type="hidden" name="_token" value="{{ token }}"></form>
{%- endif -%}
<form method="post" action="{{ rawAction }}"><input type="hidden" name="_token" value="{{ token }}"></form>
{%- set _unguarded = action|uxor_safe_url('same_origin', null) -%}
<form action="{{ _unguarded }}" method="post"><input type="hidden" name="_token" value="{{ token }}"></form>
<twig:CopyButton :value="createdToken" />`,
            },
            readme: null,
        },
    };
    const problems = checkRecipeContracts(failingKit);
    assert.ok(problems.some((p) => p.includes('_http_action') && p.includes("uxor_safe_url('same_origin', null)")));
    assert.ok(problems.some((p) => p.includes('rawAction') && p.includes("uxor_safe_url('same_origin', null)")));
    assert.ok(problems.some((p) => p.includes('_unguarded') && p.includes('enclosing Twig {% if %} guard')));
    assert.ok(problems.some((p) => p.includes('CopyButton') && p.includes('createdToken')));

    const passingKit = {
        attributes: baseAttributes,
        'copy-button': baseCopy,
        goodform: {
            manifest: { dependencies: { recipe: ['attributes', 'copy-button'], composer: ['symfony/ux-twig-component:^3.5'] } },
            files: {
                'templates/components/GoodForm.html.twig': `
{%- set _action = action is not null ? action|uxor_safe_url('same_origin', null) : null -%}
{%- if _action is not null -%}
<form action="{{ _action }}" method="post"><input type="hidden" name="_token" value="{{ token }}"></form>
{%- endif -%}
<form method="get" action="{{ view.path }}"></form>
<twig:CopyButton target="#secret-code" />`,
            },
            readme: null,
        },
    };
    assert.deepEqual(checkRecipeContracts(passingKit), []);
});

test('requires twig/extra-bundle for html_cva() and rejects composer constraints excluding test-host locked versions', () => {
    const kit = {
        attributes: baseAttributes,
        widget: {
            manifest: {
                dependencies: {
                    recipe: ['attributes'],
                    composer: ['twig/html-extra:^3.24.0', 'symfony/ux-icons:^2.20', 'symfony/ux-twig-component:^3.5'],
                },
            },
            files: {
                'templates/components/Widget.html.twig': `
{%- set s = html_cva(base: 'block') -%}
<div class="{{ s.apply() }}"><twig:ux:icon name="lucide:check" /></div>`,
            },
            readme: null,
        },
    };
    const problems = checkRecipeContracts(kit, {
        lockedComposer: new Map([['symfony/ux-icons', '3.8.1']]),
    });
    assert.ok(problems.some((p) => p.includes('missing direct composer dependency "twig/extra-bundle"')));
    assert.ok(problems.some((p) => p.includes('symfony/ux-icons:^2.20') && p.includes('3.8.1')));
    assert.equal(satisfiesComposerConstraint('3.8.1', '^2.20|^3.0'), true);
    assert.equal(satisfiesComposerConstraint('3.8.1', '^2.20'), false);
    assert.equal(satisfiesComposerConstraint('3.8.1', '^3.5'), true);
});

test('catches outer component props shadowed inside nested <twig:Child> blocks unless passed or aliased', () => {
    const childRecipe = {
        manifest: { dependencies: { recipe: ['attributes'], composer: ['symfony/ux-twig-component:^3.5'] } },
        files: {
            'templates/components/ConfirmBox.html.twig':
                '{%- props confirmLabel = \'Confirm\' -%}<div>{% block confirm %}{{ confirmLabel }}{% endblock %}</div>',
        },
        readme: null,
    };
    const failingKit = {
        attributes: baseAttributes,
        'confirm-box': childRecipe,
        wrapper: {
            manifest: { dependencies: { recipe: ['attributes', 'confirm-box'], composer: ['symfony/ux-twig-component:^3.5'] } },
            files: {
                'templates/components/Wrapper.html.twig': `
{%- props confirmLabel = 'Delete permanently' -%}
<twig:ConfirmBox>
    <twig:block name="confirm"><button type="submit">{{ confirmLabel ~ '' }}</button></twig:block>
</twig:ConfirmBox>`,
            },
            readme: null,
        },
    };
    const problems = checkRecipeContracts(failingKit);
    assert.ok(problems.some((p) => p.includes('outer prop "confirmLabel"') && p.includes('<twig:ConfirmBox>')));

    const passingKit = {
        attributes: baseAttributes,
        'confirm-box': childRecipe,
        wrapper: {
            manifest: { dependencies: { recipe: ['attributes', 'confirm-box'], composer: ['symfony/ux-twig-component:^3.5'] } },
            files: {
                'templates/components/Wrapper.html.twig': `
{%- props confirmLabel = 'Delete permanently' -%}
{%- set _confirm_label = confirmLabel ~ '' -%}
<twig:ConfirmBox :confirmLabel="_confirm_label">
    <twig:block name="confirm"><button type="submit">{{ _confirm_label }}</button></twig:block>
</twig:ConfirmBox>`,
            },
            readme: null,
        },
    };
    assert.deepEqual(checkRecipeContracts(passingKit), []);
});

test('blocks ephemeral or secret expressions inside ARIA live regions while allowing non-secret status siblings', () => {
    const failingKit = {
        attributes: baseAttributes,
        reveal: {
            manifest: { dependencies: { recipe: ['attributes'], composer: ['symfony/ux-twig-component:^3.5'] } },
            files: {
                'templates/components/Reveal.html.twig': `
<div role="status" data-controller="uxor-ephemeral">
    <code>{{ createdToken ~ '' }}</code>
</div>
<section aria-live="polite">
    <div><code id="s">{{ webhookSecret }}</code></div>
</section>
<twig:Alert variant="success">{{ apiKey }}</twig:Alert>`,
            },
            readme: null,
        },
    };
    const problems = checkRecipeContracts(failingKit);
    assert.ok(problems.some((p) => p.includes('uxor-ephemeral') && p.includes('live region')));
    assert.ok(problems.some((p) => p.includes('webhookSecret') && p.includes('live region')));
    assert.ok(problems.some((p) => p.includes('apiKey') && p.includes('<twig:Alert>')));

    const passingKit = {
        attributes: baseAttributes,
        reveal: {
            manifest: { dependencies: { recipe: ['attributes'], composer: ['symfony/ux-twig-component:^3.5'] } },
            files: {
                'templates/components/Reveal.html.twig': `
<div role="region" aria-labelledby="t" data-controller="uxor-ephemeral">
    <p id="t" role="status">{{ createdTokenTitle ~ '' }}</p>
    <code>{{ createdToken ~ '' }}</code>
</div>`,
            },
            readme: null,
        },
    };
    assert.deepEqual(checkRecipeContracts(passingKit), []);
});

test('blocks capability-style URLs and secrets in CopyButton literal values across templates and READMEs', () => {
    const baseCopy = {
        manifest: { dependencies: { recipe: ['attributes'], composer: ['symfony/ux-twig-component:^3.5'] } },
        files: {
            'templates/components/CopyButton.html.twig': '{%- props value = null, target = null -%}<span></span>',
        },
        readme: [
            '```twig',
            '<twig:CopyButton value="https://example.com/invite/abc123" />',
            '<twig:CopyButton value="https://example.com/reset-password?token=xyz" />',
            '<twig:CopyButton value="https://example.com/download?sig=deadbeef" />',
            '<twig:CopyButton value="https://example.com/docs/getting-started" />',
            '```',
        ].join('\n'),
    };
    const problems = checkRecipeContracts({ attributes: baseAttributes, 'copy-button': baseCopy });
    assert.equal(problems.length, 3);
    assert.ok(problems.every((p) => p.includes('README.md#fence-1') && p.includes('CopyButton')));
});

test('blocks dynamic document.querySelector(this.*Value) in recipe Stimulus controllers', () => {
    const failingKit = {
        attributes: baseAttributes,
        copier: {
            manifest: { dependencies: { recipe: [], composer: [] } },
            files: {
                'assets/controllers/uxor_copier_controller.js': `
export default class {
    resolve() {
        return document.querySelector(this.targetValue);
    }
}`,
            },
            readme: null,
        },
    };
    const problems = checkRecipeContracts(failingKit);
    assert.equal(problems.length, 1);
    assert.match(problems[0], /uxor_copier_controller\.js.*querySelector\(this\.targetValue\)/);

    const passingKit = {
        attributes: baseAttributes,
        copier: {
            manifest: { dependencies: { recipe: [], composer: [] } },
            files: {
                'assets/controllers/uxor_copier_controller.js': `
export default class {
    resolve() {
        const matches = this.element.getRootNode().querySelectorAll(this.targetValue);
        return 1 === matches.length ? matches[0] : null;
    }
}`,
            },
            readme: null,
        },
    };
    assert.deepEqual(checkRecipeContracts(passingKit), []);
});

test('the real kit passes all recipe contract checks', () => {
    const root = fileURLToPath(new URL('../..', import.meta.url));
    const kit = loadKitContracts(root);
    assert.deepEqual(checkRecipeContracts(kit, { lockedComposer: loadLockedComposerVersions(root) }), []);
});
