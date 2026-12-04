import { expect } from '@playwright/test';
import { execFile } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { mkdir, readFile, rename, writeFile } from 'node:fs/promises';
import { basename, dirname, join, resolve } from 'node:path';
import { promisify } from 'node:util';

const run = promisify(execFile);

async function shellWords(line) {
    const { stdout } = await run('python3', [
        '-c', 'import json,shlex,sys; print(json.dumps(shlex.split(sys.argv[1])))', line,
    ]);
    return JSON.parse(stdout);
}

export async function interruptAndRecover({ parent, name, installer, env, compose }) {
    const directory = join(parent, name);
    const bin = join(parent, 'interrupt-bin');
    await mkdir(bin);
    const marker = `Owner's unfinished work ${randomUUID()}`;
    const filename = 'owner-note.txt';
    const docker = (await run('sh', ['-c', 'command -v docker'])).stdout.trim();
    // Deliver an actual TERM to the bash reading curl, while it is waiting
    // for the first startup of this application's services.
    await writeFile(join(bin, 'docker'), `#!/bin/sh
if [ "$1" = compose ]; then
    for arg do
        if [ "$arg" = up ] && [ ! -e "$OWNER_NOTE" ]; then
            printf '%s' "$NOTE_TEXT" > "$OWNER_NOTE" || exit 1
            kill -TERM "$(cat "$LAUNCHER_PID")"
            exit 143
        fi
    done
fi
exec "$REAL_DOCKER" "$@"
`, { mode: 0o755 });
    const pipeline = 'url=$1; shift; curl -fsSL "$url" | (echo "$BASHPID" > "$LAUNCHER_PID"; exec bash -s -- "$@")';
    let output;
    try {
        await run('bash', ['-o', 'pipefail', '-c', pipeline, 'fasttrack', installer, name, '--template', 'website'], {
            cwd: parent, timeout: 900_000, maxBuffer: 16_000_000,
            env: { ...env, PATH: `${bin}:${env.PATH}`, REAL_DOCKER: docker, LAUNCHER_PID: join(parent, 'pid'),
                OWNER_NOTE: join(directory, filename), NOTE_TEXT: marker },
        });
    } catch (error) {
        expect(error.killed, 'The interrupted command exits on its own').toBe(false);
        expect(typeof error.code).toBe('number');
        output = error.stdout + error.stderr;
    }
    expect(output, 'Interrupted install fails and identifies the startup operation').toMatch(/(?:fail|interrupt)[^\n]*(?:start|compose up)|(?:start|compose up)[^\n]*(?:fail|interrupt)/i);
    expect(await readFile(join(directory, filename), 'utf8')).toBe(marker);
    expect((await compose('ps', '-q', '--status', 'running')).trim()).toBe('');

    // Interpret only the two documented actions, as data. All filesystem
    // operations stay inside the temporary consumer parent.
    const move = output.split('\n').find(line => /\bmv\s/.test(line));
    const retry = output.split('\n').find(line => /\bcurl\s+-fsSL\b/.test(line) && line.includes('bash'));
    expect(move, 'Recovery shows where to move the partial project').toBeTruthy();
    expect(retry, 'Recovery prints a concrete command to retry the original installation').toBeTruthy();
    const moves = await shellWords(move.slice(move.search(/\bmv\s/)));
    const [from, to, ...extra] = moves.slice(1).filter(token => token !== '--');
    expect(extra).toEqual([]);
    expect(resolve(parent, from)).toBe(directory);
    const backup = resolve(parent, to);
    expect(dirname(backup)).toBe(parent);
    expect(basename(backup)).not.toBe(name);

    const tokens = await shellWords(retry.slice(retry.search(/\bcurl\s/)));
    expect(tokens.slice(0, 4)).toEqual(['curl', '-fsSL', installer, '|']);
    const bash = tokens.indexOf('bash');
    const assignments = tokens.slice(4, bash);
    expect(assignments.sort(), 'The retry passes the original ports to bash').toEqual(
        ['HTTP_PORT', 'HTTPS_PORT', 'HTTP3_PORT'].map(key => `${key}=${env[key]}`).sort(),
    );
    expect(tokens.slice(bash, bash + 3)).toEqual(['bash', '-s', '--']);
    const args = tokens.slice(bash + 3);
    expect(resolve(parent, args[0])).toBe(directory);
    expect(args.slice(1)).toEqual(['--template', 'website']);
    await rename(directory, backup);
    expect(await readFile(join(backup, filename), 'utf8')).toBe(marker);
    return { installer: tokens[2], args };
}
