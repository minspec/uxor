// The test host's production image (test-host/Dockerfile, target frankenphp_prod) is built and started by CI, not only read as text
// (test-host/tests/Security/ProductionConfigurationTest.php): a lane that runs for a change to any of the image's build inputs
// (ci.yml's Changes job and tools/ci-changes.sh, or a workflow's pull_request paths), and a lane of the
// release checks. Each lane names the target it builds, builds it from the repository root with test-host/Dockerfile (the
// kit's files the image needs sit beside the test host; test-host/Dockerfile.dockerignore, an allow-list, chooses them) and states
// its one platform, linux/amd64. The development image keeps the repository bind-mounted, as on disk.
// Run: node --test tools/tests/prod-image-workflow.test.mjs
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { stepIn } from './workflow-step.mjs';

const root = fileURLToPath(new URL('../..', import.meta.url));
const workflowsDir = '.github/workflows';
const websiteInputs = ['INSTALL.md', 'llms.txt', 'docs/GUIDE.md', 'website/src/Renderer.php', 'website/templates/recipe.html.twig', 'website/resources/guides.json'];
/**
 * The image's build inputs: the Dockerfile and its allow-list, the Compose files and FrankenPHP's; what the test host's vendor/
 * holds (test-host/composer.json, test-host/composer.lock: a development-only package the app needs at run time is how the
 * image first failed); tools/sync-test-host, which the builder runs; and test-host/config/, where the production-only
 * configuration lives, which no other lane boots. Also what can change the paths the image needs: a recipe's manifest
 * (copy-files declares what the allow-list must admit), the root files the allow-list admits, and a new top-level
 * directory or file, which the allow-list does not know.
 */
const TRIGGERS = [
    'test-host/Dockerfile',
    'test-host/Dockerfile.dockerignore',
    'test-host/compose.yaml',
    'test-host/compose.override.yaml',
    'test-host/frankenphp/Caddyfile',
    'test-host/frankenphp/docker-entrypoint.sh',
    'test-host/composer.json',
    'test-host/composer.lock',
    'tools/sync-test-host',
    'test-host/config/packages/twig.yaml',
    'test-host/config/services.yaml',
    'alert/manifest.json',
    'manifest.json',
    'kit.css',
    'kit.js',
    'tools/kit/KitReader.php',
    'brand-new-dir/notes.txt',
    'NEW-ROOT-FILE.md',
    // the test host is the app the image runs, and its files behave differently in prod (no dev packages, no Toolkit bundle):
    // every entry the image admits; the lane's own harness; a new directory whatever the file's name
    'tools/tests/prod-image.sh',
    'test-host/src/Controller/HomeController.php',
    'test-host/templates/base.html.twig',
    'test-host/.env',
    'test-host/importmap.php',
    'test-host/symfony.lock',
    'test-host/public/index.php',
    'test-host/bin/console',
    'brand-new-dir/README.md',
    // the lane's definition in CI (release-checks.yml runs on the release pull request, daily on dev and by hand)
    '.github/workflows/ci.yml',
    // an existing recipe's files of every kind the image holds: it copies, syncs and renders them without development
    // packages (a recipe's binary files reaching the installation page was a production-only failure)
    'alert/templates/components/Alert.html.twig',
    'alert/assets/controllers/uxor_alert_controller.js',
    'alert/README.md',
    'editor/src/UXor/Editor/EditorExtension.php',
    'oauth/config/uxor_oauth.example.yaml',
];
/** The image leaves out browser specs, recipe tests, website sources and contributor documentation. */
const UNRELATED = [
    ...websiteInputs,
    'tests/e2e/smoke.spec.ts',
    'alert/tests/alert.spec.ts',
    'alert/tests/screenshots/with-list-dark.png',
    'docs/TESTING.md',
    'tools/docs-lint.mjs',
];
const workflows = readdirSync(join(root, workflowsDir))
    .filter((name) => /\.ya?ml$/.test(name))
    .map((name) => ({ path: `${workflowsDir}/${name}`, text: readFileSync(join(root, workflowsDir, name), 'utf8') }));

const code = (text) => text.split('\n').filter((line) => !/^\s*#/.test(line)).map((line) => line.replace(/\s+#.*$/, '')).join('\n');

/** The jobs of a workflow (jobs at 4 spaces), their comment lines left out. */
function jobs(workflow) {
    const at = workflow.text.indexOf('\njobs:\n');
    if (at < 0) return [];
    const body = workflow.text.slice(at);
    return [...body.matchAll(/^ {4}([a-z][a-z0-9_-]*):\n([\s\S]*?)(?=^ {4}[a-z][a-z0-9_-]*:\n|(?![\s\S]))/gm)].map(([, id, text]) => ({ workflow, id, text: code(text) }));
}

/** Whether a job builds the frankenphp_prod target, named in the job, with no development Compose override. */
const buildsProd = (job) => /frankenphp_prod\b(?!_)/.test(job.text) && /\b(?:docker\s+(?:buildx\s+)?(?:build|bake)|docker\/(?:bake|build-push)-action@|compose\s.*\bbuild\b|prod-image\.sh)/.test(job.text) && !/compose\.override\.yaml/.test(job.text);

/** Whether a job starts a container from the image it built: docker run, compose up on named files, or the harness. */
function startsIt(job) {
    if (/\bdocker\s+(?:container\s+)?run\b/.test(job.text) || /\btools\/tests\/prod-image\.sh\b/.test(job.text)) return true;
    const ups = job.text.split('\n').filter((line) => /\bdocker\s+compose\b.*\bup\b/.test(line));
    return ups.some((line) => /\s(?:-f|--file)[\s=]/.test(line)) || (ups.length > 0 && /\bCOMPOSE_FILE:/.test(job.text));
}

const prodLanes = () => workflows.flatMap(jobs).filter((job) => buildsProd(job) && startsIt(job));
const label = (job) => `${job.workflow.path} ${job.id}`;

/** The ci.yml jobs tools/ci-changes.sh selects for these changed paths. */
function selected(paths) {
    const result = spawnSync('bash', ['tools/ci-changes.sh'], { cwd: root, input: `${paths.join('\n')}\n`, encoding: 'utf8' });
    assert.equal(result.status, 0, result.stderr);
    return new Set(result.stdout.split('\n').filter((line) => line.endsWith('=true')).map((line) => line.slice(0, -'=true'.length)));
}

/** Whether a pull_request path pattern (`*` within a directory, `**` across them) matches a path. */
const globMatches = (pattern, path) => new RegExp(`^${pattern.split('**').map((part) => part.split('*').map((piece) => piece.replace(/[.+?^${}()|[\]\\]/g, '\\$&')).join('[^/]*')).join('.*')}$`).test(path);

/** Whether a lane runs for a change to each of TRIGGERS and for none of UNRELATED. */
function filteredToImageChanges(job) {
    const paths = /^ {4}pull_request:\n(?: {8}.*\n)*? {8}paths:\n((?: {12}- .*\n)+)/m.exec(job.workflow.text)?.[1];
    if (paths) {
        const listed = paths.split('\n').map((line) => line.trim().replace(/^- /, '').replace(/^['"]|['"]$/g, ''));
        const runs = (path) => listed.some((pattern) => pattern && globMatches(pattern, path));
        return TRIGGERS.every(runs) && !UNRELATED.some(runs);
    }
    const gate = /^ {8}if:.*\bneeds\.changes\.outputs\.([a-z0-9_-]+)\b/m.exec(job.text)?.[1];
    if (job.workflow.path !== `${workflowsDir}/ci.yml` || !gate) return false;
    return TRIGGERS.every((path) => selected([path]).has(gate)) && UNRELATED.every((path) => !selected([path]).has(gate));
}

test('a CI lane builds and starts the production image when one of its build inputs changes, and only then', () => {
    const lanes = prodLanes();
    assert.ok(lanes.length > 0, 'a workflow job builds the frankenphp_prod target and starts it');
    const ci = lanes.find((job) => job.workflow.path === `${workflowsDir}/ci.yml`);
    // ci.yml's lane, through tools/ci-changes.sh: the build inputs that do not select it, by name
    const gate = ci && /^ {8}if:.*\bneeds\.changes\.outputs\.([a-z0-9_-]+)\b/m.exec(ci.text)?.[1];
    if (gate) {
        assert.deepEqual(TRIGGERS.filter((path) => !selected([path]).has(gate)), [], `build inputs that do not select ${label(ci)}`);
        assert.deepEqual(UNRELATED.filter((path) => selected([path]).has(gate)), [], `unrelated changes that select ${label(ci)}`);
    }
    assert.ok(
        lanes.some(filteredToImageChanges),
        `a production-image lane runs for changes to ${TRIGGERS.join(', ')} and not for ${UNRELATED.join(', ')}; lanes: ${lanes.map(label).join(', ')}`,
    );
});

test('the release checks build and start the production image', () => {
    const lanes = prodLanes().filter((job) => job.workflow.path === `${workflowsDir}/release-checks.yml`);
    assert.ok(lanes.length > 0, `${workflowsDir}/release-checks.yml has a job that builds the frankenphp_prod target and starts it`);
});

test('every production-image lane states linux/amd64 as its one platform', () => {
    const lanes = prodLanes();
    assert.ok(lanes.length > 0, 'a workflow job builds the frankenphp_prod target and starts it');
    for (const job of lanes) {
        assert.match(job.text, /(?:platforms?[:=]\s*['"]?|--platform[\s=]+)linux\/amd64\b/, `${label(job)} states its platform, linux/amd64`);
        const platforms = [...job.text.matchAll(/\blinux\/[a-z0-9]+(?:\/v\d)?\b/g)].map((m) => m[0]);
        assert.deepEqual([...new Set(platforms)], ['linux/amd64'], `${label(job)} builds for linux/amd64 only`);
    }
});

test('every production-image lane builds from the repository root with test-host/Dockerfile', () => {
    const lanes = prodLanes();
    assert.ok(lanes.length > 0, 'a workflow job builds the frankenphp_prod target and starts it');
    for (const job of lanes) {
        const cli = /(?:^|\s)(?:-f|--file)[\s=]+['"]?test-host\/Dockerfile['"]?(?:\s.*)?\s['"]?\.\/?['"]?\s*$/m.test(job.text);
        const action = /^\s+file:\s*['"]?test-host\/Dockerfile['"]?\s*$/m.test(job.text) && /^\s+context:\s*['"]?\.\/?['"]?\s*$/m.test(job.text);
        assert.ok(cli || action, `${label(job)} builds with -f test-host/Dockerfile from the repository root`);
        assert.doesNotMatch(job.text, /(?:^|\s)['"]?\.?\/?test-host['"]?\s*$|context:\s*['"]?\.?\/?test-host['"]?\s*$/m, `${label(job)} does not build from test-host/`);
    }
});

test('test-host/Dockerfile.dockerignore is an allow-list', () => {
    const path = join(root, 'test-host/Dockerfile.dockerignore');
    assert.ok(existsSync(path), 'test-host/Dockerfile.dockerignore exists (BuildKit reads it for test-host/Dockerfile in place of the context\'s .dockerignore)');
    const rules = readFileSync(path, 'utf8').split('\n').map((line) => line.trim()).filter((line) => line && !line.startsWith('#'));
    assert.ok(['*', '**'].includes(rules[0]), `it starts by excluding everything, so every file in the image is named: first rule ${JSON.stringify(rules[0])}`);
    assert.ok(rules.slice(1).every((rule) => rule.startsWith('!') || !/^\*\*?$/.test(rule)), 'no later rule excludes everything again');
});

test('the test host image builds in the workflows take the repository root as their source, not test-host/', () => {
    for (const name of ['ci.yml', 'monthly.yml', 'release-checks.yml']) {
        const text = code(readFileSync(join(root, workflowsDir, name), 'utf8'));
        const sources = [...text.matchAll(/^\s+source:\s*(\S+)\s*$/gm)].map((m) => m[1].replace(/^['"]|['"]$/g, ''));
        assert.ok(sources.length > 0, `${name} builds the test host image with a bake source`);
        for (const source of sources) {
            assert.doesNotMatch(source, /(?:^|\/)test-host\/?$/, `${name}: bake source ${source} is test-host/, not the repository root`);
        }
        assert.match(text, /^\s+test-host\/compose\.yaml\s*$/m, `${name}: the bake files name test-host/compose.yaml from the root`);
    }
});

test('the development image still runs the repository bind-mounted, the app in /app/test-host', () => {
    const override = code(readFileSync(join(root, 'test-host/compose.override.yaml'), 'utf8'));
    assert.match(override, /^\s+target:\s*frankenphp_dev\s*$/m, 'it builds the frankenphp_dev target');
    assert.match(override, /^\s+-\s*['"]?\.\.\/:\/app['"]?\s*$/m, 'the repository is mounted at /app');
    assert.match(override, /^\s+working_dir:\s*\/app\/test-host\s*$/m, 'the working directory is /app/test-host');
    assert.match(override, /^\s+SERVER_ROOT:\s*['"]?\/app\/test-host\/public['"]?\s*$/m, 'SERVER_ROOT is /app/test-host/public');
});

test('the release fallback builds and tests the same production image as the CI push', () => {
    const workflow = (file) => readFileSync(join(root, workflowsDir, file), 'utf8');
    const command = (file, step) => stepIn(workflow(file), 'prod-image', step).run.replace(/uxor-test-host-prod:(?:ci|release)/g, 'uxor-test-host-prod:test');
    for (const step of ['build', 'prod-image']) {
        assert.equal(command('release-checks.yml', step), command('ci.yml', step), `production ${step} contract`);
    }
});

// The test host's entries are named in three places: test-host/Dockerfile.dockerignore re-includes them (`!test-host/<entry>`), the
// harness refuses any other entry at the top of test-host/ (tools/tests/prod-image.sh), and the classifier runs the lane for
// them (tools/ci-changes.sh). An entry added to one and not the others fails here until it is in all three.
test('the image admits, the harness expects and the lane runs for the same test-host entries', () => {
    const allowed = new Set(readFileSync(join(root, 'test-host/Dockerfile.dockerignore'), 'utf8').split('\n')
        .map((line) => /^!test-host\/([^/\s]+)\/?$/.exec(line.trim())?.[1]).filter(Boolean));
    const harnessLine = readFileSync(join(root, 'tools/tests/prod-image.sh'), 'utf8').split('\n').find((line) => line.includes('ls -A test-host | grep -vxF'));
    assert.ok(harnessLine, 'tools/tests/prod-image.sh lists the entries it expects at the top of test-host/ (ls -A test-host | grep -vxF -e …)');
    const expected = new Set([...harnessLine.matchAll(/ -e ([^\s"]+)/g)].map((match) => match[1]));
    assert.ok(allowed.size > 0, 'test-host/Dockerfile.dockerignore re-includes test-host entries (!test-host/<entry>)');
    assert.deepEqual([...expected].sort(), [...allowed].sort(), 'the harness expects exactly the entries test-host/Dockerfile.dockerignore admits');

    // every admitted entry runs the lane: a file under each directory, and each file itself
    const probe = (entry) => (isDirectory(entry) ? `test-host/${entry}/a-new-file` : `test-host/${entry}`);
    const missing = [...allowed].map(probe).filter((path) => !selected([path]).has('prod-image'));
    assert.deepEqual(missing, [], 'tools/ci-changes.sh does not run the production image for these admitted test-host paths');

    // and the classifier names no test-host entry for the lane that the image does not admit, but the build's own definition
    const definition = new Set(['Dockerfile', 'Dockerfile.dockerignore', 'compose.yaml', 'compose.override.yaml']);
    const named = new Set(readFileSync(join(root, 'tools/ci-changes.sh'), 'utf8').split('\n')
        .filter((line) => /\bprod-image\b/.test(line) && /^\s*test-host\//.test(line))
        .flatMap((line) => [...line.split(')')[0].matchAll(/test-host\/([^/|\s*]+)/g)].map((match) => match[1])));
    const unadmitted = [...named].filter((entry) => !allowed.has(entry) && !definition.has(entry));
    assert.deepEqual(unadmitted, [], 'tools/ci-changes.sh runs the production image for test-host entries test-host/Dockerfile.dockerignore does not admit');
});

function isDirectory(entry) {
    try {
        return readdirSync(join(root, 'test-host', entry)).length >= 0;
    } catch {
        return false;
    }
}

// A recipe's files are admitted by kind (test-host/Dockerfile.dockerignore: `![a-z0-9]*/<kind>`), and the lane runs for each
// kind the image holds: a kind added to the allow-list fails here until the classifier runs the lane for it.
test('the lane runs for every kind of recipe file the image admits', () => {
    const kinds = readFileSync(join(root, 'test-host/Dockerfile.dockerignore'), 'utf8').split('\n')
        .map((line) => /^!\[a-z0-9\]\*\/([^/\s]+)\/?$/.exec(line.trim())?.[1]).filter(Boolean);
    assert.ok(kinds.length > 0, 'test-host/Dockerfile.dockerignore admits recipe files by kind (![a-z0-9]*/<kind>)');
    // in an existing recipe: a file of that name, or a file under that directory
    const probe = (kind) => (/\.[a-z]+$/.test(kind) ? `alert/${kind}` : `alert/${kind}/a-new-file`);
    const missing = kinds.map(probe).filter((path) => !selected([path]).has('prod-image'));
    assert.deepEqual(missing, [], 'tools/ci-changes.sh does not run the production image for these kinds of recipe file the image admits');
});

// The root files the image holds are named in the allow-list (`!<file>`): each runs the lane, so a
// root file added to the image fails here until the classifier runs the lane for it.
test('the lane runs for every root file the image admits', () => {
    const files = readFileSync(join(root, 'test-host/Dockerfile.dockerignore'), 'utf8').split('\n')
        .map((line) => /^!([A-Za-z0-9][^/*\s]*)$/.exec(line.trim())?.[1]).filter(Boolean);
    assert.ok(files.includes('manifest.json'), 'test-host/Dockerfile.dockerignore admits the root files by name (!manifest.json, …)');
    const missing = files.filter((path) => !selected([path]).has('prod-image'));
    assert.deepEqual(missing, [], 'tools/ci-changes.sh does not run the production image for these root files the image admits');
});
