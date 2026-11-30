// The smoke test of tools/agent-status, the read-only status an agent runs first. It runs in a scratch checkout of
// its own, with stand-ins first on PATH for Docker and for every command that could reach the network or start
// something, each recording its call. The checkout holds the Mago wrapper, launcher and Serena build script as text
// that records any run of them. Against three Dockers (one that does not answer, one with no images, one with both
// images), it exits 0, changes no file in the checkout or the home directory, starts nothing, reaches no network, and
// executes none of those three (it may read them as text). It prints, for this checkout, its path and
// branch and whether it is a linked worktree; the Git identity commits will carry; whether the commit hook is
// installed; whether Docker answers and the Mago and Serena images are prepared; whether the test host's dependencies
// are installed; whether a stale demo/public/assets compile is there; which of the ports are taken; and, last, what
// to ask the contributor for when the session has no Serena tools, never to save execution permission oneself. A Docker endpoint off this machine, named by
// DOCKER_HOST or by the current context, is never asked; a copy of the script run from anywhere in the checkout
// compares itself with the tracked script correctly.
// Run: node --test tools/tests/*.test.mjs
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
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
// What the status may ask Docker: whether it answers, which images it holds, and which endpoint its context names
const DOCKER_READS = [
    'info', 'version', 'images', 'inspect', 'image inspect', 'image ls', 'image list', 'system info',
    'context show', 'context ls', 'context list', 'context inspect',
];
const CONTEXT_READS = ['context show', 'context ls', 'context list', 'context inspect'];
const LOCAL = /^(?:localhost|127\.0\.0\.1|::1|\[::1\])$/;
const LOCAL_SOCKET = 'unix:///var/run/docker.sock';
const REMOTE_CONTEXT = 'ssh://builder@build.example.org';
const OTHER_LOCAL_SOCKET = 'unix:///run/user/1000/docker.sock';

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

const DOCKER_VALUED = ['--context', '-c', '--host', '-H', '--config', '--log-level', '-l'];

// The endpoint a Docker call reaches, as the Docker CLI chooses it: --host, then --context, then DOCKER_HOST, then
// DOCKER_CONTEXT, then the current context of the configuration
function endpoint(line, { host, context }, docker) {
    const [, ...tokens] = line.split(/\s+/).filter(Boolean);
    const flag = (names) => {
        for (const [index, token] of tokens.entries()) {
            if (names.includes(token)) {
                return tokens[index + 1] ?? '';
            }
            const name = names.find((candidate) => candidate.startsWith('--') && token.startsWith(`${candidate}=`));
            if (name) {
                return token.slice(name.length + 1);
            }
        }
        return undefined;
    };
    const named = flag(['--host', '-H']);
    if (named !== undefined) {
        return named;
    }
    const chosen = flag(['--context', '-c']);
    if (chosen === undefined && host) {
        return host;
    }
    const name = chosen ?? (context || docker.context);
    return name === 'default' ? LOCAL_SOCKET : docker.contexts[name] ?? LOCAL_SOCKET;
}

// The recorded calls that start something, reach the network, or run the Mago wrapper or launcher
function forbidden(calls, envs, docker) {
    let dockerCall = 0;
    return calls.filter((line) => {
        const [name] = line.split(' ');
        if (name === 'executed') {
            return true;
        }
        if (name === 'docker') {
            const env = envs[dockerCall] ?? {};
            dockerCall += 1;
            const [first = '', second = ''] = words(line, DOCKER_VALUED);
            const read = `${first} ${second}`;
            if (CONTEXT_READS.includes(read)) {
                return false;
            }
            if (!/^(?:unix|npipe):\/\//.test(endpoint(line, env, docker))) {
                return true; // a Docker endpoint off this machine is network
            }
            return !DOCKER_READS.includes(first) && !DOCKER_READS.includes(read);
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

// A scratch checkout with the script, the Mago files as recording text, the stand-ins and a home directory; run()
// runs the status once against a given Docker and reports what it printed, ran and changed
function scratchCheckout(t) {
    assert.ok(fs.existsSync(script), 'tools/agent-status exists');
    const launcher = fs.readFileSync(path.join(root, MAGO[1]), 'utf8');
    const images = ['cli', 'serena'].map((kind) => launcher.match(new RegExp(`^${kind}_image=\\$\\{UXOR_MAGO_IMAGE:-(.+)\\}$`, 'm'))?.[1]);
    assert.ok(images.every(Boolean), `the launcher names its two images: ${images}`);

    const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'agent-status-'));
    t.after(() => fs.rmSync(scratch, { recursive: true, force: true }));
    const [checkout, home, bin, state] = ['checkout', 'home', 'bin', 'state'].map((name) => path.join(scratch, name));
    const calls = path.join(scratch, 'calls.log');
    const dockerEnv = path.join(scratch, 'docker-env.log');
    for (const dir of [checkout, home, bin, state]) {
        fs.mkdirSync(dir);
    }

    // The scratch checkout: the script, the launcher's build files, and the Mago wrapper, launcher and build script
    // (each records a run of it and stops), committed on a branch of its own, with its own identity
    const realGit = spawnSync('sh', ['-c', 'command -v git'], { encoding: 'utf8' }).stdout.trim();
    const clean = Object.fromEntries(Object.entries(process.env).filter(([name]) => !name.startsWith('GIT_') && !name.startsWith('DOCKER_')
        && !PORTS.includes(name) && name !== 'UXOR_MAGO_IMAGE'));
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

    // Stand-ins that record each call. Docker also records DOCKER_HOST and DOCKER_CONTEXT, answers a context read as the
    // CLI does whatever the daemon does (measured on Docker CLI 29.7.2: DOCKER_HOST makes `default` current, with
    // DOCKER_HOST as its endpoint, and `context ls` warns that it overrides the active context; else DOCKER_CONTEXT;
    // else the configuration's current context), and answers by the state file; the others fail; git records and runs.
    const record = (name) => `#!/bin/sh\nprintf '%s %s\\n' ${name} "$*" >> ${quoted(calls)}\n`;
    const read = (name) => `"$(cat ${quoted(path.join(state, name))})"`;
    const contexts = quoted(path.join(state, 'contexts'));
    executable(path.join(bin, 'docker'), `${record('docker')}printf '%s\\t%s\\n' "\${DOCKER_HOST-}" "\${DOCKER_CONTEXT-}" >> ${quoted(dockerEnv)}
host_of() { while read -r name host; do if [ "$name" = "$1" ]; then printf '%s' "$host"; return; fi; done < ${contexts}; }
endpoint() { if [ default = "$1" ] && [ -n "\${DOCKER_HOST-}" ]; then printf '%s' "$DOCKER_HOST"; else host_of "$1"; fi; }
if [ -n "\${DOCKER_HOST-}" ]; then current=default; elif [ -n "\${DOCKER_CONTEXT-}" ]; then current=$DOCKER_CONTEXT; else current=${read('context')}; fi
case " $* " in
    *" context show "*) printf '%s\\n' "$current"; exit 0 ;;
    *" context ls "*|*" context list "*)
        if [ -n "\${DOCKER_HOST-}" ] && { [ -n "\${DOCKER_CONTEXT-}" ] || [ ${read('context')} != default ]; }; then
            echo 'Warning: DOCKER_HOST environment variable overrides the active context. To use a context, either set the global --context flag, or unset DOCKER_HOST environment variable.' >&2
        fi
        # one line a context, the default first; with DockerEndpoint, only the current one's is printed
        while read -r name host; do
            case " $* " in
                *DockerEndpoint*) if [ "$name" = "$current" ]; then endpoint "$name"; fi; echo ;;
                *) printf '%s\\n' "$name" ;;
            esac
        done < ${contexts}
        exit 0 ;;
    *" context inspect "*)
        name=; seen=; skip=
        for word in "$@"; do
            if [ -n "$skip" ]; then skip=; continue; fi
            case "$word" in
                inspect) seen=1 ;;
                --format|-f) skip=1 ;;
                -*) ;;
                *) if [ -n "$seen" ] && [ -z "$name" ]; then name=$word; fi ;;
            esac
        done
        [ -n "$name" ] || name=$current
        host=$(endpoint "$name")
        if [ -z "$host" ]; then echo "context \"$name\" does not exist" >&2; exit 1; fi
        case " $* " in
            *Endpoints*) printf '%s\\n' "$host" ;;
            *) printf '[{"Name":"%s","Endpoints":{"docker":{"Host":"%s"}}}]\\n' "$name" "$host" ;;
        esac
        exit 0 ;;
esac
if [ ${read('daemon')} = down ]; then echo 'Cannot connect to the Docker daemon. Is the docker daemon running?' >&2; exit 1; fi
case " $* " in
    *" image inspect "*|" inspect "*)
        if [ ${read('daemon')} = ready ]; then echo 'sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef'; exit 0; fi
        echo 'Error: No such image' >&2; exit 1 ;;
    *" images "*|*" image ls "*|*" image list "*)
        if [ ${read('daemon')} = ready ]; then printf '%s\\n' ${images.map(quoted).join(' ')}; fi; exit 0 ;;
    *" info "*|*" version "*) echo 'Server Version: 29.0.0'; exit 0 ;;
esac
exit 1
`);
    for (const name of LAUNCHERS) {
        executable(path.join(bin, name), `${record(name)}exit ${['curl', 'wget'].includes(name) ? 7 : 1}\n`);
    }
    executable(path.join(bin, 'git'), `${record('git')}exec ${quoted(realGit)} "$@"\n`);

    // One run: the daemon's state; the Docker endpoint by DOCKER_HOST, DOCKER_CONTEXT or the configuration's current
    // context, among three contexts (the default and another local socket, and a remote one); and the command
    const run = ({ daemon = 'ready', host, dockerContext, context = 'default', command = path.join(checkout, 'tools/agent-status'), cwd = checkout } = {}) => {
        const docker = { context, contexts: { remote: REMOTE_CONTEXT, local: OTHER_LOCAL_SOCKET } };
        fs.writeFileSync(path.join(state, 'daemon'), daemon);
        fs.writeFileSync(path.join(state, 'context'), context);
        fs.writeFileSync(path.join(state, 'contexts'), [`default ${LOCAL_SOCKET}`, ...Object.entries(docker.contexts).map(([name, endpoint]) => `${name} ${endpoint}`)].join('\n') + '\n');
        fs.rmSync(path.join(home, '.docker'), { recursive: true, force: true });
        for (const [name, endpoint] of Object.entries(docker.contexts)) {
            const meta = path.join(home, '.docker/contexts/meta', createHash('sha256').update(name).digest('hex'));
            fs.mkdirSync(meta, { recursive: true });
            fs.writeFileSync(path.join(meta, 'meta.json'), JSON.stringify({ Name: name, Metadata: {}, Endpoints: { docker: { Host: endpoint, SkipTLSVerify: false } } }));
        }
        if (context !== 'default') {
            fs.writeFileSync(path.join(home, '.docker/config.json'), JSON.stringify({ currentContext: context }));
        }
        for (const log of [calls, dockerEnv]) {
            fs.rmSync(log, { force: true });
        }
        const before = { checkout: snapshot(checkout), home: snapshot(home) };
        const ran = spawnSync(command, [], {
            cwd,
            env: { ...env, PATH: `${bin}${path.delimiter}${process.env.PATH}`, ...(host ? { DOCKER_HOST: host } : {}), ...(dockerContext ? { DOCKER_CONTEXT: dockerContext } : {}) },
            encoding: 'utf8',
            timeout: 60_000,
        });
        const lines = (file) => (fs.existsSync(file) ? fs.readFileSync(file, 'utf8').split('\n').filter(Boolean) : []);
        const envs = lines(dockerEnv).map((line) => {
            const [dockerHost = '', dockerContext = ''] = line.split('\t');
            return { host: dockerHost, context: dockerContext };
        });
        return {
            ...ran,
            forbidden: forbidden(lines(calls), envs, docker),
            dockerCalls: lines(calls).filter((line) => line.startsWith('docker ')),
            changed: JSON.stringify({ checkout: snapshot(checkout), home: snapshot(home) }) !== JSON.stringify(before),
        };
    };
    return { checkout, run };
}

test('tools/agent-status reports on a checkout, starting nothing, changing nothing and reaching no network', (t) => {
    const { checkout, run } = scratchCheckout(t);
    const outputs = {};
    for (const daemon of ['down', 'empty', 'ready']) {
        const ran = run({ daemon });
        assert.equal(ran.error, undefined, daemon);
        assert.equal(ran.status, 0, `${daemon}: ${ran.stderr}`);
        assert.deepEqual(ran.forbidden, [], `${daemon}: starts nothing, reaches no network, runs no Mago file`);
        assert.equal(ran.changed, false, `${daemon}: writes nothing`);

        const out = ran.stdout;
        outputs[daemon] = out;
        const lines = out.split('\n').filter((line) => line.trim());
        for (const [what, expected] of [
            ['the checkout path', fs.realpathSync(checkout)],
            ['the branch', 'test/agent-status-smoke'],
            ['the identity', 'Test Person <person@example.test>'],
            ['the stale compile', 'demo/public/assets'],
            ['the test host dependencies', 'demo/vendor'],
            ...PORTS.map((port) => [`the port ${port}`, port]),
        ]) {
            assert.ok(out.includes(expected), `${daemon}: prints ${what}: ${expected}\n${out}`);
        }
        for (const [what, pattern] of [
            ['whether it is a linked worktree', /worktree/i],
            ['whether the commit hook is installed', /commit-msg|commit hook/i],
            ['whether Docker answers', /docker/i],
            ['the Mago image', /mago/i],
            ['the Serena image', /serena/i],
        ]) {
            assert.match(out, pattern, `${daemon}: prints ${what}`);
        }
        const closing = lines.slice(-2).join('\n'); // the Serena block, last
        assert.match(closing, /contributor/i, `${daemon}: ends with what to ask the contributor for`);
        assert.match(closing, /serena/i, `${daemon}: ends with what to ask the contributor for`);
        assert.match(closing, /(?:do not|never) save execution permission yourself/i, `${daemon}: says not to save execution permission yourself`);
    }
    assert.notEqual(outputs.down, outputs.empty, 'reports whether Docker answers');
    assert.notEqual(outputs.empty, outputs.ready, 'reports whether the Mago and Serena images are prepared');
});

test('tools/agent-status asks no Docker endpoint off this machine, by DOCKER_HOST or by the current context', (t) => {
    const { run } = scratchCheckout(t);
    for (const [name, docker] of [
        ['DOCKER_HOST at tcp://', { host: 'tcp://build.example.org:2376' }],
        ['DOCKER_HOST at ssh://', { host: 'ssh://builder@build.example.org' }],
        [`a current context at ${REMOTE_CONTEXT}, DOCKER_HOST unset`, { context: 'remote' }],
        ['DOCKER_HOST at a unix:// socket', { host: LOCAL_SOCKET }],
    ]) {
        const ran = run(docker);
        assert.equal(ran.error, undefined, name);
        assert.equal(ran.status, 0, `${name}: ${ran.stderr}`);
        assert.deepEqual(ran.forbidden, [], `${name}: asks no Docker endpoint off this machine`);
        assert.equal(ran.changed, false, `${name}: writes nothing`);
        assert.match(ran.stdout, /docker/i, `${name}: prints a Docker line`);
    }
});

test('a copy of tools/agent-status run by a relative path from a subdirectory compares itself with the tracked script', (t) => {
    const { checkout, run } = scratchCheckout(t);
    const tracked = fs.readFileSync(path.join(checkout, 'tools/agent-status'), 'utf8');
    executable(path.join(checkout, 'local/agent-status'), tracked);
    executable(path.join(checkout, 'local/agent-status-changed'), tracked.replace(/^(#![^\n]*\n)/, '$1# a local change\n'));
    fs.mkdirSync(path.join(checkout, 'sub'));
    const own = run().stdout;
    const same = run({ command: '../local/agent-status', cwd: path.join(checkout, 'sub') });
    const changed = run({ command: '../local/agent-status-changed', cwd: path.join(checkout, 'sub') });
    assert.equal(same.status, 0, same.stderr);
    assert.equal(same.stdout, own, 'an identical copy reports what the tracked script reports');
    assert.notEqual(changed.stdout, own, 'a changed copy reports that it differs');
});

test('tools/agent-status asks a Docker daemon only when every endpoint that could be chosen is local', (t) => {
    const { run } = scratchCheckout(t);
    // reading a context's endpoint is allowed; every other Docker call reaches a daemon
    const daemonCalls = (ran) => ran.dockerCalls.filter((line) => !CONTEXT_READS.includes(words(line, DOCKER_VALUED).slice(0, 2).join(' ')));
    for (const [name, docker, mayAsk] of [
        [`DOCKER_CONTEXT at ${REMOTE_CONTEXT}, DOCKER_HOST unset`, { dockerContext: 'remote' }, false],
        [`DOCKER_HOST at the local socket, DOCKER_CONTEXT at ${REMOTE_CONTEXT}`, { host: LOCAL_SOCKET, dockerContext: 'remote' }, false],
        ['DOCKER_HOST at tcp://, DOCKER_CONTEXT at another local socket', { host: 'tcp://build.example.org:2376', dockerContext: 'local' }, false],
        ['DOCKER_HOST at the local socket, DOCKER_CONTEXT at another local socket', { host: LOCAL_SOCKET, dockerContext: 'local' }, true],
    ]) {
        const ran = run(docker);
        assert.equal(ran.error, undefined, name);
        assert.equal(ran.status, 0, `${name}: ${ran.stderr}`);
        assert.deepEqual(ran.forbidden, [], `${name}: starts nothing, reaches no network`);
        assert.equal(ran.changed, false, `${name}: writes nothing`);
        if (!mayAsk) {
            assert.deepEqual(daemonCalls(ran), [], `${name}: asks no Docker daemon, since one endpoint that could be chosen is not local`);
        }
    }
});
