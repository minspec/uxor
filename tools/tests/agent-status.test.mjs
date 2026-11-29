// The smoke test of tools/agent-status, the read-only status an agent runs first. In a scratch checkout of its own,
// with Docker not answering: it exits 0, changes no file in the checkout or the home directory, reaches no network,
// and prints, for this checkout, its path and branch and whether it is a linked worktree; the Git identity commits
// will carry; whether the commit hook is installed; whether Docker answers and the Mago and Serena images are
// prepared; whether the test host's dependencies are installed; whether a stale demo/public/assets compile is there;
// which of the ports are taken; and, last, what to ask the maintainer for when the session has no Serena tools.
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

function stub(bin, name, status) {
    const file = path.join(bin, name);
    fs.writeFileSync(file, `#!/bin/sh\nprintf '%s %s\\n' ${name} "$*" >> "$AGENT_STATUS_TEST_CALLS"\nexit ${status}\n`);
    fs.chmodSync(file, 0o755);
}

test('tools/agent-status reports on a checkout without changing it or reaching the network', (t) => {
    assert.ok(fs.existsSync(script), 'tools/agent-status exists');
    const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'agent-status-'));
    t.after(() => fs.rmSync(scratch, { recursive: true, force: true }));
    const [checkout, home, bin] = ['checkout', 'home', 'bin'].map((name) => path.join(scratch, name));
    const calls = path.join(scratch, 'calls.log');
    for (const dir of [checkout, home, bin]) {
        fs.mkdirSync(dir);
    }

    // The scratch checkout: the script, committed, on a branch of its own, with its own identity
    const realGit = spawnSync('sh', ['-c', 'command -v git'], { encoding: 'utf8' }).stdout.trim();
    const clean = Object.fromEntries(Object.entries(process.env).filter(([name]) => !name.startsWith('GIT_') && !PORTS.includes(name)));
    const env = { ...clean, HOME: home, GIT_CONFIG_NOSYSTEM: '1', GIT_CONFIG_GLOBAL: path.join(home, '.gitconfig') };
    const git = (...args) => {
        const run = spawnSync(realGit, args, { cwd: checkout, env, encoding: 'utf8' });
        assert.equal(run.status, 0, run.stderr);
    };
    git('init', '--quiet', '--initial-branch=test/agent-status-smoke');
    git('config', 'user.name', 'Test Person');
    git('config', 'user.email', 'person@example.test');
    git('config', 'commit.gpgsign', 'false');
    fs.mkdirSync(path.join(checkout, 'tools'));
    fs.copyFileSync(script, path.join(checkout, 'tools/agent-status'));
    fs.chmodSync(path.join(checkout, 'tools/agent-status'), 0o755);
    const past = new Date('2001-01-01T00:00:00Z'); // older than the index, so a status check need not refresh it
    fs.utimesSync(path.join(checkout, 'tools/agent-status'), past, past);
    git('add', '--all');
    git('commit', '--quiet', '--message', 'test: a scratch checkout');

    // Docker does not answer; the network commands only record that they ran; git records and runs
    stub(bin, 'docker', 1);
    for (const name of ['curl', 'wget']) {
        stub(bin, name, 7);
    }
    for (const name of ['gh', 'ssh']) {
        stub(bin, name, 1);
    }
    fs.writeFileSync(path.join(bin, 'git'), `#!/bin/sh\nprintf 'git %s\\n' "$*" >> "$AGENT_STATUS_TEST_CALLS"\nexec '${realGit}' "$@"\n`);
    fs.chmodSync(path.join(bin, 'git'), 0o755);

    const before = { checkout: snapshot(checkout), home: snapshot(home) };
    const run = spawnSync(path.join(checkout, 'tools/agent-status'), [], {
        cwd: checkout,
        env: { ...env, PATH: `${bin}${path.delimiter}${process.env.PATH}`, AGENT_STATUS_TEST_CALLS: calls },
        encoding: 'utf8',
        timeout: 60_000,
    });
    assert.equal(run.error, undefined);
    assert.equal(run.status, 0, run.stderr);

    const ran = fs.existsSync(calls) ? fs.readFileSync(calls, 'utf8').split('\n').filter(Boolean) : [];
    const network = ran.filter((line) => /^(?:gh|ssh) /.test(line)
        || (/^(?:curl|wget) /.test(line) && /\b[a-z][a-z0-9+.-]*:\/\/(?!(?:localhost|127\.0\.0\.1|\[::1\])[:/])/i.test(line))
        || (/^git /.test(line) && /(?:^|\s)(?:fetch|pull|push|clone|ls-remote)(?:\s|$)/.test(line))
        || (/^docker /.test(line) && (/(?:^|\s)(?:pull|push|login|search|build|buildx|manifest)(?:\s|$)/.test(line)
            || (/(?:^|\s)(?:run|create)(?:\s|$)/.test(line) && !/--pull[= ]never/.test(line)))));
    assert.deepEqual(network, [], 'reaches no network');
    assert.deepEqual({ checkout: snapshot(checkout), home: snapshot(home) }, before, 'writes nothing');

    const out = run.stdout;
    const lines = out.split('\n').filter((line) => line.trim());
    for (const [what, expected] of [
        ['the checkout path', fs.realpathSync(checkout)],
        ['the branch', 'test/agent-status-smoke'],
        ['the identity', 'Test Person <person@example.test>'],
        ['the stale compile', 'demo/public/assets'],
        ['the test host dependencies', 'demo/vendor'],
        ...PORTS.map((port) => [`the port ${port}`, port]),
    ]) {
        assert.ok(out.includes(expected), `prints ${what}: ${expected}\n${out}`);
    }
    for (const [what, pattern] of [
        ['whether it is a linked worktree', /worktree/i],
        ['whether the commit hook is installed', /commit-msg|commit hook/i],
        ['whether Docker answers', /docker/i],
        ['the Mago image', /mago/i],
        ['the Serena image', /serena/i],
    ]) {
        assert.match(out, pattern, `prints ${what}`);
    }
    assert.match(lines.at(-1) ?? '', /maintainer/i, 'ends with what to ask the maintainer for');
    assert.match(lines.at(-1) ?? '', /serena/i, 'ends with what to ask the maintainer for');
});
