import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { cpSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, posix } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../../', import.meta.url));

test('the test inventory diagnoses a missing cited tool script', (t) => {
    const scratch = mkdtempSync(join(tmpdir(), 'uxor-inventory-test-'));
    t.after(() => rmSync(scratch, { recursive: true, force: true }));
    const checkout = join(scratch, 'checkout');
    execFileSync('git', ['clone', '--quiet', '--shared', root, checkout]);
    for (const path of ['tools/test-inventory.mjs', 'docs/TEST-INVENTORY.md']) {
        cpSync(join(root, path), join(checkout, path));
    }

    const verify = () => {
        const result = spawnSync(process.execPath, ['tools/test-inventory.mjs'], {
            cwd: checkout, encoding: 'utf8', timeout: 15_000,
        });
        assert.ifError(result.error);
        return result;
    };

    const baseline = verify();
    assert.equal(baseline.status, 0, baseline.stderr);
    const checks = [
        'tools/security-policy.mjs',
        'tools/tests/ci-changes.sh',
    ];
    for (const path of checks) rmSync(join(checkout, path));

    const absent = verify();
    assert.notEqual(absent.status, 0, 'inventory verification rejects missing cited scripts');
    for (const path of checks) {
        assert.ok(absent.stderr.includes(path), `the diagnostic names ${path}:\n${absent.stderr}`);
    }
});

test('the test inventory names a browser spec or a demo PHPUnit class it does not cite', (t) => {
    const scratch = mkdtempSync(join(tmpdir(), 'uxor-inventory-test-'));
    t.after(() => rmSync(scratch, { recursive: true, force: true }));
    const checkout = join(scratch, 'checkout');
    execFileSync('git', ['clone', '--quiet', '--shared', root, checkout]);
    for (const path of ['tools/test-inventory.mjs', 'docs/TEST-INVENTORY.md']) {
        cpSync(join(root, path), join(checkout, path));
    }
    const verify = () => spawnSync(process.execPath, ['tools/test-inventory.mjs'], { cwd: checkout, encoding: 'utf8', timeout: 15_000 });
    assert.equal(verify().status, 0, 'the inventory cites every test of the checkout');

    // a lab spec, a spec whose name is a word of the inventory's prose, and a demo test class, none of them cited
    writeFileSync(join(checkout, 'tests/e2e/lab.uncited.spec.ts'), '');
    writeFileSync(join(checkout, 'tests/e2e/states.spec.ts'), '');
    mkdirSync(join(checkout, 'demo/tests/Uncited'), { recursive: true });
    writeFileSync(join(checkout, 'demo/tests/Uncited/UncitedTest.php'), '<?php\n');
    const result = verify();
    assert.notEqual(result.status, 0, 'an uncited test fails the inventory');
    for (const path of ['tests/e2e/lab.uncited.spec.ts', 'tests/e2e/states.spec.ts', 'demo/tests/Uncited/UncitedTest.php']) {
        assert.ok(result.stderr.includes(`${path} is cited nowhere`), `the diagnostic names ${path}:\n${result.stderr}`);
    }
});

test('the kit archive contains the relative inline link and image targets of its entry pages', () => {
    const archive = execFileSync('git', ['archive', '--format=tar.gz', 'HEAD'], { cwd: root, maxBuffer: 32 * 1024 * 1024 });
    const members = new Set(execFileSync('tar', ['-tzf', '-'], { input: archive, encoding: 'utf8' }).trim().split('\n'));
    const broken = [];
    for (const path of ['README.md', 'INSTALL.md']) {
        assert.ok(members.has(path), `${path} ships in the archive`);
        const markdown = readFileSync(join(root, path), 'utf8');
        for (const [, angle, bare] of markdown.matchAll(/!?\[[^\]\n]+\]\(\s*(?:<([^>\n]+)>|([^\s)]+))/g)) {
            const target = angle ?? bare;
            if (/^(?:[#?]|\/\/|[a-z][a-z0-9+.-]*:)/i.test(target)) continue;
            const destination = posix.join(posix.dirname(path), decodeURIComponent(target.split(/[?#]/, 1)[0]));
            if (!members.has(destination) && !members.has(destination + '/')) broken.push(`${path} → ${target}`);
        }
    }
    assert.deepEqual(broken, [], 'relative links and images work when browsing the distribution archive');
});

test('top-level README security claims stay aligned with layouts CSP nonces and trusted input', () => {
    const baseLayout = readFileSync(join(root, 'layouts/templates/layouts/base.html.twig'), 'utf8');
    const hasInlineLayoutScript = /<script\b/.test(baseLayout) || /importmap\s*\(/.test(baseLayout);
    assert.ok(hasInlineLayoutScript, 'layouts/base.html.twig still carries the inline theme/importmap scripts');

    const text = readFileSync(join(root, 'README.md'), 'utf8');
    assert.doesNotMatch(
        text,
        /(?<!component )recipes emit (?:zero|no) inline scripts/i,
        'README.md must scope inline-script claims to component recipes rather than all recipes',
    );
    assert.match(text, /csp_script_nonce/, 'README.md must disclose layouts CSP nonce setup');
    assert.match(text, /layouts\/README\.md#content-security-policy/, 'README.md must link to the layouts CSP contract');
    assert.match(text, /trusted input/i, 'README.md must disclose the trusted-input boundary for props and attribute names');
});
