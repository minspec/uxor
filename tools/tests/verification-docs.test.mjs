import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { cpSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, posix } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { parseTarEntries } from '../check-kit-archive.mjs';

const root = fileURLToPath(new URL('../../', import.meta.url));

const MOVING_REF_URL_RE = /https?:\/\/(?:github\.com\/xormania\/uxor\/(?:blob|tree|raw)|raw\.githubusercontent\.com\/xormania\/uxor)\/(?:main|master|dev|HEAD)(?:\/|\b)/gi;

function movingRefViolations(files) {
    const violations = [];
    for (const [path, text] of files) {
        for (const match of text.matchAll(MOVING_REF_URL_RE)) {
            violations.push(`${path}: ${match[0]}`);
        }
    }
    return violations;
}

const COMPANION_POLICY = [
    {
        packageName: 'xormania/uxor',
        sourceUrl: 'https://github.com/xormania/uxor-companion',
        packagistUrl: 'https://packagist.org/packages/xormania/uxor',
        securityUrl: 'https://github.com/xormania/uxor-companion/security/advisories/new',
        provenanceFields: [/resources\/uxor\/index\.json/, /\b0\.3\.\d+\b/, /\b[0-9a-f]{40}\b/, /inputs_sha256/],
    },
    {
        packageName: 'xormania/symfony-dev',
        sourceUrl: 'https://github.com/xormania/symfony-dev',
        packagistUrl: 'https://packagist.org/packages/xormania/symfony-dev',
        securityUrl: 'https://github.com/xormania/symfony-dev/security/advisories/new',
        provenanceFields: [/auto-setup:\s*false/, /--trust-project-code/],
    },
];

function extractMarkdownTargets(markdown) {
    const urls = new Set();
    const relativeTargets = new Set();
    for (const [, angle, bare] of markdown.matchAll(/\[[^\]\n]+\]\(\s*(?:<([^>\n]+)>|([^\s)]+))\s*\)/g)) {
        const raw = (angle ?? bare).trim();
        if (/^https?:\/\//i.test(raw)) {
            try {
                urls.add(new URL(raw).href);
            } catch {
                // Ignore malformed URLs; they cannot satisfy exact URL policy checks.
            }
        } else {
            relativeTargets.add(raw);
        }
    }
    for (const [, autolink] of markdown.matchAll(/<(https?:\/\/[^>\s]+)>/g)) {
        try {
            urls.add(new URL(autolink).href);
        } catch {
            // Ignore malformed autolinks.
        }
    }
    return { urls, relativeTargets };
}

function companionDocsPolicyProblems(docsByPath) {
    const problems = [];
    const install = docsByPath.get('INSTALL.md') ?? '';
    const security = docsByPath.get('SECURITY.md') ?? '';
    const installUrls = extractMarkdownTargets(install).urls;
    const securityUrls = extractMarkdownTargets(security).urls;

    for (const entry of COMPANION_POLICY) {
        for (const [label, value] of [
            ['canonical source', entry.sourceUrl],
            ['Packagist registry', entry.packagistUrl],
            ['private security disclosure', entry.securityUrl],
        ]) {
            if (!installUrls.has(value)) {
                problems.push(`INSTALL.md missing ${entry.packageName} ${label}: ${value}`);
            }
            if (!securityUrls.has(value)) {
                problems.push(`SECURITY.md missing ${entry.packageName} ${label}: ${value}`);
            }
        }
        if (!/PHP\s*8\.4/i.test(install) || !/Symfony\s*7\.4/i.test(install)) {
            problems.push(`INSTALL.md missing tested compatibility for ${entry.packageName}`);
        }
        for (const pattern of entry.provenanceFields) {
            if (!pattern.test(install)) {
                problems.push(`INSTALL.md missing ${entry.packageName} provenance/trust field matching ${pattern}`);
            }
        }
    }

    for (const [path, text] of docsByPath) {
        if (/\b(?:version-matched|shared[- ]version)\b/i.test(text)) {
            problems.push(`${path} must not claim shared/version-matched companion versioning`);
        }
        const advertisesCompanion = /\b(?:xormania\/symfony-dev|composer\s+require\b[^\n]*xormania\/uxor|vendor\/bin\/(?:uxor|symfony-dev))\b/.test(text);
        if (advertisesCompanion && path !== 'INSTALL.md' && path !== 'SECURITY.md') {
            const { urls, relativeTargets } = extractMarkdownTargets(text);
            const linksHandoff = [...relativeTargets].some((target) => target.endsWith('INSTALL.md#optional-companion-packages') || target.endsWith('SECURITY.md#companion-packages'))
                || COMPANION_POLICY.every((entry) => urls.has(entry.securityUrl));
            if (!linksHandoff) {
                problems.push(`${path} advertises executable companion tooling without linking its trust/security handoff`);
            }
        }
    }

    return problems;
}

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
    assert.match(text, /INSTALL\.md#security-and-trusted-input/, 'README.md must link trusted-input guidance inside the shipped archive');
});

test('shipped kit archive markdown contains no moving-ref links to main, dev or HEAD', () => {
    const tarBuffer = execFileSync('git', ['archive', '--format=tar', 'HEAD'], { cwd: root, maxBuffer: 64 * 1024 * 1024 });
    const archivedMarkdown = [];
    for (const entry of parseTarEntries(tarBuffer)) {
        if (entry.typeflag === '0' && entry.name.endsWith('.md') && entry.content) {
            archivedMarkdown.push([entry.name, entry.content.toString('utf8')]);
        }
    }
    assert.ok(archivedMarkdown.some(([name]) => name === 'README.md'), 'README.md is checked from archive');
    assert.ok(archivedMarkdown.some(([name]) => name === 'INSTALL.md'), 'INSTALL.md is checked from archive');

    // Also check working-tree README.md and INSTALL.md before commit so local edits fail immediately.
    const workingEntryDocs = ['README.md', 'INSTALL.md'].map((name) => [name, readFileSync(join(root, name), 'utf8')]);
    assert.deepEqual(movingRefViolations(workingEntryDocs), [], 'working-tree shipped entry docs must not link moving refs');
    assert.deepEqual(movingRefViolations(archivedMarkdown), [], 'exported archive markdown must not link moving refs');

    // Mutation cases proving every moving-ref form is rejected.
    const samples = [
        'https://github.com/xormania/uxor/blob/main/FOR-AGENTS.md',
        'https://github.com/xormania/uxor/raw/main/docs/RECIPES.md',
        'https://github.com/xormania/uxor/blob/dev/docs/GUIDE.md',
        'https://github.com/xormania/uxor/blob/HEAD/SECURITY.md',
        'https://raw.githubusercontent.com/xormania/uxor/main/docs/RECIPES.md',
        'https://raw.githubusercontent.com/xormania/uxor/dev/FOR-AGENTS.md',
        'https://raw.githubusercontent.com/xormania/uxor/HEAD/INSTALL.md',
    ];
    for (const url of samples) {
        const hits = movingRefViolations([['README.md', `See [doc](${url}).\n`]]);
        assert.equal(hits.length, 1, `expected moving-ref rejection for ${url}`);
    }
});

test('companion-tooling docs declare canonical source, Packagist registry, private security route and provenance', () => {
    const trackedDocs = [
        'README.md',
        'INSTALL.md',
        'FOR-AGENTS.md',
        'SECURITY.md',
        'CONTRIBUTING.md',
        'docs/APPLICATION-TESTING.md',
        'docs/TESTING.md',
    ];
    const docsByPath = new Map(trackedDocs.map((path) => [path, readFileSync(join(root, path), 'utf8')]));
    assert.deepEqual(companionDocsPolicyProblems(docsByPath), []);

    // Mutation cases: missing source, Packagist, security disclosure, provenance, handoff link, or stale version-matched claim.
    const mutate = (path, transform) => {
        const copy = new Map(docsByPath);
        copy.set(path, transform(copy.get(path)));
        return companionDocsPolicyProblems(copy).join('\n');
    };
    assert.match(mutate('INSTALL.md', (s) => s.replaceAll('https://github.com/xormania/uxor-companion', 'https://example.invalid')), /canonical source/);
    assert.match(mutate('INSTALL.md', (s) => s.replaceAll('https://packagist.org/packages/xormania/symfony-dev', 'https://example.invalid')), /Packagist registry/);
    assert.match(mutate('SECURITY.md', (s) => s.replaceAll('https://github.com/xormania/uxor-companion/security/advisories/new', 'https://example.invalid')), /private security disclosure/);
    assert.match(mutate('SECURITY.md', (s) => s.replaceAll('https://github.com/xormania/uxor-companion/security/advisories/new', 'https://evil.example/?next=https://github.com/xormania/uxor-companion/security/advisories/new')), /private security disclosure/);
    assert.match(mutate('INSTALL.md', (s) => s.replaceAll('inputs_sha256', 'omitted')), /provenance/);
    assert.match(mutate('README.md', (s) => `${s}\nUse the version-matched bundled references.\n`), /version-matched/);
    assert.match(mutate('docs/TESTING.md', () => 'Install `xormania/symfony-dev` to run browser diagnostics.\n'), /without linking its trust\/security handoff/);
});
