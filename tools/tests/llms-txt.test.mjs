// Run tools/llms-txt.mjs on a small kit in a scratch Git repository: llms.txt describes the latest release in
// CHANGELOG.md, never a branch, and once that release is tagged it is the tag's own copy, so a recipe merged since never
// appears in it. Run: node --test tools/tests/llms-txt.test.mjs
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../..', import.meta.url));

function kit(t, changelog) {
    const dir = mkdtempSync(join(tmpdir(), 'llms-txt-'));
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    const write = (path, content) => {
        mkdirSync(dirname(join(dir, path)), { recursive: true });
        writeFileSync(join(dir, path), content);
    };
    for (const tool of ['tools/llms-txt.mjs', 'tools/kit-identity.mjs', 'tools/lib/kit.mjs', 'tools/lib/companions.mjs', 'tools/lib/ontology.mjs']) {
        mkdirSync(dirname(join(dir, tool)), { recursive: true });
        copyFileSync(join(root, tool), join(dir, tool));
    }
    write('manifest.json', JSON.stringify({ name: 'Fixture', homepage: 'https://github.com/example/kit', description: 'A fixture kit.' }));
    write('website/resources/guides.json', JSON.stringify({
        install: { file: 'INSTALL.md', title: 'Install', description: 'Install the kit.' },
        guide: { file: 'docs/GUIDE.md', title: 'Guide', description: 'Use the kit.' },
        'application-testing': { file: 'docs/APPLICATION-TESTING.md', title: 'Application testing', description: 'Verify an app.' },
    }));
    write('CHANGELOG.md', changelog);
    write('button/manifest.json', '{}');
    write('button/README.md', '# Button\n\nA button.\n\n::: installation\n');
    write('docs/RECIPES.md', '# Recipes\n\n## Basic\n\n| Install | Description |\n|---|---|\n| [`button`](../button/README.md) | A button. |\n');
    write('FOR-AGENTS.md', '# Agents\n\n<!-- recipes:start -->\n<!-- recipes:end -->\n');
    write('docs/PROJECT-AGENTS-SNIPPET.md', '# Snippet\n');
    const run = (...args) => spawnSync('node', ['tools/llms-txt.mjs', ...args], { cwd: dir, encoding: 'utf8' });
    const git = (...args) => {
        const out = spawnSync('git', ['-c', 'user.name=Local proof', '-c', 'user.email=proof@example.invalid', ...args], { cwd: dir, encoding: 'utf8' });
        assert.equal(out.status, 0, out.stderr);
    };
    return { dir, write, run, git, llms: () => readFileSync(join(dir, 'llms.txt'), 'utf8') };
}

const unreleased = '# Changelog\n\n## [Unreleased]\n\n### Added\n\n- `card`: a card.\n\n## [1.2.0] - 2026-01-01\n';

test('llms.txt names the latest release, never a branch, even with unreleased entries', (t) => {
    const k = kit(t, unreleased);
    k.git('init', '-q');
    const run = k.run();
    assert.equal(run.status, 0, run.stdout + run.stderr);
    const llms = k.llms();
    assert.match(llms, /--kit=https:\/\/github\.com\/example\/kit:1\.2\.0`/);
    assert.match(llms, /raw\.githubusercontent\.com\/example\/kit\/1\.2\.0\/button\/README\.md/);
    for (const path of ['INSTALL.md', 'docs/GUIDE.md', 'docs/APPLICATION-TESTING.md']) {
        assert.ok(llms.includes(`(https://raw.githubusercontent.com/example/kit/1.2.0/${path})`), path);
    }
    assert.doesNotMatch(llms, /:dev\b|\/dev\//);
    assert.equal(k.run('--check').status, 0);
});

test('source recipe notes follow the kit identity and preserve the recipe text', (t) => {
    const k = kit(t, unreleased);
    assert.equal(k.run().status, 0);
    const path = 'button/README.md';
    const doc = readFileSync(join(k.dir, path), 'utf8');
    assert.ok(doc.startsWith('# Button\n\nA button.\n\n::: installation\n'));
    assert.ok(doc.includes('(https://example.github.io/kit/?recipe=button#recipes)'));
    assert.ok(doc.includes('(../INSTALL.md#choosing-a-revision)'));
    assert.ok(!doc.includes('vendor/bin/uxor'));
    k.write(path, doc.replace('?recipe=button', '?recipe=old-name'));
    const stale = k.run('--check');
    assert.equal(stale.status, 1);
    assert.match(stale.stderr, /button\/README\.md is stale/);
    assert.equal(k.run().status, 0);
    assert.equal(readFileSync(join(k.dir, path), 'utf8'), doc);
});

test('recipe notes preserve CRLF source files when generated and checked repeatedly', (t) => {
    const k = kit(t, unreleased);
    const path = 'button/README.md';
    k.write(path, '# Button\r\n\r\nA button.\r\n\r\n::: installation\r\n\r\n## Usage\r\n');
    assert.equal(k.run().status, 0);
    const generated = readFileSync(join(k.dir, path), 'utf8');
    assert.equal(generated.split('<!-- recipe-source-note -->').length, 2);
    assert.ok(!generated.replaceAll('\r\n', '').includes('\n'));
    assert.ok(generated.endsWith('\r\n\r\n## Usage\r\n'));
    assert.equal(k.run('--check').status, 0);
    assert.equal(k.run().status, 0);
    assert.equal(readFileSync(join(k.dir, path), 'utf8'), generated);
});

test('no released version in CHANGELOG.md is an error, never a branch', (t) => {
    const k = kit(t, '# Changelog\n\n## [Unreleased]\n\n- `card`: a card.\n');
    const run = k.run();
    assert.equal(run.status, 1);
    assert.match(run.stderr, /no `## \[X\.Y\.Z\]` heading/);
});

test('once the release is tagged, llms.txt is the tag copy: a recipe merged since is not in it', (t) => {
    const k = kit(t, '# Changelog\n\n## [Unreleased]\n\n## [1.2.0] - 2026-01-01\n');
    k.git('init', '-q');
    assert.equal(k.run().status, 0);
    k.git('add', '-A');
    k.git('commit', '-q', '-m', 'release 1.2.0');
    k.git('tag', '-a', '1.2.0', '-m', 'Fixture 1.2.0');
    const released = k.llms();

    // a recipe merged after the release, with its unreleased entry
    k.write('CHANGELOG.md', unreleased);
    k.write('card/manifest.json', '{}');
    k.write('card/README.md', '# Card\n\nA card.\n\n::: installation\n');
    k.write('docs/RECIPES.md', `${readFileSync(join(k.dir, 'docs/RECIPES.md'), 'utf8')}| [\`card\`](../card/README.md) | A card. |\n`);
    const run = k.run();
    assert.equal(run.status, 0, run.stdout + run.stderr);
    assert.equal(k.llms(), released, 'the tag copy, unchanged');
    assert.doesNotMatch(k.llms(), /card/);
    assert.match(readFileSync(join(k.dir, 'card/README.md'), 'utf8'), /https:\/\/example\.github\.io\/kit\/\?recipe=card#recipes/);
    // the agent table of FOR-AGENTS.md still follows the working tree
    assert.match(readFileSync(join(k.dir, 'FOR-AGENTS.md'), 'utf8'), /`card`/);
    assert.equal(k.run('--check').status, 0);

    // an llms.txt edited by hand differs from the tag copy: --check fails
    k.write('llms.txt', `${released}\nedited\n`);
    const check = k.run('--check');
    assert.equal(check.status, 1);
    assert.match(check.stderr, /llms\.txt is stale/);
});

test('the website category index preserves the catalog’s group and recipe order and fails checks on missing or stale output', (t) => {
    const k = kit(t, unreleased);
    const categories = 'website/resources/recipe-categories.json';
    k.write('card/manifest.json', '{}');
    k.write('form/manifest.json', '{}');
    k.write('card/README.md', '# Card\n\nA card.\n\n::: installation\n');
    k.write('form/README.md', '# Form\n\nA form.\n\n::: installation\n');
    k.write('docs/RECIPES.md', [
        '# Recipes', '## Forms', '| [`form`](../form/README.md) | A form. |',
        '## Basic', '| [`card`](../card/README.md) | A card. |', '| [`button`](../button/README.md) | A button. |',
    ].join('\n') + '\n');

    assert.match(k.run('--check').stderr, /website\/resources\/recipe-categories\.json is stale/);
    const write = k.run();
    assert.equal(write.status, 0, write.stderr);
    const generated = JSON.parse(readFileSync(join(k.dir, categories), 'utf8'));
    assert.deepEqual(generated, [
        { title: 'Forms', recipes: ['form'] },
        { title: 'Basic', recipes: ['card', 'button'] },
    ]);
    assert.equal(k.run('--check').status, 0);

    generated[1].recipes.reverse();
    k.write(categories, JSON.stringify(generated, null, 2) + '\n');
    const stale = k.run('--check');
    assert.equal(stale.status, 1);
    assert.match(stale.stderr, /website\/resources\/recipe-categories\.json is stale/);
});

test('shipped README.md and INSTALL.md repository links stay pinned to the release ref and reject moving refs', (t) => {
    const k = kit(t, unreleased);
    k.write('README.md', '# Fixture\n\nSee [Guide](https://github.com/example/kit/blob/main/docs/GUIDE.md).\n');
    k.write('INSTALL.md', '# Install\n\nSee [Catalog](https://github.com/example/kit/blob/0.9.0/docs/RECIPES.md) and [Agents](https://github.com/example/kit/blob/HEAD/FOR-AGENTS.md).\n');

    const before = k.run('--check');
    assert.equal(before.status, 1);
    assert.match(before.stderr, /README\.md is stale/);
    assert.match(before.stderr, /INSTALL\.md is stale/);

    assert.equal(k.run().status, 0);
    assert.match(readFileSync(join(k.dir, 'README.md'), 'utf8'), /https:\/\/github\.com\/example\/kit\/blob\/1\.2\.0\/docs\/GUIDE\.md/);
    assert.match(readFileSync(join(k.dir, 'INSTALL.md'), 'utf8'), /https:\/\/github\.com\/example\/kit\/blob\/1\.2\.0\/docs\/RECIPES\.md/);
    assert.match(readFileSync(join(k.dir, 'INSTALL.md'), 'utf8'), /https:\/\/github\.com\/example\/kit\/blob\/1\.2\.0\/FOR-AGENTS\.md/);
    assert.equal(k.run('--check').status, 0);
});

test('tools/companions.json generates INSTALL.md and SECURITY.md companion sections and fails --check on drift', (t) => {
    const k = kit(t, unreleased);
    k.write('tools/companions.json', JSON.stringify([
        {
            packageName: 'example/helper',
            title: 'Helper',
            repo: 'example/helper-repo',
            docsUrl: 'https://example.github.io/helper-repo/',
            defaultBranch: 'main',
            pinnedSha: 'a'.repeat(40),
            composerType: 'library',
            expectedBins: ['bin/helper'],
            expectedPluginClass: null,
            requiredComposerPlugins: [],
            expectedMateTools: null,
            bundledIndexPath: 'resources/index.json',
            capabilitiesPath: null,
            bundledReference: { kitRef: '1.2.0', inputsSha256: 'b'.repeat(64) },
            role: 'Dev-only helper library for offline docs.',
            docsLinks: [{ label: 'Install & overview', path: 'install/' }],
            installQualifier: 'installs no recipes',
            testedCompatibility: 'PHP 8.4+ and Symfony 7.4 LTS',
            installSummary: 'Ships references (currently kit ref `{{kitRef}}`, `inputs_sha256` `{{inputsSha256}}`).',
            securitySummary: 'providing helper references',
            provenancePatterns: [],
        },
    ], null, 4) + '\n');
    k.write('INSTALL.md', '# Install\n\n## Optional companion packages\n\n<!-- companions:start -->\nstale\n<!-- companions:end -->\n');
    k.write('SECURITY.md', '# Security\n\n## Companion packages\n\n<!-- companions:start -->\nstale\n<!-- companions:end -->\n');

    const before = k.run('--check');
    assert.equal(before.status, 1);
    assert.match(before.stderr, /INSTALL\.md is stale/);
    assert.match(before.stderr, /SECURITY\.md is stale/);

    assert.equal(k.run().status, 0);
    const install = readFileSync(join(k.dir, 'INSTALL.md'), 'utf8');
    const security = readFileSync(join(k.dir, 'SECURITY.md'), 'utf8');
    const llms = k.llms();
    assert.match(install, /\| `example\/helper` \| \[Docs\]\(https:\/\/example\.github\.io\/helper-repo\/\) · \[example\/helper-repo\]\(https:\/\/github\.com\/example\/helper-repo\)/);
    assert.match(install, /\[Install & overview\]\(https:\/\/example\.github\.io\/helper-repo\/install\/\)/);
    assert.match(install, /currently kit ref `1\.2\.0`, `inputs_sha256` `b{64}`/);
    assert.match(security, /- \*\*`example\/helper`\*\* \(\[`example\/helper-repo`\]\(https:\/\/github\.com\/example\/helper-repo\)/);
    assert.match(llms, /## Optional companion packages/);
    assert.match(llms, /\[llms\.txt\]\(https:\/\/example\.github\.io\/helper-repo\/llms\.txt\)/);
    assert.equal(k.run('--check').status, 0);
});
