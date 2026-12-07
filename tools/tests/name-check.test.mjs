// The cases of tools/name-check.mjs, on scratch kits: repository URLs matching manifest.json's homepage
// vs. miscased repository slugs.
// Run: node --test tools/tests/*.test.mjs
import { spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';
import assert from 'node:assert/strict';

const check = fileURLToPath(new URL('../name-check.mjs', import.meta.url));
const manifest = { name: 'Kit', description: 'A kit.', license: 'MIT', homepage: 'https://github.com/acme/kit' };

/** name-check's exit status and output on a scratch kit holding `files` ({path: content}) beside its manifest.json. */
function run(files, homepage = manifest.homepage) {
    const root = mkdtempSync(join(tmpdir(), 'name-check-'));
    writeFileSync(join(root, 'manifest.json'), JSON.stringify({ ...manifest, homepage }));
    for (const [path, content] of Object.entries(files)) {
        mkdirSync(dirname(join(root, path)), { recursive: true });
        writeFileSync(join(root, path), content);
    }
    const result = spawnSync(process.execPath, [check, '--root', root], { encoding: 'utf8' });
    return { status: result.status, output: result.stdout + result.stderr };
}

const passes = {
    'the homepage and its paths': 'See <https://github.com/acme/kit> and [SECURITY.md](https://github.com/acme/kit/blob/main/SECURITY.md).',
    'an install command with a version': '`php bin/console ux:install button --kit=https://github.com/acme/kit:0.2.0`',
    'the owner in another case': 'https://github.com/ACME/kit/issues',
    'the website': 'Website: <https://acme.github.io/kit/>.',
    'a raw file': 'https://raw.githubusercontent.com/acme/kit/dev/FOR-AGENTS.md',
    'a clone URL': 'git clone https://github.com/acme/kit.git',
    'another project': 'Built on https://github.com/example/other-kit and https://github.com/symfony/ux.',
    'the owner alone': 'Maintained by https://github.com/acme.',
    'a sibling repository of the owner': 'The runner: https://github.com/acme/another-project and https://acme.github.io/another-project/.',
    "another owner's repository of the same name": 'Not to be confused with https://github.com/someone/kit.',
};

const fails = {
    'a repository name in another case': ['README.md', 'https://github.com/acme/Kit'],
    'a miscased website URL': ['docs/guide.md', 'Website: <https://acme.github.io/Kit/>.'],
    'a miscased raw URL': ['FOR-AGENTS.md', 'https://raw.githubusercontent.com/acme/KIT/main/FOR-AGENTS.md'],
    'a template with a miscased slug': ['test-host/templates/base.html.twig', "{% set repository = 'https://github.com/acme/Kit' %}"],
    'a workflow with a miscased slug': ['.github/workflows/ci.yml', 'run: echo https://github.com/acme/Kit'],
};

for (const [name, body] of Object.entries(passes)) {
    test(`passes ${name}`, () => {
        const { status, output } = run({ 'README.md': `${body}\n` });
        assert.equal(status, 0, output);
    });
}

for (const [name, [path, body]] of Object.entries(fails)) {
    test(`fails ${name}`, () => {
        const { status, output } = run({ [path]: `Intro.\n${body}\n` });
        assert.equal(status, 1, output);
        assert.match(output, new RegExp(`${path.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}:2: `));
    });
}

test("reads CHANGELOG.md's released sections as history, and checks its link references", () => {
    const changelog = [
        '# Changelog',
        '',
        '## [Unreleased]',
        '',
        '- Updated: the kit is at <https://github.com/acme/kit>.',
        '',
        '## [0.1.0] - 2026-10-06',
        '',
        '- Install with `--kit=https://github.com/acme/Kit`.',
        '',
        '[Unreleased]: https://github.com/acme/kit/compare/0.1.0...HEAD',
        '[0.1.0]: https://github.com/acme/kit/releases/tag/0.1.0',
        '',
    ].join('\n');
    assert.equal(run({ 'CHANGELOG.md': changelog }).status, 0);

    const stale = run({ 'CHANGELOG.md': changelog.replace('[0.1.0]: https://github.com/acme/kit/', '[0.1.0]: https://github.com/acme/Kit/') });
    assert.equal(stale.status, 1, stale.output);
    assert.match(stale.output, /CHANGELOG\.md:12: /);

    const unreleased = run({ 'CHANGELOG.md': changelog.replace('<https://github.com/acme/kit>', '<https://github.com/acme/Kit>') });
    assert.equal(unreleased.status, 1, unreleased.output);
    assert.match(unreleased.output, /CHANGELOG\.md:5: /);
});

test('skips dependencies and build output', () => {
    const { status, output } = run({
        'node_modules/x/README.md': 'https://github.com/acme/Kit',
        'test-host/vendor/x/README.md': 'https://github.com/acme/Kit',
        'README.md': 'https://github.com/acme/kit',
    });
    assert.equal(status, 0, output);
});

test('fails on a manifest whose homepage is not a GitHub repository', () => {
    const { status, output } = run({}, 'https://example.com/kit');
    assert.equal(status, 1);
    assert.match(output, /homepage/);
});
