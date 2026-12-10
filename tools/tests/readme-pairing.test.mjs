// The cases of tools/readme-pairing.mjs: waiver trailers, public-surface extractors, pairing logic, and the script
// itself in scratch repositories with a dev branch and its origin/dev, as CI's Changes job computes the range.
// Run: node --test tools/tests/readme-pairing.test.mjs
import { execFileSync, spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
    extractControllerSurface,
    extractModuleExportsSurface,
    extractPhpSurface,
    extractTwigSurface,
    pairing,
    parseWaivers,
    publicSurfaceReasons,
    recipeCode,
    waiverLines,
} from '../readme-pairing.mjs';

const script = fileURLToPath(new URL('../readme-pairing.mjs', import.meta.url));
const phpSurfaceScript = fileURLToPath(new URL('../php-surface.php', import.meta.url));
const recipes = new Set(['alert', 'modal']);
const commit = (message, sha = 'a'.repeat(40)) => ({ sha, message });

test('a waiver is a Docs-waiver line of the last paragraph', () => {
    assert.deepEqual(waiverLines('fix(alert): x\n\nWhy.\n\nDocs-waiver: alert only a class order\nOther: y\n'), ['alert only a class order']);
    assert.deepEqual(waiverLines('fix(alert): x\n\nDocs-waiver: alert in the body\n\nRefs: #1\n'), []);
    assert.deepEqual(waiverLines('fix(alert): x\n\ndocs-waiver:   alert  spaced  \n'), ['alert  spaced']);
});

test('a waiver needs a recipe that exists and a reason', () => {
    const { waivers, problems } = parseWaivers([
        commit('a\n\nDocs-waiver: alert a reason'),
        commit('b\n\nDocs-waiver: alert'),
        commit('c\n\nDocs-waiver: alert   '),
        commit('d\n\nDocs-waiver:'),
        commit('e\n\nDocs-waiver: alret typo'),
    ], recipes);
    assert.deepEqual(waivers, [{ sha: 'a'.repeat(40), recipe: 'alert', reason: 'a reason' }]);
    assert.deepEqual(problems, [
        'Docs-waiver in aaaaaaa: alert has no reason; write "Docs-waiver: alert <why its README needs no change>".',
        'Docs-waiver in aaaaaaa: alert has no reason; write "Docs-waiver: alert <why its README needs no change>".',
        'Docs-waiver in aaaaaaa: no recipe and no reason; write "Docs-waiver: <recipe> <reason>".',
        'Docs-waiver in aaaaaaa: "alret" is not a recipe (a top-level directory with a manifest.json).',
    ]);
});

test('a recipe\'s code is every file under it but README.md and tests/', () => {
    assert.equal(recipeCode('alert/templates/components/Alert.html.twig', recipes), 'alert');
    assert.equal(recipeCode('alert/manifest.json', recipes), 'alert');
    assert.equal(recipeCode('alert/assets/README.md', recipes), 'alert');
    assert.equal(recipeCode('alert/README.md', recipes), null);
    assert.equal(recipeCode('alert/tests/alert.spec.ts', recipes), null);
    assert.equal(recipeCode('docs/NOTES.md', recipes), null);
    assert.equal(recipeCode('kit.css', recipes), null);
});

test('legacy path-only pairing: code without its README fails; with its README, or its own waiver, passes', () => {
    const code = ['alert/templates/A.html.twig', 'modal/templates/M.html.twig'];
    const failed = pairing(code, recipes, []);
    assert.deepEqual(failed.problems, [
        'alert: alert/templates/A.html.twig changed, alert/README.md did not.',
        'modal: modal/templates/M.html.twig changed, modal/README.md did not.',
    ]);
    const passed = pairing([...code, 'alert/README.md'], recipes, [commit('x\n\nDocs-waiver: modal markup only, same API')]);
    assert.deepEqual(passed.problems, []);
    assert.deepEqual(passed.paired, ['alert']);
    assert.deepEqual(passed.waived, [{ sha: 'a'.repeat(40), recipe: 'modal', reason: 'markup only, same API' }]);
    assert.deepEqual(pairing(['alert/tests/x.spec.ts', 'alert/README.md'], recipes, []).changed.size, 0);
});

test('a waiver for another recipe does not cover this one, and is reported unused', () => {
    const result = pairing(['alert/templates/A.html.twig'], recipes, [commit('x\n\nDocs-waiver: modal a reason')]);
    assert.deepEqual(result.problems, ['alert: alert/templates/A.html.twig changed, alert/README.md did not.']);
    assert.deepEqual(result.unused.map((waiver) => waiver.recipe), ['modal']);
});

test('a waiver without a reason fails even where the README changed', () => {
    const result = pairing(['alert/templates/A.html.twig', 'alert/README.md'], recipes, [commit('x\n\nDocs-waiver: alert')]);
    assert.equal(result.problems.length, 1);
    assert.match(result.problems[0], /alert has no reason/);
});

// --- public-surface extractors (pure logic)

test('Twig surface detects props, blocks, data-controller, data-uxor-*, and uxor_safe_* while ignoring styling tweaks', () => {
    const baseTwig = [
        '{%- props',
        "    ## 'brand'|'danger' Visual variant.",
        "    variant = 'brand',",
        '    ## string|null Optional link.',
        '    href = null',
        '-%}',
        '{%- set attributes = attributes|uxor_safe_attributes -%}',
        '{%- set _href = href|uxor_safe_url -%}',
        '<div data-uxor-alert-target="alert" {{ attributes.defaults({ class: "p-4", \'data-controller\': \'uxor-alert\' }) }}>',
        '    {% block content %}{% endblock %}',
        '</div>',
    ].join('\n');

    // Internal styling and markup fix -> no surface change
    const stylingOnly = baseTwig.replace('class: "p-4"', 'class: "p-6 text-sm"').replace('<div ', '<section ').replace('</div>', '</section>');
    assert.deepEqual(
        publicSurfaceReasons({ path: 'alert/templates/components/Alert.html.twig', status: 'M', before: baseTwig, after: stylingOnly }),
        [],
    );

    // Props change
    assert.deepEqual(
        publicSurfaceReasons({
            path: 'alert/templates/components/Alert.html.twig',
            status: 'M',
            before: baseTwig,
            after: baseTwig.replace("variant = 'brand',", "variant = 'danger',"),
        }),
        ['props'],
    );

    // Block name change
    assert.deepEqual(
        publicSurfaceReasons({
            path: 'alert/templates/components/Alert.html.twig',
            status: 'M',
            before: baseTwig,
            after: baseTwig.replace('{% block content %}', '{% block body %}'),
        }),
        ['blocks'],
    );

    // data-controller change (hash and HTML attribute)
    assert.deepEqual(
        publicSurfaceReasons({
            path: 'alert/templates/components/Alert.html.twig',
            status: 'M',
            before: baseTwig,
            after: baseTwig.replace("'uxor-alert'", "'uxor-alert uxor-ephemeral'"),
        }),
        ['data-controller'],
    );

    // data-uxor-*-target / value / outlet change
    assert.deepEqual(
        publicSurfaceReasons({
            path: 'alert/templates/components/Alert.html.twig',
            status: 'M',
            before: baseTwig,
            after: baseTwig.replace('data-uxor-alert-target="alert"', 'data-uxor-alert-target="panel" data-uxor-alert-dismiss-value="true"'),
        }),
        ['data-uxor-* attributes'],
    );

    // uxor_safe_url policy change
    assert.deepEqual(
        publicSurfaceReasons({
            path: 'alert/templates/components/Alert.html.twig',
            status: 'M',
            before: baseTwig,
            after: baseTwig.replace('href|uxor_safe_url', "href|uxor_safe_url('same_origin', null)"),
        }),
        ['uxor_safe_* contract'],
    );

    assert.deepEqual(extractTwigSurface(baseTwig).blocks, ['content']);
});

test('Stimulus controller surface detects static fields and custom events while ignoring private helpers and internal fixes', () => {
    const baseJs = [
        "import { Controller } from '@hotwired/stimulus';",
        'export default class extends Controller {',
        "    static targets = ['panel'];",
        '    static values = {',
        '        open: { type: Boolean, default: false },',
        '    };',
        "    static outlets = ['modal'];",
        "    static classes = ['active'];",
        '    connect() { this.#sync(); }',
        '    toggle() {',
        "        this.dispatch('toggle', { detail: { open: this.openValue } });",
        "        window.dispatchEvent(new CustomEvent('uxor-alert:toggled'));",
        '    }',
        '    #sync() { return true; }',
        '}',
    ].join('\n');

    // Internal bugfix + private helper -> no surface change
    const internalFix = baseJs
        .replace('this.#sync();', 'this.#sync(); this.#cleanup();')
        .replace('#sync() { return true; }', '#sync() { return false; }\n    #cleanup() { /* fix */ }');
    assert.deepEqual(
        publicSurfaceReasons({ path: 'alert/assets/controllers/uxor_alert_controller.js', status: 'M', before: baseJs, after: internalFix }),
        [],
    );

    // Multiline static values change
    assert.deepEqual(
        publicSurfaceReasons({
            path: 'alert/assets/controllers/uxor_alert_controller.js',
            status: 'M',
            before: baseJs,
            after: baseJs.replace('open: { type: Boolean, default: false },', 'open: { type: Boolean, default: true },\n        delay: Number,'),
        }),
        ['static values'],
    );

    // static targets / outlets / classes changes
    assert.deepEqual(
        publicSurfaceReasons({
            path: 'alert/assets/controllers/uxor_alert_controller.js',
            status: 'M',
            before: baseJs,
            after: baseJs.replace("['panel']", "['panel', 'close']"),
        }),
        ['static targets'],
    );
    assert.deepEqual(
        publicSurfaceReasons({
            path: 'alert/assets/controllers/uxor_alert_controller.js',
            status: 'M',
            before: baseJs,
            after: baseJs.replace("['modal']", "['drawer']"),
        }),
        ['static outlets'],
    );
    assert.deepEqual(
        publicSurfaceReasons({
            path: 'alert/assets/controllers/uxor_alert_controller.js',
            status: 'M',
            before: baseJs,
            after: baseJs.replace("['active']", "['open']"),
        }),
        ['static classes'],
    );

    // Custom event name changes
    assert.deepEqual(
        publicSurfaceReasons({
            path: 'alert/assets/controllers/uxor_alert_controller.js',
            status: 'M',
            before: baseJs,
            after: baseJs.replace("this.dispatch('toggle'", "this.dispatch('dismiss'"),
        }),
        ['custom events'],
    );
    assert.deepEqual(
        publicSurfaceReasons({
            path: 'alert/assets/controllers/uxor_alert_controller.js',
            status: 'M',
            before: baseJs,
            after: baseJs.replace("new CustomEvent('uxor-alert:toggled')", "new CustomEvent('uxor-alert:closed')"),
        }),
        ['custom events'],
    );

    assert.deepEqual(extractControllerSurface(baseJs).events, ["custom:'uxor-alert:toggled'", "dispatch:'toggle'"]);
});

test('shared JS module surface detects export changes while ignoring internal body and private method changes', () => {
    const baseLib = [
        "export const DIALOG_CLOSING_ATTR = 'data-closing';",
        'export function openDialog(el) { return el; }',
        'export class DialogController {',
        '    #bind() {}',
        '}',
    ].join('\n');

    const internalOnly = baseLib.replace('return el;', 'if (!el) return null; return el;').replace('#bind() {}', '#bind() { /* fixed */ }');
    assert.deepEqual(
        publicSurfaceReasons({ path: 'dialog/assets/lib/uxor-dialog.js', status: 'M', before: baseLib, after: internalOnly }),
        [],
    );

    const addedExport = `${baseLib}\nexport function closeDialog(el) { return el; }\n`;
    assert.deepEqual(
        publicSurfaceReasons({ path: 'dialog/assets/lib/uxor-dialog.js', status: 'M', before: baseLib, after: addedExport }),
        ['module exports'],
    );
    assert.equal(extractModuleExportsSurface(baseLib).exports.length, 3);
});

test('PHP surface detects public signatures, component attributes, and Twig registrations while ignoring internal edits', () => {
    const basePhp = [
        '<?php',
        'namespace App\\UXor\\DataTableLive;',
        '/** Example: #[AsLiveComponent("Demo")] */',
        '#[AsLiveComponent("OrdersTable")]',
        'class OrdersTable {',
        '    public const MAX = 100;',
        '    #[LiveProp(writable: true)]',
        '    public int $page = 1;',
        '    private int $cache = 0;',
        '    #[LiveAction]',
        '    public function sortBy(string $col): void {',
        '        $this->cache++;',
        '    }',
        '    public function getFilters(): array {',
        "        return [new TwigFilter('uxor_fmt', self::fmt(...))];",
        '    }',
        '    private function helper(): int { return 1; }',
        '}',
    ].join('\n');

    // Internal body change, private helper change, docblock change -> no surface change
    const internalOnly = basePhp
        .replace('Example: #[AsLiveComponent("Demo")]', 'Example: #[AsLiveComponent("Other")]')
        .replace('$this->cache++;', '$this->cache += 2;')
        .replace('private function helper(): int { return 1; }', 'private function helper(int $x): int { return $x; }');
    assert.deepEqual(
        publicSurfaceReasons({ path: 'data-table-live/src/UXor/DataTableLive/OrdersTable.php', status: 'M', before: basePhp, after: internalOnly }),
        [],
    );

    // Public method signature change
    assert.deepEqual(
        publicSurfaceReasons({
            path: 'data-table-live/src/UXor/DataTableLive/OrdersTable.php',
            status: 'M',
            before: basePhp,
            after: basePhp.replace('public function sortBy(string $col): void', 'public function sortBy(string $col, string $dir = "asc"): void'),
        }),
        ['public PHP signature'],
    );

    // Public constant / property change
    assert.deepEqual(
        publicSurfaceReasons({
            path: 'data-table-live/src/UXor/DataTableLive/OrdersTable.php',
            status: 'M',
            before: basePhp,
            after: basePhp.replace('public const MAX = 100;', 'public const MAX = 200;'),
        }),
        ['public PHP signature'],
    );

    // #[LiveProp] / #[AsLiveComponent] / #[LiveAction] change
    assert.deepEqual(
        publicSurfaceReasons({
            path: 'data-table-live/src/UXor/DataTableLive/OrdersTable.php',
            status: 'M',
            before: basePhp,
            after: basePhp.replace('#[LiveProp(writable: true)]', '#[LiveProp(writable: true, url: true)]'),
        }),
        ['PHP attributes'],
    );
    assert.deepEqual(
        publicSurfaceReasons({
            path: 'data-table-live/src/UXor/DataTableLive/OrdersTable.php',
            status: 'M',
            before: basePhp,
            after: basePhp.replace('#[AsLiveComponent("OrdersTable")]', '#[AsTwigComponent("OrdersTable")]'),
        }),
        ['PHP attributes'],
    );

    // Twig filter registration name change
    assert.deepEqual(
        publicSurfaceReasons({
            path: 'data-table-live/src/UXor/DataTableLive/OrdersTable.php',
            status: 'M',
            before: basePhp,
            after: basePhp.replace("new TwigFilter('uxor_fmt'", "new TwigFilter('uxor_format'"),
        }),
        ['Twig registration'],
    );

    assert.deepEqual(extractPhpSurface(basePhp).twigRegistrations, ['TwigFilter:uxor_fmt']);
});

test('tools/php-surface.php ignores comments, docblocks, string literals, heredocs, and method-body/private edits', () => {
    const cleanPhp = [
        '<?php',
        'namespace App\\UXor\\Sample;',
        'class Sample {',
        '    public function greet(string $name): string {',
        "        return 'hello ' . $name;",
        '    }',
        '    private function helper(): int {',
        '        return 1;',
        '    }',
        '}',
    ].join('\n');

    const withDecoys = [
        '<?php',
        'namespace App\\UXor\\Sample;',
        '// public function fake(): void {}',
        '/* #[LiveProp] public string $fake = "x"; */',
        '/**',
        ' * #[AsLiveComponent("Fake")]',
        ' * new TwigFilter("docblock_fake", self::x(...))',
        ' */',
        'class Sample {',
        '    // public const FAKE_CONST = 1;',
        '    /* #[LiveProp] public string $fake; */',
        '    public function greet(string $name): string {',
        "        $a = 'public function notReal()';",
        '        $b = "new TwigFilter(\'string_fake\')";',
        "        $c = <<<'PHP'",
        '            #[LiveProp(writable: true)]',
        '            public string $heredocFake = "nope";',
        "            new TwigFunction('heredoc_fn', fn () => null);",
        '        PHP;',
        '        // Internal implementation fix with interpolated brace {$name}',
        '        $d = "hi {$name}";',
        '        return $a . $b . $c . $d;',
        '    }',
        '    private function helper(int $extra = 0): int {',
        '        return 42 + $extra;',
        '    }',
        '}',
    ].join('\n');

    const surfaceClean = extractPhpSurface(cleanPhp);
    const surfaceDecoys = extractPhpSurface(withDecoys);
    assert.deepEqual(surfaceDecoys, surfaceClean);
    assert.deepEqual(surfaceDecoys, {
        declarations: ['class Sample'],
        attributes: [],
        publicSignatures: ['Sample::public function greet(string $name): string'],
        twigRegistrations: [],
    });
    assert.deepEqual(
        publicSurfaceReasons({ path: 'sample/src/UXor/Sample/Sample.php', status: 'M', before: cleanPhp, after: withDecoys }),
        [],
    );
});

test('tools/php-surface.php catches multiline #[LiveProp], multiline TwigFilter/Function/Test, declarations, and promoted public properties', (t) => {
    const beforePhp = [
        '<?php',
        'namespace App\\UXor\\Sample;',
        'use Twig\\TwigFilter;',
        'use Twig\\TwigFunction;',
        'use Twig\\TwigTest;',
        'final class SampleExtension {',
        '    private function __construct(',
        '        public readonly string $key,',
        '    ) {}',
        '    #[LiveProp(',
        '        writable: true,',
        '    )]',
        "    public string $value = '';",
        '    public function getFilters(): array {',
        '        return [',
        '            new TwigFilter(',
        "                'uxor_foo',",
        '                self::foo(...),',
        '            ),',
        '            new \\Twig\\TwigFunction(',
        "                name: 'uxor_fn',",
        '                callable: self::foo(...),',
        '            ),',
        '            new TwigTest(',
        "                'uxor_is_valid',",
        '                self::isValid(...),',
        '            ),',
        '        ];',
        '    }',
        '}',
    ].join('\n');

    // Formatting-only single-line rewrap of multiline #[LiveProp] and TwigFilter produces identical surface
    const singleLineRewrap = beforePhp
        .replace('#[LiveProp(\n        writable: true,\n    )]', '#[LiveProp(writable: true)]')
        .replace("new TwigFilter(\n                'uxor_foo',\n                self::foo(...),\n            )", "new TwigFilter('uxor_foo', self::foo(...))");
    assert.deepEqual(
        publicSurfaceReasons({ path: 'sample/src/UXor/Sample/SampleExtension.php', status: 'M', before: beforePhp, after: singleLineRewrap }),
        [],
    );

    // Changing multiline #[LiveProp] argument is caught
    const changedLiveProp = beforePhp.replace('writable: true,', 'writable: false,');
    assert.deepEqual(
        publicSurfaceReasons({ path: 'sample/src/UXor/Sample/SampleExtension.php', status: 'M', before: beforePhp, after: changedLiveProp }),
        ['PHP attributes'],
    );

    // Changing multiline new TwigFilter name is caught
    const changedFilter = beforePhp.replace("'uxor_foo',", "'uxor_bar',");
    assert.deepEqual(
        publicSurfaceReasons({ path: 'sample/src/UXor/Sample/SampleExtension.php', status: 'M', before: beforePhp, after: changedFilter }),
        ['Twig registration'],
    );

    // Changing promoted public property on private constructor is caught
    const changedPromoted = beforePhp.replace('public readonly string $key,', 'public readonly string $id,');
    assert.deepEqual(
        publicSurfaceReasons({ path: 'sample/src/UXor/Sample/SampleExtension.php', status: 'M', before: beforePhp, after: changedPromoted }),
        ['public PHP signature'],
    );

    // Changing class declaration header (e.g. removing final or adding implements) is caught
    const changedDecl = beforePhp.replace('final class SampleExtension', 'final class SampleExtension implements \\Stringable');
    assert.deepEqual(
        publicSurfaceReasons({ path: 'sample/src/UXor/Sample/SampleExtension.php', status: 'M', before: beforePhp, after: changedDecl }),
        ['public PHP signature'],
    );

    // Verify CLI file-path invocation of tools/php-surface.php matches STDIN invocation
    const dir = mkdtempSync(join(tmpdir(), 'php-surface-'));
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    const filePath = join(dir, 'SampleExtension.php');
    writeFileSync(filePath, beforePhp);
    const fromFile = JSON.parse(execFileSync('php', [phpSurfaceScript, filePath], { encoding: 'utf8' }));
    assert.deepEqual(fromFile, extractPhpSurface(beforePhp));
    assert.deepEqual(fromFile.twigRegistrations, [
        'TwigFilter:uxor_foo',
        'TwigFunction:uxor_fn',
        'TwigTest:uxor_is_valid',
    ]);
    assert.ok(fromFile.attributes.includes('#[LiveProp(writable: true)] @ SampleExtension::$value'));
    assert.ok(fromFile.publicSignatures.includes('SampleExtension::public readonly string $key'));
});

test('CSS tweaks pass without a waiver while manifest edits and file adds/deletes/renames require pairing', () => {
    assert.deepEqual(
        publicSurfaceReasons({
            path: 'theme/assets/styles/uxor.css',
            status: 'M',
            before: '.a { color: red; }',
            after: '.a { color: blue; }',
        }),
        [],
    );
    assert.deepEqual(publicSurfaceReasons({ path: 'alert/manifest.json', status: 'M' }), ['manifest.json']);
    assert.deepEqual(publicSurfaceReasons({ path: 'alert/assets/styles/new.css', status: 'A' }), ['file added']);
    assert.deepEqual(publicSurfaceReasons({ path: 'alert/assets/styles/old.css', status: 'D' }), ['file deleted']);
    assert.deepEqual(publicSurfaceReasons({ path: 'alert/templates/Old.html.twig', status: 'R100' }), ['file renamed']);
});

// --- the script, in scratch repositories

const BASE_ALERT_TWIG = [
    '{%- props',
    "    ## 'brand'|'danger' Variant.",
    "    variant = 'brand'",
    '-%}',
    '{%- set attributes = attributes|uxor_safe_attributes -%}',
    '<div data-controller="uxor-alert" data-uxor-alert-target="alert" {{ attributes.defaults({ class: "p-4" }) }}>',
    '    {% block content %}{% endblock %}',
    '</div>',
    '',
].join('\n');

const BASE_ALERT_JS = [
    "import { Controller } from '@hotwired/stimulus';",
    'export default class extends Controller {',
    "    static targets = ['alert'];",
    '    static values = { open: Boolean };',
    '    close() {',
    "        this.dispatch('close');",
    '        this.#hide();',
    '    }',
    '    #hide() { this.element.hidden = true; }',
    '}',
    '',
].join('\n');

const BASE_MODAL_TWIG = [
    '{%- props',
    '    ## boolean Open on load.',
    '    open = false',
    '-%}',
    '<dialog data-controller="uxor-modal">{% block body %}{% endblock %}</dialog>',
    '',
].join('\n');

function repository() {
    const dir = mkdtempSync(join(tmpdir(), 'readme-pairing-'));
    const git = (...args) => execFileSync('git', ['-c', 'user.name=t', '-c', 'user.email=t@t', ...args], { cwd: dir, encoding: 'utf8' });
    const write = (path, body) => {
        mkdirSync(dirname(join(dir, path)), { recursive: true });
        writeFileSync(join(dir, path), body);
    };
    git('init', '-q', '-b', 'dev');
    write('alert/manifest.json', '{}\n');
    write('alert/README.md', '# alert\n');
    write('alert/templates/alert.html.twig', BASE_ALERT_TWIG);
    write('alert/assets/controllers/uxor_alert_controller.js', BASE_ALERT_JS);
    write('alert/assets/styles/uxor-alert.css', '.uxor-alert { padding: 1rem; }\n');

    write('modal/manifest.json', '{}\n');
    write('modal/README.md', '# modal\n');
    write('modal/templates/modal.html.twig', BASE_MODAL_TWIG);

    git('add', '-A');
    git('commit', '-qm', 'base');
    git('update-ref', 'refs/remotes/origin/dev', 'dev');
    git('checkout', '-qb', 'feature');
    const change = (message, files) => {
        for (const [path, body] of Object.entries(files)) {
            write(path, body);
        }
        git('add', '-A');
        git('commit', '-qm', message);
    };
    return { dir, git, change };
}

function run(dir, args = [], env = {}) {
    const summary = join(dir, '.git', 'step-summary.md');
    const result = spawnSync(process.execPath, [script, ...args], {
        cwd: dir,
        encoding: 'utf8',
        // the base comes from the checked-out branch, as CI's rule: EVENT and REF are left out
        env: { ...Object.fromEntries(Object.entries(process.env).filter(([name]) => name !== 'EVENT' && name !== 'REF')), GITHUB_STEP_SUMMARY: summary, ...env },
    });
    let markdown = '';
    try {
        markdown = readFileSync(summary, 'utf8');
    } catch {}
    return { status: result.status, out: result.stdout + result.stderr, markdown };
}

test('script: internal styling, private JS helper, and CSS tweaks pass cleanly without a Docs-waiver', (t) => {
    const { dir, change } = repository();
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    change('fix(alert): internal padding, private helper, and css tweak', {
        'alert/templates/alert.html.twig': BASE_ALERT_TWIG.replace('class: "p-4"', 'class: "p-5 rounded-base"'),
        'alert/assets/controllers/uxor_alert_controller.js': BASE_ALERT_JS.replace('#hide() { this.element.hidden = true; }', '#hide() { this.element.hidden = true; this.#reset(); }\n    #reset() {}'),
        'alert/assets/styles/uxor-alert.css': '.uxor-alert { padding: 1.25rem; }\n',
    });
    const { status, out, markdown } = run(dir);
    assert.equal(status, 0, out);
    assert.match(out, /0 recipe\(s\) with public-surface changes/);
    assert.match(out, /1 internal-only skipped/);
    assert.match(markdown, /Internal-only changes skipped.*`alert`/);
});

test('script: a public-surface Twig prop change without README fails, naming the file, surface reason, and trailer', (t) => {
    const { dir, change } = repository();
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    change('feat(alert): add dismissible prop', {
        'alert/templates/alert.html.twig': BASE_ALERT_TWIG.replace("variant = 'brand'", "variant = 'brand',\n    dismissible = false"),
    });
    const { status, out } = run(dir);
    assert.equal(status, 1);
    assert.match(out, /alert: alert\/templates\/alert\.html\.twig changed \(props\), alert\/README\.md did not\./);
    assert.match(out, /Docs-waiver: <recipe> <reason>/);
});

test('script: Stimulus static value / custom event changes and file adds/deletes/renames still fail without README', (t) => {
    const { dir, change, git } = repository();
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    change('feat(alert): emit dismissed event', {
        'alert/assets/controllers/uxor_alert_controller.js': BASE_ALERT_JS.replace("this.dispatch('close')", "this.dispatch('dismissed')"),
    });
    const ev = run(dir);
    assert.equal(ev.status, 1);
    assert.match(ev.out, /changed \(custom events\)/);

    // Pair alert README, then add a new file under modal -> fails with file added
    change('docs(alert): document event and add modal partial', {
        'alert/README.md': '# alert\n\nEvents.\n',
        'modal/templates/extra.html.twig': '<div />\n',
    });
    const added = run(dir);
    assert.equal(added.status, 1);
    assert.match(added.out, /modal: modal\/templates\/extra\.html\.twig changed \(file added\), modal\/README\.md did not\./);

    // Rename a file under alert after pairing
    change('docs(modal): update', { 'modal/README.md': '# modal\n\nExtra.\n' });
    assert.equal(run(dir).status, 0);
    git('mv', 'alert/assets/styles/uxor-alert.css', 'alert/assets/styles/uxor-alert-v2.css');
    git('commit', '-qm', 'refactor(alert): rename stylesheet');
    // alert/README.md already changed in this branch range so pair holds; test relative to HEAD^
    const renamed = run(dir, ['--base', 'HEAD^']);
    assert.equal(renamed.status, 1);
    assert.match(renamed.out, /alert: .*changed \(file added, file deleted\), alert\/README\.md did not\./);
});

test('script: PHP internal body fix passes without waiver while public signature change fails', (t) => {
    const { dir, change } = repository();
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    const basePhp = '<?php\nclass Helper {\n    public function run(int $n): int {\n        return $n + 1;\n    }\n}\n';
    change('feat(alert): add php helper and doc', {
        'alert/src/UXor/Alert/Helper.php': basePhp,
        'alert/README.md': '# alert\n\nHelper.\n',
    });
    // Internal body edit relative to HEAD^ -> passes cleanly without waiver
    change('fix(alert): internal php math fix', {
        'alert/src/UXor/Alert/Helper.php': basePhp.replace('return $n + 1;', 'return $n + 2;'),
    });
    const internalRes = run(dir, ['--base', 'HEAD^']);
    assert.equal(internalRes.status, 0, internalRes.out);
    assert.match(internalRes.out, /1 internal-only skipped/);

    // Public signature change relative to HEAD^ -> fails without README or waiver
    change('feat(alert): add optional step arg', {
        'alert/src/UXor/Alert/Helper.php': basePhp.replace('public function run(int $n): int', 'public function run(int $n, int $step = 1): int'),
    });
    const publicRes = run(dir, ['--base', 'HEAD^']);
    assert.equal(publicRes.status, 1);
    assert.match(publicRes.out, /changed \(public PHP signature\)/);
});

test('script: an unnecessary waiver on an internal-only change passes and reports Not needed', (t) => {
    const { dir, change } = repository();
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    change('fix(alert): padding tweak\n\nDocs-waiver: alert styling only', {
        'alert/templates/alert.html.twig': BASE_ALERT_TWIG.replace('class: "p-4"', 'class: "p-6"'),
    });
    const { status, out } = run(dir);
    assert.equal(status, 0, out);
    assert.match(out, /Not needed: the waiver for alert/);
});

test('script: a manifest change counts as public surface; README and tests changes alone need nothing', (t) => {
    const { dir, change } = repository();
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    change('docs(alert): x', { 'alert/README.md': '# alert\n\nMore.\n', 'alert/tests/a.spec.ts': 'x\n' });
    assert.equal(run(dir).status, 0);
    change('chore(modal): x', { 'modal/manifest.json': '{"a":1}\n' });
    const res = run(dir);
    assert.equal(res.status, 1);
    assert.match(res.out, /modal: modal\/manifest\.json changed \(manifest\.json\)/);
});

test('script: a public-surface change with a waiver passes and lists it, in the log and the job summary', (t) => {
    const { dir, change } = repository();
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    change('fix(alert): x\n\nDocs-waiver: alert internal target rename, README omits target names', {
        'alert/templates/alert.html.twig': BASE_ALERT_TWIG.replace('data-uxor-alert-target="alert"', 'data-uxor-alert-target="box"'),
    });
    const { status, out, markdown } = run(dir);
    assert.equal(status, 0, out);
    assert.match(out, /1 waiver\(s\) accepted/);
    assert.match(out, /Waived: alert \([0-9a-f]{7}\): internal target rename, README omits target names/);
    assert.match(markdown, /\| `alert` \| [0-9a-f]{7} \| internal target rename, README omits target names \|/);
});

test('script: a waiver in a later commit of the range counts', (t) => {
    const { dir, change, git } = repository();
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    change('fix(alert): change default variant', {
        'alert/templates/alert.html.twig': BASE_ALERT_TWIG.replace("variant = 'brand'", "variant = 'danger'"),
    });
    git('commit', '-q', '--allow-empty', '-m', 'chore: waive\n\nDocs-waiver: alert documented in next release');
    assert.equal(run(dir).status, 0);
});

test('script: a waiver for another recipe still fails, and an unnecessary waiver on an internal change is reported unused', (t) => {
    const { dir, change } = repository();
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    change('fix(alert): x\n\nDocs-waiver: modal not this one', {
        'alert/templates/alert.html.twig': BASE_ALERT_TWIG.replace('{% block content %}', '{% block body %}'),
    });
    const { status, out } = run(dir);
    assert.equal(status, 1);
    assert.match(out, /alert: alert\/templates\/alert\.html\.twig changed \(blocks\), alert\/README\.md did not\./);
    assert.match(out, /Not needed: the waiver for modal/);
});

test('script: a waiver with an empty reason fails even on an internal-only change', (t) => {
    const { dir, change } = repository();
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    change('fix(alert): x\n\nDocs-waiver: alert', {
        'alert/templates/alert.html.twig': BASE_ALERT_TWIG.replace('class: "p-4"', 'class: "p-6"'),
    });
    const { status, out } = run(dir);
    assert.equal(status, 1);
    assert.match(out, /Docs-waiver in [0-9a-f]{7}: alert has no reason/);
});

test('script: a merge that only brings dev in adds nothing, though dev changed a recipe without its README', (t) => {
    const { dir, change, git } = repository();
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    git('checkout', '-q', 'dev');
    change('feat(modal): on dev', {
        'modal/templates/modal.html.twig': BASE_MODAL_TWIG.replace('open = false', 'open = true'),
    });
    git('update-ref', 'refs/remotes/origin/dev', 'dev');
    git('checkout', '-q', 'feature');
    git('merge', '-q', '--no-ff', '-m', 'Merge dev', 'dev');
    const { status, out } = run(dir);
    assert.equal(status, 0, out);
    assert.match(out, /\(1 commit\(s\)\): 0 recipe\(s\) with public-surface changes/);
    // with the branch's own public-surface change, only that one is paired
    change('feat(alert): x', {
        'alert/templates/alert.html.twig': BASE_ALERT_TWIG.replace("variant = 'brand'", "variant = 'danger'"),
        'alert/README.md': '# alert\n\nNew.\n',
    });
    assert.match(run(dir).out, /1 recipe\(s\) with public-surface changes, 1 with their README/);
});

test('script: on dev, or with --base \'\', nothing is compared; --base picks the range', (t) => {
    const { dir, change, git } = repository();
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    change('feat(alert): x', {
        'alert/templates/alert.html.twig': BASE_ALERT_TWIG.replace("variant = 'brand'", "variant = 'danger'"),
    });
    assert.match(run(dir, ['--base', '']).out, /no base/);
    assert.equal(run(dir, ['--base', 'HEAD']).status, 0);
    assert.equal(run(dir, ['--base', 'HEAD^']).status, 1);
    git('checkout', '-q', 'dev');
    git('merge', '-q', 'feature');
    assert.match(run(dir).out, /no base/);
});
