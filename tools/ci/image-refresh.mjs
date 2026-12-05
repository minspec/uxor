#!/usr/bin/env node
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { lstatSync, readFileSync, realpathSync, writeFileSync } from 'node:fs';
import { join, resolve, sep } from 'node:path';
import { parseArgs } from 'node:util';
import { pathToFileURL } from 'node:url';

const BROWSER_IMAGE = 'mcr.microsoft.com/playwright';
const ROOT_BROWSER_PIN = 'tools/playwright-image.json';
const DIGEST = /^sha256:[0-9a-f]{64}$/;
const COMMIT = /^[0-9a-f]{40}$/;
const PATCH_VERSION = /^([0-9]+)\.([0-9]+)\.([0-9]+)$/;
const UPSTREAM = /^(?:[a-z0-9]+(?:[._-][a-z0-9]+)*(?::[0-9]+)?\/)*[a-z0-9]+(?:[._-][a-z0-9]+)*:[0-9A-Za-z_][0-9A-Za-z_.-]{0,127}$/;

function command(program, args, options = {}) {
    return execFileSync(program, args, {
        encoding: 'utf8', timeout: 60_000, maxBuffer: 4 * 1024 * 1024, ...options,
    }).trim();
}

function regularFile(root, path) {
    const file = join(root, path);
    if (!realpathSync(file).startsWith(root + sep) || !lstatSync(file).isFile() || lstatSync(file).isSymbolicLink()) {
        throw new Error(`Expected a regular file in the candidate checkout: ${path}`);
    }
    return file;
}

function read(root, path) {
    return readFileSync(regularFile(root, path), 'utf8');
}

function ownedFiles() {
    return new Set([ROOT_BROWSER_PIN]);
}

function platformKey(descriptor) {
    const { os, architecture, variant } = descriptor;
    if (!(os && architecture) || os === 'unknown' || architecture === 'unknown') return null;
    return [os, architecture, variant].filter(Boolean).join('/');
}

export function inspectRegistry(reference) {
    const args = ['buildx', 'imagetools', 'inspect', reference, '--format'];
    const metadata = JSON.parse(command('docker', [...args, '{{json .Manifest}}']));
    if (!DIGEST.test(metadata?.digest)) throw new Error(`No registry digest: ${reference}`);
    const platforms = Array.isArray(metadata.manifests)
        ? metadata.manifests
            .filter((entry) => entry.annotations?.['vnd.docker.reference.type'] !== 'attestation-manifest')
            .map((entry) => platformKey(entry.platform ?? {}))
        : [platformKey(JSON.parse(command('docker', [...args, '{{json .Image}}'])) ?? {})];
    return { digest: metadata.digest, platforms: new Set(platforms.filter(Boolean)) };
}

export function refresher(inspect = inspectRegistry) {
    const seen = new Map();
    const get = (reference) => {
        if (!seen.has(reference)) seen.set(reference, inspect(reference));
        return seen.get(reference);
    };
    return (tag, digest, nextTag = tag) => {
        if (!UPSTREAM.test(tag) || !UPSTREAM.test(nextTag) || !DIGEST.test(digest)) {
            throw new Error(`Unsupported image pin: ${tag}`);
        }
        const next = get(nextTag);
        if (!DIGEST.test(next?.digest)) throw new Error(`Invalid registry digest: ${nextTag}`);
        if (next.digest === digest && tag === nextTag) return `${tag}@${digest}`;
        const prior = get(`${tag}@${digest}`);
        if (prior.digest !== digest || !prior.platforms.size || !next.platforms.has('linux/amd64')
            || [...prior.platforms].some((platform) => !next.platforms.has(platform))) {
            throw new Error(`Registry update loses an existing or required platform: ${tag} → ${nextTag}`);
        }
        return `${nextTag}@${next.digest}`;
    };
}

export function updateDockerfile(content, refresh) {
    // Docker stage aliases and named build contexts are not upstream references.
    return content.replace(
        /^([ \t]*(?:FROM[ \t]+(?:--platform=[^\s]+[ \t]+)?|ARG[ \t]+[A-Za-z_][A-Za-z0-9_]*=))([\w./:-]+)@(sha256:[0-9a-f]{64})(?=[ \t\r\n]|$)/gm,
        (_original, start, tag, digest) => start + refresh(tag, digest),
    );
}

function lockedVersion(lock, name) {
    return lock.packages?.[`node_modules/${name}`]?.version;
}

function browserPin(version) {
    return `${BROWSER_IMAGE}:v${version}-noble`;
}

function validateBrowserGroup(root, updates = new Map()) {
    const load = (path) => updates.get(path) ?? read(root, path);
    const previousRoot = JSON.parse(read(root, 'package-lock.json'));
    const rootVersion = lockedVersion(previousRoot, '@playwright/test');
    const pinData = JSON.parse(load(ROOT_BROWSER_PIN));
    const rootPin = pinData.image;
    const [rootTag, rootDigest] = typeof rootPin === 'string' ? rootPin.split('@') : [];
    if (Object.keys(pinData).length !== 1 || !PATCH_VERSION.test(rootVersion)
        || rootTag !== browserPin(rootVersion) || !DIGEST.test(rootDigest) || rootPin !== `${rootTag}@${rootDigest}`) {
        throw new Error('Root Playwright image does not match its locked browser client');
    }
}

function applyBrowserUpdates(root, changes, refresh) {
    validateBrowserGroup(root);
    // The screenshot suite has its own browser version. Its lock and baselines move in an explicit review.
    const [tag, digest] = JSON.parse(read(root, ROOT_BROWSER_PIN)).image.split('@');
    changes.set(ROOT_BROWSER_PIN, `${JSON.stringify({ image: refresh(tag, digest) }, null, 4)}\n`);
    validateBrowserGroup(root, changes);
}

const fingerprint = (value) => createHash('sha256').update(value).digest('hex');

function validateChanges(root, updates) {
    validateBrowserGroup(root, updates);
}

export function discover(root, { inspect = inspectRegistry } = {}) {
    const checked = realpathSync(root);
    const refresh = refresher(inspect);
    const changes = new Map();
    applyBrowserUpdates(checked, changes, refresh);
    const base = command('git', ['rev-parse', 'HEAD'], { cwd: checked });
    return {
        base, files: [...changes].flatMap(([path, after]) => {
            const before = read(checked, path);
            return after === before ? [] : [{ path, before: fingerprint(before), after }];
        }),
    };
}

export function apply(root, plan) {
    const checked = realpathSync(root);
    const owned = ownedFiles();
    if (!COMMIT.test(plan?.base) || command('git', ['rev-parse', 'HEAD'], { cwd: checked }) !== plan.base
        || !Array.isArray(plan.files) || plan.files.length > owned.size) {
        throw new Error('The proposal must apply to the exact candidate commit');
    }
    const updates = new Map();
    for (const { path, before, after } of plan.files) {
        if (!owned.has(path) || updates.has(path) || typeof after !== 'string' || after.length > 1024 * 1024
            || fingerprint(read(checked, path)) !== before || fingerprint(after) === before) {
            throw new Error(`Invalid or stale image pin update: ${path}`);
        }
        updates.set(path, after);
    }
    validateChanges(checked, updates);
    for (const [path, content] of updates) writeFileSync(regularFile(checked, path), content);
    return [...updates.keys()];
}

function api(...args) {
    return JSON.parse(command('gh', ['api', ...args]));
}

function send(method, path, payload) {
    return JSON.parse(command('gh', ['api', '-X', method, path, '--input', '-'], { input: JSON.stringify(payload) }));
}

export function propose(root, plan, { repository, appSlug }) {
    if (!/^[\w.-]+\/[\w.-]+$/.test(repository ?? '') || !/^[\w-]+$/.test(appSlug ?? '')) {
        throw new Error('A repository and the installation App identity are required');
    }
    const checked = realpathSync(root);
    const owner = repository.split('/')[0];
    const repo = `repos/${repository}`;
    const updateBranch = 'maintenance/image-pins';
    const target = 'dev';
    const expected = api(`${repo}/git/ref/heads/${target}`).object.sha;
    if (expected !== plan?.base) throw new Error('Development moved during discovery; rerun against the new head');
    const files = apply(checked, plan);
    if (!files.length) return 'Image dependencies are current';
    const branches = api(`${repo}/git/matching-refs/heads/${updateBranch}`);
    const old = branches.find(({ ref }) => ref === `refs/heads/${updateBranch}`)?.object.sha;
    const member = `${appSlug}[bot]`;
    if (old && (!COMMIT.test(old) || api(`${repo}/commits/${old}`).author?.login !== member)) {
        throw new Error('The image proposal branch has a non-automation head');
    }
    const prs = api('-X', 'GET', `${repo}/pulls`, '-f', `head=${owner}:${updateBranch}`, '-f', 'state=all');
    const existing = prs.filter((pr) => pr.state === 'open');
    if (existing.length > 1 || existing.some((pr) => pr.user.login !== member || pr.base.ref !== target || pr.head.sha !== old)) {
        throw new Error('The image proposal branch has an unrelated open pull request');
    }
    const tree = send('POST', `${repo}/git/trees`, {
        base_tree: command('git', ['rev-parse', 'HEAD^{tree}'], { cwd: checked }),
        tree: files.map((path) => ({ path, mode: '100644', type: 'blob', content: read(checked, path) })),
    }).sha;
    if (!COMMIT.test(tree)) throw new Error('GitHub returned an invalid image proposal tree');
    const oldCommit = old && api(`${repo}/git/commits/${old}`);
    if (oldCommit?.tree.sha === tree) {
        if (existing.length) return existing[0].html_url;
        if (prs.some((pr) => pr.head.sha === old && pr.state === 'closed' && !pr.merged_at)) {
            return 'The previous proposal for this tree was closed';
        }
    } else {
        if (api(`${repo}/git/ref/heads/${target}`).object.sha !== expected) {
            throw new Error('Development moved while preparing the image proposal');
        }
        const parents = old && old !== expected ? [old, expected] : [expected];
        const commit = send('POST', `${repo}/git/commits`, { message: 'chore(ci): refresh image pins', tree, parents }).sha;
        if (!COMMIT.test(commit) || api(`${repo}/commits/${commit}`).author?.login !== member) {
            throw new Error('GitHub did not verify the new image proposal commit as authored by the App');
        }
        if (old) {
            send('PATCH', `${repo}/git/refs/heads/${updateBranch}`, { sha: commit, force: false });
        } else {
            send('POST', `${repo}/git/refs`, { ref: `refs/heads/${updateBranch}`, sha: commit });
        }
        if (existing.length) return existing[0].html_url;
    }
    return send('POST', `${repo}/pulls`, {
        base: target, head: updateBranch, title: 'chore(ci): refresh image pins',
        body: 'Refresh the Playwright image digest pin. Review the candidate CI results before merging.',
    }).html_url;
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? '').href) {
    const [action, ...args] = process.argv.slice(2);
    const { values } = parseArgs({
        args, options: { root: { type: 'string', default: '.' }, out: { type: 'string' }, plan: { type: 'string' } },
    });
    const root = resolve(values.root);
    if (action === 'plan' && values.out && !values.plan) {
        const report = discover(root);
        writeFileSync(values.out, JSON.stringify(report, null, 2) + '\n');
        console.log(report.files.length ? `Image refresh: ${report.files.map(({ path }) => path).join(', ')}` : 'Image dependencies are current');
    } else if (values.plan && !values.out && (action === 'apply' || action === 'propose')) {
        const report = JSON.parse(readFileSync(values.plan, 'utf8'));
        console.log(action === 'apply' ? apply(root, report).join('\n')
            : propose(root, report, { repository: process.env.GITHUB_REPOSITORY, appSlug: process.env.IMAGE_REFRESH_APP_SLUG }));
    } else {
        throw new Error('Use plan --root <checkout> --out <plan> or apply/propose --root <checkout> --plan <plan>');
    }
}
