// The smoke test of tools/agent-status, the read-only status an agent runs first. It runs in a scratch checkout of
// its own, with stand-ins first on PATH for Docker and for every command that could reach the network or start
// something, each recording its call. The checkout holds the Mago wrapper, launcher and Serena build script as text
// that records any run of them. Against three Dockers (one that does not answer, one with no images, one with both
// images), it exits 0, changes no file in the checkout or the home directory, starts nothing, reaches no network, and
// executes none of those three (it may read them as text). It prints, for this checkout, its path and
// branch and whether it is a linked worktree; the Git identity commits will carry; whether the commit hook is
// installed; whether Docker answers and the Mago and Serena images are prepared; whether the test host's dependencies
// are installed; whether a stale demo/public/assets compile is there; which of the ports are taken; and, last, what
// to ask the maintainer for when the session has no Serena tools.
// Run: node --test tools/tests/*.test.mjs
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../..', import.meta.url));
const script = path.join(root, 'tools/agent-status');
const PORTS = ['DEMO_PORT', 'PW_BROWSER_PORT', 'WEBSITE_PORT'];
// The Mago wrapper, launcher and Serena build script, which the status may read but must not run, and the files the
// launcher builds from
const MAGO = ['tools/mago', 'packages/uxor/bin/uxor-mago', 'packages/uxor/resources/mago/serena/build.sh'];
const MAGO_RESOURCES = 'packages/uxor/resources/mago';
// Commands that could reach the network or start something. curl, wget and nc may reach this host only.
const LAUNCHERS = [
    'docker-compose', 'podman', 'nerdctl', 'buildah', 'composer', 'npm', 'npx', 'pnpm', 'yarn', 'pip', 'pip3', 'uv',
    'gh', 'ssh', 'scp', 'sftp', 'rsync', 'socat', 'telnet', 'curl', 'wget', 'nc', 'ncat',
];
// What the status may ask Docker: whether it answers, and which images it holds
const DOCKER_READS = ['info', 'version', 'images', 'inspect', 'image inspect', 'image ls', 'image list', 'system info', 'context show', 'context ls'];
const LOCAL = /^(?:localhost|127\.0\.0\.1|::1|\[::1\])$/;

// Every file and directory under dir, with what a write would change
function snapshot(dir) {
    const state = {};
    const walk = (current) => {
        for (const entry of fs.readdirSync(current, { withFileTypes: true })) {
            const full = path.join(current, entry.name);
            const stat = fs.lstatSync(full);
            state[path.relative(dir, full)] = entry.isSymbolicLink()
                ? `link ${fs.readlinkSync(full)}`
                : `${stat.mode} ${stat.size} ${stat.mtimeMs}`;
            if (entry.isDirectory()) {
                walk(full);
            }
        }
    };
    walk(dir);
    return state;
}

function executable(file, text) {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, text);
    fs.chmodSync(file, 0o755);
}

const quoted = (text) => `'${text.replaceAll("'", "'\\''")}'`;

// The words of a recorded call after its options; the values of Docker's and Git's global options are skipped
function words(line, valued = []) {
    const [, ...tokens] = line.split(/\s+/).filter(Boolean);
    const out = [];
    for (let index = 0; index < tokens.length; index += 1) {
        if (valued.includes(tokens[index])) {
            index += 1;
        } else if (!tokens[index].startsWith('-')) {
            out.push(tokens[index]);
        }
    }
    return out;
}

// The recorded calls that start something, reach the network, or run the Mago wrapper or launcher
function forbidden(calls) {
    return calls.filter((line) => {
        const [name] = line.split(' ');
        if (name === 'executed') {
            return true;
        }
        if (name === 'docker') {
            const [first = '', second = ''] = words(line, ['--context', '-c', '--host', '-H', '--config', '--log-level', '-l']);
            return !DOCKER_READS.includes(first) && !DOCKER_READS.includes(`${first} ${second}`);
        }
        if (name === 'git') {
            const [first = '', second = ''] = words(line, ['-C', '-c']);
            return ['fetch', 'pull', 'push', 'clone', 'ls-remote'].includes(first)
                || (first === 'remote' && ['update', 'show', 'prune'].includes(second))
                || (first === 'submodule' && second === 'update')
                || (first === 'archive' && /\s--remote\b/.test(line));
        }
        if (name === 'curl' || name === 'wget') {
            const urls = [...line.matchAll(/\b[a-z][a-z0-9+.-]*:\/\/(\[[^\]]+\]|[^/:\s]+)/gi)].map((match) => match[1]);
            return urls.length === 0 || !urls.every((host) => LOCAL.test(host));
        }
        if (name === 'nc' || name === 'ncat') {
            return !words(line).filter((word) => !/^\d+(?:-\d+)?$/.test(word)).every((host) => LOCAL.test(host));
        }
        return true;
    });
}

test('tools/agent-status reports on a checkout, starting nothing, changing nothing and reaching no network', (t) => {
    assert.ok(fs.existsSync(script), 'tools/agent-status exists');
    const launcher = fs.readFileSync(path.join(root, MAGO[1]), 'utf8');
    const images = ['cli', 'serena'].map((kind) => launcher.match(new RegExp(`^${kind}_image=\\$\\{UXOR_MAGO_IMAGE:-(.+)\\}$`, 'm'))?.[1]);
    assert.ok(images.every(Boolean), `the launcher names its two images: ${images}`);

    const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'agent-status-'));
    t.after(() => fs.rmSync(scratch, { recursive: true, force: true }));
    const [checkout, home, bin] = ['checkout', 'home', 'bin'].map((name) => path.join(scratch, name));
    const calls = path.join(scratch, 'calls.log');
    const dockerState = path.join(scratch, 'docker-state');
    for (const dir of [checkout, home, bin]) {
        fs.mkdirSync(dir);
    }

    // The scratch checkout: the script, the launcher's build files, and the Mago wrapper, launcher and build script
    // (each records a run of it and stops), committed on a branch of its own, with its own identity
    const realGit = spawnSync('sh', ['-c', 'command -v git'], { encoding: 'utf8' }).stdout.trim();
    const clean = Object.fromEntries(Object.entries(process.env).filter(([name]) => !name.startsWith('GIT_') && !PORTS.includes(name) && name !== 'UXOR_MAGO_IMAGE'));
    const env = { ...clean, HOME: home, GIT_CONFIG_NOSYSTEM: '1', GIT_CONFIG_GLOBAL: path.join(home, '.gitconfig') };
    const git = (...args) => {
        const run = spawnSync(realGit, args, { cwd: checkout, env, encoding: 'utf8' });
        assert.equal(run.status, 0, run.stderr);
    };
    git('init', '--quiet', '--initial-branch=test/agent-status-smoke');
    git('config', 'user.name', 'Test Person');
    git('config', 'user.email', 'person@example.test');
    git('config', 'commit.gpgsign', 'false');
    executable(path.join(checkout, 'tools/agent-status'), fs.readFileSync(script));
    fs.cpSync(path.join(root, MAGO_RESOURCES), path.join(checkout, MAGO_RESOURCES), { recursive: true });
    for (const file of MAGO) {
        const text = fs.readFileSync(path.join(root, file), 'utf8');
        const record = `printf 'executed %s %s\\n' ${quoted(file)} "$*" >> ${quoted(calls)}; exit 97\n`;
        executable(path.join(checkout, file), text.startsWith('#!') ? text.replace(/^(#![^\n]*\n)/, `$1${record}`) : `${record}${text}`);
    }
    const past = new Date('2001-01-01T00:00:00Z'); // older than the index, so a status check need not refresh it
    for (const file of Object.keys(snapshot(checkout)).filter((name) => !name.startsWith('.git'))) {
        fs.utimesSync(path.join(checkout, file), past, past);
    }
    git('add', '--all');
    git('commit', '--quiet', '--message', 'test: a scratch checkout');

    // Stand-ins that record each call: Docker answers by the state file; the others fail; git records and runs
    const record = (name) => `#!/bin/sh\nprintf '%s %s\\n' ${name} "$*" >> ${quoted(calls)}\n`;
    executable(path.join(bin, 'docker'), `${record('docker')}state=$(cat ${quoted(dockerState)})
if [ "$state" = down ]; then echo 'Cannot connect to the Docker daemon. Is the docker daemon running?' >&2; exit 1; fi
case " $* " in
    *" image inspect "*|" inspect "*)
        if [ "$state" = ready ]; then echo 'sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef'; exit 0; fi
        echo 'Error: No such image' >&2; exit 1 ;;
    *" images "*|*" image ls "*|*" image list "*)
        if [ "$state" = ready ]; then printf '%s\\n' ${images.map(quoted).join(' ')}; fi; exit 0 ;;
    *" info "*|*" version "*) echo 'Server Version: 29.0.0'; exit 0 ;;
esac
exit 1
`);
    for (const name of LAUNCHERS) {
        executable(path.join(bin, name), `${record(name)}exit ${['curl', 'wget'].includes(name) ? 7 : 1}\n`);
    }
    executable(path.join(bin, 'git'), `${record('git')}exec ${quoted(realGit)} "$@"\n`);

    const outputs = {};
    for (const state of ['down', 'empty', 'ready']) {
        fs.writeFileSync(dockerState, state);
        fs.rmSync(calls, { force: true });
        const before = { checkout: snapshot(checkout), home: snapshot(home) };
        const run = spawnSync(path.join(checkout, 'tools/agent-status'), [], {
            cwd: checkout,
            env: { ...env, PATH: `${bin}${path.delimiter}${process.env.PATH}` },
            encoding: 'utf8',
            timeout: 60_000,
        });
        assert.equal(run.error, undefined, state);
        assert.equal(run.status, 0, `${state}: ${run.stderr}`);
        const ran = fs.existsSync(calls) ? fs.readFileSync(calls, 'utf8').split('\n').filter(Boolean) : [];
        assert.deepEqual(forbidden(ran), [], `${state}: starts nothing, reaches no network, runs no Mago file`);
        assert.deepEqual({ checkout: snapshot(checkout), home: snapshot(home) }, before, `${state}: writes nothing`);

        const out = run.stdout;
        outputs[state] = out;
        const lines = out.split('\n').filter((line) => line.trim());
        for (const [what, expected] of [
            ['the checkout path', fs.realpathSync(checkout)],
            ['the branch', 'test/agent-status-smoke'],
            ['the identity', 'Test Person <person@example.test>'],
            ['the stale compile', 'demo/public/assets'],
            ['the test host dependencies', 'demo/vendor'],
            ...PORTS.map((port) => [`the port ${port}`, port]),
        ]) {
            assert.ok(out.includes(expected), `${state}: prints ${what}: ${expected}\n${out}`);
        }
        for (const [what, pattern] of [
            ['whether it is a linked worktree', /worktree/i],
            ['whether the commit hook is installed', /commit-msg|commit hook/i],
            ['whether Docker answers', /docker/i],
            ['the Mago image', /mago/i],
            ['the Serena image', /serena/i],
        ]) {
            assert.match(out, pattern, `${state}: prints ${what}`);
        }
        assert.match(lines.at(-1) ?? '', /maintainer/i, `${state}: ends with what to ask the maintainer for`);
        assert.match(lines.at(-1) ?? '', /serena/i, `${state}: ends with what to ask the maintainer for`);
    }
    assert.notEqual(outputs.down, outputs.empty, 'reports whether Docker answers');
    assert.notEqual(outputs.empty, outputs.ready, 'reports whether the Mago and Serena images are prepared');
});
