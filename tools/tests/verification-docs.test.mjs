import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, posix } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { parseTarEntries } from '../check-kit-archive.mjs';
import {
    COMPANION_POLICY,
    companionDocsPolicyProblems,
    expandPackagistP2Versions,
    extractMateToolsFromPhp,
    loadTrackedMarkdown,
    parseComposerRequireConstraint,
    satisfiesComposerConstraint,
    validateCompanionLiveState,
} from '../check-companions.mjs';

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

test('the test inventory diagnoses a missing cited tool script', (t) => {
    const scratch = mkdtempSync(join(tmpdir(), 'uxor-inventory-test-'));
    t.after(() => rmSync(scratch, { recursive: true, force: true }));
    const checkout = join(scratch, 'checkout');
    execFileSync('git', ['clone', '--quiet', '--shared', root, checkout]);
    for (const path of ['tools/test-inventory.mjs', 'docs/TEST-INVENTORY.md', 'FOR-AGENTS.md']) {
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
    for (const path of ['tools/test-inventory.mjs', 'docs/TEST-INVENTORY.md', 'FOR-AGENTS.md']) {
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

test('companion-tooling docs structurally bind per-companion identity, security disclosure, provenance and reject retired identities across all tracked Markdown', () => {
    const docsByPath = loadTrackedMarkdown(root);
    assert.ok(docsByPath.has('AGENTS.md'), 'tracked Markdown scan includes AGENTS.md');
    assert.ok(docsByPath.has('INSTALL.md'), 'tracked Markdown scan includes INSTALL.md');
    assert.ok(docsByPath.has('SECURITY.md'), 'tracked Markdown scan includes SECURITY.md');
    assert.deepEqual(companionDocsPolicyProblems(docsByPath), []);

    // Mutation cases: per-row/entry binding, cross-row swap, legacy/mixed identity, unlinked AGENTS.md, and stale version-matched claim.
    const mutate = (path, transform) => {
        const copy = new Map(docsByPath);
        copy.set(path, transform(copy.get(path)));
        return companionDocsPolicyProblems(copy).join('\n');
    };
    assert.match(mutate('INSTALL.md', (s) => s.replaceAll('https://github.com/xormania/uxor-companion', 'https://example.invalid')), /row for xormania\/uxor missing canonical source/);
    assert.match(mutate('INSTALL.md', (s) => s.replaceAll('https://packagist.org/packages/xormania/php-xor', 'https://example.invalid')), /row for xormania\/php-xor missing Packagist registry/);
    assert.match(
        mutate('INSTALL.md', (s) => s
            .replace('https://github.com/xormania/uxor-companion/security/advisories/new', '__SWAP__')
            .replace('https://github.com/xormania/php-xor/security/advisories/new', 'https://github.com/xormania/uxor-companion/security/advisories/new')
            .replace('__SWAP__', 'https://github.com/xormania/php-xor/security/advisories/new')),
        /row for xormania\/uxor missing private security disclosure/,
        'swapping URLs across companion rows must fail structural per-row verification',
    );
    assert.match(mutate('SECURITY.md', (s) => s.replaceAll('https://github.com/xormania/uxor-companion/security/advisories/new', 'https://example.invalid')), /entry for xormania\/uxor missing private security disclosure/);
    assert.match(mutate('SECURITY.md', (s) => s.replaceAll('https://github.com/xormania/uxor-companion/security/advisories/new', 'https://evil.example/?next=https://github.com/xormania/uxor-companion/security/advisories/new')), /entry for xormania\/uxor missing private security disclosure/);
    assert.match(mutate('INSTALL.md', (s) => s.replaceAll('inputs_sha256', 'omitted')), /provenance/);
    assert.match(mutate('INSTALL.md', (s) => s.replace('requires `symfony/ai-mate-composer-plugin` to register Mate extensions', 'no install-time Composer plugin')), /falsely claims no install-time Composer plugin/);
    assert.match(mutate('FOR-AGENTS.md', (s) => s.replace('`uxor_project`', '`uxor_inspect`')), /unregistered xormania\/uxor Mate tool `uxor_inspect`/);
    assert.match(mutate('README.md', (s) => `${s}\nUse the version-matched bundled references.\n`), /version-matched/);
    assert.match(mutate('docs/TESTING.md', () => 'Install `xormania/php-xor` to run browser diagnostics.\n'), /without linking its trust\/security handoff/);
    assert.match(mutate('AGENTS.md', () => 'Install `xormania/php-xor` for Mago.\n'), /AGENTS\.md advertises executable companion tooling without linking/);
    assert.match(mutate('AGENTS.md', (s) => `${s}\nRun \`vendor/bin/symfony-dev-browser\` to debug.\n`), /retired companion identity/);
    assert.match(mutate('docs/APPLICATION-TESTING.md', (s) => `${s}\nConfigure \`extra.symfony-dev\`.\n`), /retired companion identity/);
    // Narrow migration-history exception applies only to non-instructional historical docs with explicit framing.
    assert.equal(
        mutate('CHANGELOG.md', (s) => `${s}\n- Note: \`xormania/php-xor\` was formerly named \`xormania/symfony-dev\`.\n`),
        '',
    );
    assert.match(
        mutate('CHANGELOG.md', (s) => `${s}\n- Run \`vendor/bin/symfony-dev setup\`.\n`),
        /retired companion identity/,
    );
});

test('static companion live-readiness validator catches missing stable Packagist releases, stale sources, digest typos, tool drift, and disabled private reporting', () => {
    const phpXor = COMPANION_POLICY.find((entry) => entry.packageName === 'xormania/php-xor');
    const uxor = COMPANION_POLICY.find((entry) => entry.packageName === 'xormania/uxor');
    assert.ok(phpXor && uxor);

    assert.equal(parseComposerRequireConstraint("Run `composer require --dev 'xormania/uxor:^0.3.7'`", 'xormania/uxor'), '^0.3.7');
    assert.equal(parseComposerRequireConstraint("composer require --dev 'xormania/php-xor:^0.1'", 'xormania/php-xor'), '^0.1');
    assert.equal(satisfiesComposerConstraint('0.3.8', '^0.3.7'), true);
    assert.equal(satisfiesComposerConstraint('0.3.6', '^0.3.7'), false);
    assert.equal(satisfiesComposerConstraint('0.4.0', '^0.3.7'), false);
    assert.equal(satisfiesComposerConstraint('0.1.0', '^0.1'), true);
    assert.equal(satisfiesComposerConstraint('0.2.0', '^0.1'), false);
    assert.equal(satisfiesComposerConstraint('dev-main', '^0.1'), false);
    assert.equal(satisfiesComposerConstraint('0.1.0-beta1', '^0.1'), false);
    assert.deepEqual(
        expandPackagistP2Versions([
            { version: '0.1.1', source: { url: 'https://github.com/xormania/php-xor.git' } },
            { version: '0.1.0' },
        ]).map((v) => [v.version, v.source?.url]),
        [
            ['0.1.1', 'https://github.com/xormania/php-xor.git'],
            ['0.1.0', 'https://github.com/xormania/php-xor.git'],
        ],
    );
    assert.deepEqual(
        extractMateToolsFromPhp("#[MateTool('uxor_project')]\n#[MateTool('uxor_catalog')]"),
        ['uxor_catalog', 'uxor_project'],
    );

    const validPhpXor = {
        composerJson: {
            name: 'xormania/php-xor',
            type: 'composer-plugin',
            bin: ['bin/php-xor', 'bin/php-xor-mago', 'bin/php-xor-browser'],
            extra: { class: 'Xormania\\PhpXor\\Composer\\Plugin' },
            support: { source: 'https://github.com/xormania/php-xor' },
            require: { 'symfony/ai-mate-composer-plugin': '^1.0.0-BETA1' },
        },
        readmeText: "composer require --dev 'xormania/php-xor:^0.1'\n",
        defaultBranchCompare: { status: 'ahead' },
        packagistJson: {
            package: {
                name: 'xormania/php-xor',
                repository: 'https://github.com/xormania/php-xor.git',
                abandoned: false,
            },
        },
        packagistP2Json: {
            packages: {
                'xormania/php-xor': [
                    { version: '0.1.0', source: { url: 'https://github.com/xormania/php-xor.git' } },
                ],
            },
        },
        privateReportingJson: { enabled: true },
    };
    assert.deepEqual(validateCompanionLiveState(phpXor, validPhpXor), []);

    assert.match(
        validateCompanionLiveState(phpXor, {
            ...validPhpXor,
            packagistP2Json: { packages: { 'xormania/php-xor': [] } },
        }).join('\n'),
        /publishes no stable releases for advertised constraint "\^0\.1"/,
    );
    assert.match(
        validateCompanionLiveState(phpXor, {
            ...validPhpXor,
            packagistP2Json: {
                packages: {
                    'xormania/php-xor': [
                        { version: '0.1.0', source: { url: 'https://github.com/xormania/uxor.git' } },
                    ],
                },
            },
        }).join('\n'),
        /no published stable Packagist release from https:\/\/github\.com\/xormania\/php-xor satisfies advertised constraint "\^0\.1"/,
    );
    assert.match(
        validateCompanionLiveState(phpXor, {
            ...validPhpXor,
            composerJson: { ...validPhpXor.composerJson, name: 'xormania/symfony-dev', bin: ['bin/symfony-dev'] },
        }).join('\n'),
        /pinned composer\.json name is "xormania\/symfony-dev"/,
    );
    assert.match(
        validateCompanionLiveState(phpXor, { ...validPhpXor, defaultBranchCompare: { status: 'diverged' } }).join('\n'),
        /is not on main/,
    );
    assert.match(
        validateCompanionLiveState(phpXor, { ...validPhpXor, packagistJson: null }).join('\n'),
        /Packagist package metadata unavailable/,
    );
    assert.match(
        validateCompanionLiveState(phpXor, { ...validPhpXor, privateReportingJson: { enabled: false } }).join('\n'),
        /private vulnerability reporting is not enabled/,
    );

    const docsByPath = loadTrackedMarkdown(root);
    const validUxor = {
        composerJson: {
            name: 'xormania/uxor',
            type: 'library',
            bin: ['bin/uxor'],
            require: { 'symfony/ai-mate-composer-plugin': '^1.0.0-BETA1' },
            support: { source: 'https://github.com/xormania/uxor-companion' },
        },
        readmeText: "composer require --dev 'xormania/uxor:^0.3.7'\n",
        defaultBranchCompare: { status: 'identical' },
        packagistJson: { package: { name: 'xormania/uxor', repository: 'https://github.com/xormania/uxor-companion' } },
        packagistP2Json: {
            packages: {
                'xormania/uxor': [
                    { version: '0.3.7', source: { url: 'https://github.com/xormania/uxor-companion.git' } },
                ],
            },
        },
        bundledIndexJson: {
            source: {
                ref: '0.3.7',
                inputs_sha256: '8b97b4840de16afc623d01156f801ff0740479b9ea5b9bd8e8c96c91405b7906',
            },
        },
        capabilitiesPhp: uxor.expectedMateTools.map((name) => `#[MateTool('${name}')]`).join('\n'),
        privateReportingJson: { enabled: true },
    };
    assert.deepEqual(validateCompanionLiveState(uxor, validUxor, docsByPath), []);

    assert.match(
        validateCompanionLiveState(uxor, {
            ...validUxor,
            bundledIndexJson: {
                source: {
                    ref: '0.3.7',
                    inputs_sha256: '8b97b4840de16afc623d01156f801ff0740479b9ea5b9bd8e8c96c91405b9706',
                },
            },
        }, docsByPath).join('\n'),
        /does not match pinned resources\/uxor\/index\.json source\.inputs_sha256/,
    );
    assert.match(
        validateCompanionLiveState(uxor, {
            ...validUxor,
            capabilitiesPhp: "#[MateTool('uxor_catalog')]",
        }, docsByPath).join('\n'),
        /registers Mate tools \["uxor_catalog"\]/,
    );
    assert.match(
        validateCompanionLiveState(uxor, {
            ...validUxor,
            composerJson: { ...validUxor.composerJson, suggest: { 'xormania/symfony-dev': 'stale' } },
        }, docsByPath).join('\n'),
        /still references retired xormania\/symfony-dev/,
    );
});

function stripFencedCode(markdown) {
    const lines = markdown.replace(/\r\n/g, '\n').split('\n');
    const out = [];
    let fence = null;
    for (const line of lines) {
        if (fence) {
            if (fence.test(line)) fence = null;
            out.push('');
            continue;
        }
        const open = line.match(/^\s*(`{3,}|~{3,})(.*)$/);
        if (open && !(open[1][0] === '`' && open[2].includes('`'))) {
            const ch = open[1][0] === '`' ? '`' : '~';
            fence = new RegExp(`^\\s*${ch}{${open[1].length},}\\s*$`);
            out.push('');
            continue;
        }
        out.push(line);
    }
    return out.join('\n');
}

function githubHeadingSlugs(markdown) {
    const counts = new Map();
    const slugs = new Set();
    for (const line of stripFencedCode(markdown).split('\n')) {
        const match = line.match(/^#{1,6}\s+(.+?)\s*#*\s*$/);
        if (!match) continue;
        const plain = match[1]
            .replace(/`([^`]*)`/g, '$1')
            .replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1')
            .replace(/<[^>]+>/g, '')
            .replace(/[*_~]/g, '')
            .trim()
            .toLowerCase();
        const base = plain
            .replace(/[^\p{L}\p{N}\s-]/gu, '')
            .replace(/\s+/g, '-')
            .replace(/^-+|-+$/g, '');
        if (!base) continue;
        const seen = counts.get(base) ?? 0;
        counts.set(base, seen + 1);
        slugs.add(seen === 0 ? base : `${base}-${seen}`);
    }
    return slugs;
}

function brokenRelativeMarkdownLinks(docsByPath, fileExists) {
    const slugCache = new Map();
    const slugsFor = (path) => {
        if (!slugCache.has(path)) {
            const text = docsByPath.get(path) ?? (fileExists(path) ? readFileSync(join(root, path), 'utf8') : '');
            slugCache.set(path, githubHeadingSlugs(text));
        }
        return slugCache.get(path);
    };
    const broken = [];
    for (const [path, raw] of docsByPath) {
        const body = stripFencedCode(raw).replace(/(`+)[^`]*?\1/g, '');
        for (const [, angle, bare] of body.matchAll(/!?\[[^\]\n]+\]\(\s*(?:<([^>\n]+)>|([^\s)]+))/g)) {
            const target = angle ?? bare;
            if (/^(?:[?]|\/\/|[a-z][a-z0-9+.-]*:)/i.test(target)) continue;
            const [relPart, fragment] = target.split('#', 2);
            const cleanRel = decodeURIComponent(relPart.split('?', 1)[0]);
            const destination = cleanRel === ''
                ? path
                : posix.normalize(posix.join(posix.dirname(path), cleanRel)).replace(/\/$/, '');
            if (destination.startsWith('..') || (!docsByPath.has(destination) && !fileExists(destination))) {
                broken.push(`${path} -> ${target} (missing target ${destination})`);
                continue;
            }
            if (fragment && destination.endsWith('.md')) {
                const decodedFragment = decodeURIComponent(fragment).toLowerCase();
                if (!slugsFor(destination).has(decodedFragment)) {
                    broken.push(`${path} -> ${target} (missing anchor #${decodedFragment} in ${destination})`);
                }
            }
        }
    }
    return broken;
}

test('tracked markdown relative links and heading anchors resolve across the repository', () => {
    const docsByPath = loadTrackedMarkdown(root);
    const existsInRepo = (rel) => existsSync(join(root, rel));
    assert.deepEqual(brokenRelativeMarkdownLinks(docsByPath, existsInRepo), []);

    // Mutation cases: broken relative file target and broken heading anchor fail immediately.
    const brokenFile = new Map([['docs/a.md', 'See [missing](missing.md).\n']]);
    assert.match(brokenRelativeMarkdownLinks(brokenFile, () => false).join('\n'), /missing target docs\/missing\.md/);

    const brokenAnchor = new Map([
        ['docs/a.md', 'See [section](b.md#does-not-exist).\n'],
        ['docs/b.md', '# Guide\n\n## Real Section\n'],
    ]);
    assert.match(brokenRelativeMarkdownLinks(brokenAnchor, () => false).join('\n'), /missing anchor #does-not-exist in docs\/b\.md/);
});
