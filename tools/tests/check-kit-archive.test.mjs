// Fail-closed allowlist and mutation tests for tools/check-kit-archive.mjs.
// Run: node --test tools/tests/check-kit-archive.test.mjs
import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { chmodSync, mkdirSync, mkdtempSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import {
    ALLOWED_ROOT_FILES,
    checkRepositoryArchive,
    verifyKitArchive,
} from '../check-kit-archive.mjs';

const root = fileURLToPath(new URL('../../', import.meta.url));

function makeRepo(t) {
    const dir = mkdtempSync(join(tmpdir(), 'uxor-kit-archive-test-'));
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    const write = (rel, content) => {
        const full = join(dir, rel);
        mkdirSync(dirname(full), { recursive: true });
        writeFileSync(full, content);
    };
    const git = (...args) => execFileSync('git', [
        '-C', dir,
        '-c', 'user.name=Local Test',
        '-c', 'user.email=test@example.invalid',
        ...args,
    ], { encoding: 'utf8' });

    git('init', '-q');
    write('.gitattributes', [
        '/.github export-ignore',
        '/.agents export-ignore',
        '/docs export-ignore',
        '/tools export-ignore',
        '/*/tests export-ignore',
        '/.gitattributes export-ignore',
    ].join('\n') + '\n');
    write('manifest.json', JSON.stringify({ name: 'Fixture', homepage: 'https://github.com/example/kit' }));
    write('README.md', '# Fixture\n');
    write('INSTALL.md', '# Install\n');
    write('LICENSE', 'MIT\n');
    write('NOTICE', 'Notice\n');
    write('icon.svg', '<svg></svg>\n');
    write('kit.css', '/* css */\n');
    write('kit.js', '// js\n');
    write('button/manifest.json', JSON.stringify({
        type: 'component',
        name: 'Button',
        'copy-files': { 'templates/': 'templates/' },
    }));
    write('button/README.md', '# Button\n');
    write('button/templates/components/Button.html.twig', '<button></button>\n');
    write('button/tests/button.spec.ts', '// ignored recipe test\n');
    write('tools/helper.mjs', '// ignored tool\n');
    write('.agents/skills/test-host/SKILL.md', '# ignored agent skill\n');
    git('add', '-A');
    git('commit', '-q', '-m', 'initial fixture');
    return { dir, write, git };
}

test('the real UXor repository archive passes the fail-closed allowlist check', () => {
    const result = checkRepositoryArchive(root, 'HEAD');
    assert.deepEqual(result.problems, []);
    assert.ok(result.recipeCount >= 60, `expected full recipe catalog, got ${result.recipeCount}`);
    assert.ok(result.fileCount > result.recipeCount * 2);

    const cli = spawnSync(process.execPath, ['tools/check-kit-archive.mjs'], { cwd: root, encoding: 'utf8' });
    assert.equal(cli.status, 0, cli.stderr);
    assert.match(cli.stdout, /Kit archive verified:/);
});

test('a clean minimal kit fixture passes', (t) => {
    const repo = makeRepo(t);
    const result = checkRepositoryArchive(repo.dir, 'HEAD');
    assert.deepEqual(result.problems, []);
    assert.equal(result.recipeCount, 1);
    assert.equal(result.fileCount, ALLOWED_ROOT_FILES.size + 3);
});

test('rejects an unexpected root executable or metadata file (e.g. agent-status, .env)', (t) => {
    const repo = makeRepo(t);
    repo.write('agent-status', '#!/bin/sh\necho leak\n');
    chmodSync(join(repo.dir, 'agent-status'), 0o755);
    repo.write('.env', 'APP_SECRET=not-for-export\n');
    repo.git('add', '-A');
    repo.git('commit', '-q', '-m', 'add stray root files');

    const result = checkRepositoryArchive(repo.dir, 'HEAD');
    assert.ok(result.problems.some((p) => p.includes('Unexpected root file exported in kit archive: agent-status')), result.problems.join('\n'));
    assert.ok(result.problems.some((p) => p.includes('Unexpected root file exported in kit archive: .env')), result.problems.join('\n'));
});

test('rejects unrelated files committed inside a recipe directory outside manifest.json copy-files', (t) => {
    const repo = makeRepo(t);
    repo.write('button/maintainer-notes.txt', 'internal scratch note\n');
    repo.write('button/notes/todo.md', '# not part of recipe payload\n');
    repo.git('add', '-A');
    repo.git('commit', '-q', '-m', 'add stray files inside recipe');

    const result = checkRepositoryArchive(repo.dir, 'HEAD');
    const joined = result.problems.join('\n');
    assert.match(joined, /Unexpected file inside recipe directory exported in kit archive: button\/maintainer-notes\.txt/);
    assert.match(joined, /Unexpected file inside recipe directory exported in kit archive: button\/notes\/todo\.md/);
});

test('rejects unignored agent, tool, or recipe test directories', (t) => {
    const repo = makeRepo(t);
    repo.write('.gitattributes', '/.gitattributes export-ignore\n');
    repo.git('add', '-A');
    repo.git('commit', '-q', '-m', 'drop directory export-ignore rules');

    const result = checkRepositoryArchive(repo.dir, 'HEAD');
    const joined = result.problems.join('\n');
    assert.match(joined, /Unexpected top-level directory exported in kit archive: \.agents\//);
    assert.match(joined, /Unexpected top-level directory exported in kit archive: tools\//);
    assert.match(joined, /Recipe test path must be export-ignored: button\/tests\/button\.spec\.ts/);
});

test('rejects symlinks exported inside a recipe or root', (t) => {
    const repo = makeRepo(t);
    symlinkSync('../LICENSE', join(repo.dir, 'button/LINK'));
    repo.git('add', '-A');
    repo.git('commit', '-q', '-m', 'add symlink inside recipe');

    const result = checkRepositoryArchive(repo.dir, 'HEAD');
    assert.ok(
        result.problems.some((p) => p.includes('symlink') && p.includes('button/LINK')),
        result.problems.join('\n'),
    );
});

test('rejects missing required root or recipe payload', (t) => {
    const repo = makeRepo(t);
    repo.write('.gitattributes', [
        '/.github export-ignore',
        '/.agents export-ignore',
        '/docs export-ignore',
        '/tools export-ignore',
        '/*/tests export-ignore',
        '/.gitattributes export-ignore',
        '/INSTALL.md export-ignore',
        '/button/README.md export-ignore',
    ].join('\n') + '\n');
    repo.git('add', '-A');
    repo.git('commit', '-q', '-m', 'export-ignore required kit files');

    const result = checkRepositoryArchive(repo.dir, 'HEAD');
    const joined = result.problems.join('\n');
    assert.match(joined, /Required root kit file missing from archive: INSTALL\.md/);
    assert.match(joined, /Required recipe file missing from archive: button\/README\.md/);
});

test('rejects hardlinks, non-regular entries, and path traversal in tar entries', () => {
    const baseEntries = [
        ...[...ALLOWED_ROOT_FILES].map((name) => ({
            name,
            typeflag: '0',
            content: name === 'manifest.json'
                ? Buffer.from(JSON.stringify({ name: 'Fixture', homepage: 'https://github.com/example/kit' }))
                : Buffer.from('ok\n'),
        })),
        { name: 'button/', typeflag: '5', content: null },
        { name: 'button/manifest.json', typeflag: '0', content: Buffer.from('{}') },
        { name: 'button/README.md', typeflag: '0', content: Buffer.from('# Button\n') },
        { name: 'button/hardlink', typeflag: '1', linkname: 'LICENSE', content: null },
        { name: 'button/fifo', typeflag: '6', content: null },
        { name: '../escape.txt', typeflag: '0', content: Buffer.from('x') },
        { name: '/etc/passwd', typeflag: '0', content: Buffer.from('x') },
    ];
    const result = verifyKitArchive(baseEntries, {
        recipes: ['button'],
        expectedRecipeFiles: ['button/manifest.json', 'button/README.md'],
    });
    const joined = result.problems.join('\n');
    assert.match(joined, /hardlink.*button\/hardlink/);
    assert.match(joined, /type=6.*button\/fifo/);
    assert.match(joined, /Unsafe traversal.*\.\.\/escape\.txt/);
    assert.match(joined, /Unsafe absolute.*\/etc\/passwd/);
});
