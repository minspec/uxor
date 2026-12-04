// Exercise the actual checker against committed source files and Git's separate export rules.
import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { appendFileSync, cpSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../../', import.meta.url));
const checker = 'packages/uxor/tools/check-package.py';
const alertAction = 'alert/templates/components/Alert/Action.html.twig';

function fixture(t) {
    const scratch = mkdtempSync(join(tmpdir(), 'uxor-archive-test-'));
    t.after(() => rmSync(scratch, { recursive: true, force: true }));
    const checkout = join(scratch, 'checkout');
    const head = execFileSync('git', ['rev-parse', 'HEAD'], { cwd: root, encoding: 'utf8' }).trim();
    execFileSync('git', ['clone', '--quiet', '--shared', '--no-checkout', root, checkout]);

    function git(...args) {
        return execFileSync('git', ['-C', checkout, ...args]);
    }

    git('checkout', '--quiet', '--detach', head);
    mkdirSync(dirname(join(checkout, checker)), { recursive: true });
    cpSync(join(root, checker), join(checkout, checker));

    function commit(...paths) {
        git('add', '--', ...paths);
        git('-c', 'user.name=Archive fixture', '-c', 'user.email=archive-fixture@example.test', '-c', 'commit.gpgSign=false',
            'commit', '--quiet', '--no-verify', '-m', 'Fixture change');
    }

    return {
        checkout,
        commit,
        git,
        exclude(path) {
            appendFileSync(join(checkout, '.gitattributes'), `\n/${path} export-ignore\n`);
            commit('.gitattributes');
            git('cat-file', '-e', `HEAD:${path}`);
            const archive = git('archive', '--format=tar.gz', 'HEAD');
            const exported = execFileSync('tar', ['-tzf', '-'], { input: archive, encoding: 'utf8' });
            assert.ok(!exported.split('\n').includes(path), `${path} is absent from the archive and present in HEAD`);
        },
        check() {
            const result = spawnSync('python3', [checker], {
                cwd: checkout,
                encoding: 'utf8',
                env: { ...process.env, TMPDIR: scratch },
                timeout: 30_000,
            });
            assert.ifError(result.error);
            return result;
        },
    };
}

test('The shared Toolkit and Composer archive excludes the launcher and website sources', (t) => {
    const kit = fixture(t);
    // Give both paths tracked canaries even on revisions before Fast Track.
    for (const dir of ['fasttrack', 'packages/website']) {
        mkdirSync(join(kit.checkout, dir), { recursive: true });
        writeFileSync(join(kit.checkout, dir, 'archive-canary.txt'), 'Dedicated distribution only.\n');
    }
    kit.commit('fasttrack/archive-canary.txt', 'packages/website/archive-canary.txt');
    const archive = kit.git('archive', '--format=tar.gz', 'HEAD');
    const listing = execFileSync('tar', ['-tzf', '-'], { input: archive, encoding: 'utf8' });
    assert.match(listing, /^composer\.json$/m);
    assert.match(listing, /^kbd\/manifest\.json$/m);
    assert.doesNotMatch(listing, /^(?:fasttrack|packages\/website)\//m);
});

test('The separate Fasttrack distribution pins the selected installer and website bytes', (t) => {
    const kit = fixture(t);
    const builder = join(kit.checkout, 'tools/build-fasttrack');
    assert.ok(existsSync(builder), 'The checkout provides the Fasttrack distribution builder');
    const home = 'packages/website/templates/site/home.html.twig';
    const marker = 'This page belongs to the selected release.';
    writeFileSync(join(kit.checkout, home), marker);
    kit.commit(home);
    const revision = kit.git('rev-parse', 'HEAD').toString().trim();
    const license = kit.git('show', revision + ':LICENSE').toString();
    writeFileSync(join(kit.checkout, home), 'A later committed page');
    appendFileSync(join(kit.checkout, 'LICENSE'), '\nLater revision fixture.\n');
    appendFileSync(join(kit.checkout, 'NOTICE'), '\nLater revision fixture.\n');
    kit.commit(home, 'LICENSE', 'NOTICE');
    const dir = join(kit.checkout, 'dist');
    const url = `http://127.0.0.1:8800/${revision}`;
    execFileSync(builder, ['--ref', revision, '--base-url', url, '--output', dir], { cwd: kit.checkout });
    assert.deepEqual(readdirSync(dir).sort(), ['install.sh', 'website.tar.gz']);
    const archive = readFileSync(join(dir, 'website.tar.gz'));
    const installer = readFileSync(join(dir, 'install.sh'), 'utf8');
    assert.ok(installer.includes(revision), 'The launcher identifies the selected commit');
    assert.ok(installer.includes(url), 'The launcher fetches its separately served website');
    const sha256 = createHash('sha256').update(archive).digest('hex');
    assert.ok(installer.includes(sha256), 'The launcher pins the digest of these website bytes');
    assert.equal(execFileSync('tar', ['-xOzf', '-', 'templates/site/home.html.twig'],
        { input: archive, encoding: 'utf8' }), marker);
    const comments = installer.split('\n').filter(line => line.startsWith('#')).map(line => line.replace(/^# ?/, '')).join('\n');
    assert.ok(comments.includes(license.trimEnd()), 'The distributed launcher contains its MIT license as comments');
    const listing = execFileSync('tar', ['-tzf', '-'], { input: archive, encoding: 'utf8' }).split('\n');
    assert.ok(listing.includes('composer.json'), 'The website distribution contains its root Composer project manifest');
    const manifest = execFileSync('tar', ['-xOzf', '-', 'composer.json'], { input: archive });
    assert.deepEqual(manifest, kit.git('show', revision + ':packages/website/composer.json'));
    const { name, type } = JSON.parse(manifest);
    assert.deepEqual({ name, type }, { name: 'xormania/website', type: 'project' });
    assert.ok(!listing.includes('assets/styles/site.css'), 'The starter omits its former custom site stylesheet');
    // Published 0.3.6 recipe digests. CI can check the delivered modules in a shallow checkout.
    for (const [path, digest] of [
        ['assets/controllers/theme_toggle_controller.js', '9be14c6aa2be24edaa608a2dcd4d1cbacd4227c143355af1a97eefe5fe81fe34'],
        ['assets/lib/uxor-turbo.js', '3bf19417f4ce65de287b0e6d14d590a30891b135ddf3f6e4ad43d1d633dc6e2e'],
    ]) {
        assert.ok(listing.includes(path), `The website distribution carries ${path}`);
        const module = execFileSync('tar', ['-xOzf', '-', path], { input: archive });
        assert.equal(createHash('sha256').update(module).digest('hex'), digest, `${path} matches the UXor 0.3.6 release`);
    }
    for (const [path, source] of [
        ['LICENSE', 'LICENSE'],
        ['NOTICE', 'NOTICE'],
        ['licenses/flowbite-icons/LICENSE', 'packages/website/licenses/flowbite-icons/LICENSE'],
    ]) {
        assert.ok(listing.includes(path), `The website payload carries ${path}`);
        const bytes = execFileSync('tar', ['-xOzf', '-', path], { input: archive });
        assert.deepEqual(bytes, kit.git('show', revision + ':' + source), `The archive preserves the selected ${source} bytes at ${path}`);
    }
});

test('an export exclusion cannot drop a tracked Twig file from a declared recipe directory', (t) => {
    const kit = fixture(t);
    kit.exclude(alertAction);
    const result = kit.check();

    assert.notEqual(result.status, 0, result.stdout);
    assert.ok(result.stderr.includes(alertAction), result.stderr);
});

test('a declared recipe copy source must be a directory even when the file itself is exported', (t) => {
    const kit = fixture(t);
    const manifestPath = 'alert/manifest.json';
    const manifestFile = join(kit.checkout, manifestPath);
    const manifest = JSON.parse(readFileSync(manifestFile, 'utf8'));
    const file = 'proof.css';
    const source = `alert/${file}`;
    manifest['copy-files'][file] = 'assets/styles/';
    writeFileSync(join(kit.checkout, source), '/* extra source */\n');
    writeFileSync(manifestFile, JSON.stringify(manifest));
    kit.commit(manifestPath, source);

    const result = kit.check();
    assert.notEqual(result.status, 0, result.stdout);
    assert.ok(result.stderr.includes(file), result.stderr);
    assert.match(result.stderr, /copy-files.*directory/i);
});

test('a nested copy source is checked independently of its renamed destination', (t) => {
    const kit = fixture(t);
    const manifestPath = 'alert/manifest.json';
    const manifestFile = join(kit.checkout, manifestPath);
    const manifest = JSON.parse(readFileSync(manifestFile, 'utf8'));
    const sourceDirectory = 'extras/release/';
    const source = `alert/${sourceDirectory}skin.css`;
    manifest['copy-files'][sourceDirectory] = 'assets/styles/renamed/';
    mkdirSync(dirname(join(kit.checkout, source)), { recursive: true });
    writeFileSync(join(kit.checkout, source), '/* extra source */\n');
    writeFileSync(manifestFile, JSON.stringify(manifest));
    kit.commit(manifestPath, source);

    const complete = kit.check();
    assert.equal(complete.status, 0, complete.stderr);
    kit.exclude(source);

    const result = kit.check();
    assert.notEqual(result.status, 0, result.stdout);
    assert.ok(result.stderr.includes(source), result.stderr);
});

test('the archive checker reads committed recipe manifests, independent of local edits', (t) => {
    const kit = fixture(t);
    const manifestFile = join(kit.checkout, 'alert/manifest.json');
    const manifest = JSON.parse(readFileSync(manifestFile, 'utf8'));
    manifest['copy-files']['local-only.css'] = 'assets/styles/local-only.css';
    writeFileSync(manifestFile, JSON.stringify(manifest));
    writeFileSync(join(kit.checkout, 'alert/templates/local-only.html.twig'), '<p>Local only.</p>\n');

    const result = kit.check();
    assert.equal(result.status, 0, result.stderr);
});
