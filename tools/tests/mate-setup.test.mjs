// What a contributor's install leaves behind, checked from files alone:
//
// - every tracked composer.lock that locks Symfony AI Mate locks the version the root lock gives, so the package,
//   the demo and the development application run one Mate;
// - what UXor's setup writes in the development application (packages/uxor/dev/app) when its Composer plugin first
//   runs there is ignored and untracked, so a fresh `packages/uxor/dev/run.py prepare` leaves `git status` clean;
// - in a checkout where an application's dependencies are installed, each path package (xormania/uxor in the
//   development application) is installed with the type its lock gives. Composer does not reinstall a path package
//   whose reference is unchanged, so after a pull that changes the package's type an install leaves the old one, and
//   a plugin stays inactive with no message. Skipped where nothing is installed, as in CI before an install.
//
// Run: node --test tools/tests/mate-setup.test.mjs
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../..', import.meta.url));
const MATE = 'symfony/ai-mate';
const DEV_APP = 'packages/uxor/dev/app';
// What UXor's setup and its Composer plugin write in a fresh development application: the integrations of
// packages/uxor/src/SetupIntegration.php that apply there, the receipt and the ignore files beside them, and the
// development profiler defaults.
const SETUP_OUTPUT = [
    '.uxor/README.md', '.uxor/browser.mjs', '.uxor/setup-ownership.json', '.uxor/.gitignore',
    '.uxor/mago/config.toml', '.uxor/mago/worker.php', '.uxor/mago/.gitignore',
    'mago.toml', 'config/packages/dev/uxor.php',
].map((path) => `${DEV_APP}/${path}`);

function git(args) {
    const run = spawnSync('git', args, { cwd: root, encoding: 'utf8' });
    assert.ok(run.status === 0 || run.status === 1, run.stderr);
    return run.stdout;
}

const readJson = (path) => JSON.parse(readFileSync(join(root, path), 'utf8'));
const lockedPackages = (lock) => [...(lock.packages ?? []), ...(lock['packages-dev'] ?? [])];
const locks = git(['ls-files', '-z', '--', 'composer.lock', '**/composer.lock']).split('\0').filter(Boolean);

test('every composer.lock that locks Symfony AI Mate locks the same version as the root lock', () => {
    const versions = {};
    for (const lock of locks) {
        const mate = lockedPackages(readJson(lock)).find((pkg) => pkg.name === MATE);
        if (mate) {
            versions[lock] = mate.version;
        }
    }
    assert.ok(versions['composer.lock'], `the root composer.lock locks ${MATE}`);
    assert.ok(Object.keys(versions).length > 1, `another composer.lock than the root's locks ${MATE}`);
    const expected = Object.fromEntries(Object.keys(versions).map((lock) => [lock, versions['composer.lock']]));
    assert.deepEqual(versions, expected, `the ${MATE} version of each composer.lock that locks it`);
});

test('what UXor\'s setup writes in the development application is ignored and untracked', () => {
    // -v -n prints one line per path: the matching rule's source, line and pattern, or empty fields when none matches.
    // A negated pattern ("!…") matches without ignoring.
    const rules = Object.fromEntries(git(['check-ignore', '--no-index', '-v', '-n', '--', ...SETUP_OUTPUT])
        .split('\n').filter(Boolean).map((line) => {
            const [rule, path] = line.split('\t');
            const [source, , pattern] = rule.split(':');
            return [path, '' !== source && !pattern.startsWith('!')];
        }));
    const ignored = Object.fromEntries(SETUP_OUTPUT.map((path) => [path, rules[path] === true]));
    assert.deepEqual(ignored, Object.fromEntries(SETUP_OUTPUT.map((path) => [path, true])),
        `each path UXor's setup writes in ${DEV_APP} is ignored (packages/uxor/dev/.gitignore holds the application's rules)`);
    assert.deepEqual(git(['ls-files', '--', ...SETUP_OUTPUT]).split('\n').filter(Boolean), [],
        `no path UXor's setup writes in ${DEV_APP} is tracked`);
});

test('an installed application holds each path package with the type its lock gives', (t) => {
    const checked = {};
    const expected = {};
    for (const lock of locks) {
        const installedFile = join(dirname(lock), 'vendor/composer/installed.json');
        if (!existsSync(join(root, installedFile))) {
            continue;
        }
        const installedJson = readJson(installedFile);
        const installed = new Map((Array.isArray(installedJson) ? installedJson : installedJson.packages ?? [])
            .map((pkg) => [pkg.name, pkg]));
        for (const pkg of lockedPackages(readJson(lock)).filter((locked) => locked.dist?.type === 'path')) {
            if (installed.has(pkg.name)) {
                const at = `${installedFile}: ${pkg.name}`;
                checked[at] = installed.get(pkg.name).type ?? 'library';
                expected[at] = pkg.type ?? 'library';
            }
        }
    }
    if (0 === Object.keys(checked).length) {
        t.skip('no application with a path package is installed in this checkout');
        return;
    }
    assert.deepEqual(checked, expected,
        'the installed type of each path package, as its lock gives it (after a change of type, run `composer reinstall <package>` in that application)');
});
