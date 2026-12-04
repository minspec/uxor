import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';

test('Final test teardown removes the owned var volume and preserves the borrowed volume and sentinel', t => {
    const image = process.env.FASTTRACK_TEST_PHP_IMAGE;
    assert.ok(image, 'Set FASTTRACK_TEST_PHP_IMAGE to an existing local Linux PHP image with sh, stat, find and chown');
    const docker = (...args) => execFileSync('docker', args, { encoding: 'utf8', timeout: 60_000 }).trim();
    const inspectVolume = name => docker('volume', 'inspect', '--format', '{{.Name}} {{.CreatedAt}}', name);
    const volumeExists = name => docker('volume', 'ls', '--format', '{{.Name}}', '--filter', 'name=' + name)
        .split('\n').includes(name);
    docker('image', 'inspect', '--format', '{{.Id}}', image);

    const dir = mkdtempSync(join(tmpdir(), 'fasttrack-volumes-'));
    const borrowed = 'ft-borrowed-' + randomUUID();
    const marker = randomUUID();
    const receipt = join(dir, 'mounted-volumes');
    let createdBorrowed = false;
    t.after(() => {
        // Dispose only objects previously identified through this worker's live php mount record.
        if (existsSync(receipt)) {
            const [id, project, owned, , recovery] = readFileSync(receipt, 'utf8').trim().split(' ');
            if (/^[a-f0-9]{64}$/.test(id) && /^fasttrack-[a-z0-9]+$/.test(project)) {
                spawnSync('docker', ['rm', '-fv', id]);
                for (const name of [owned, recovery]) {
                    if (name && name !== borrowed && (/^[a-f0-9]{64}$/.test(name) || name.startsWith(project + '_'))
                        && volumeExists(name)) docker('volume', 'rm', name);
                }
            }
        }
        if (createdBorrowed && volumeExists(borrowed)) docker('volume', 'rm', borrowed);
        rmSync(dir, { recursive: true, force: true });
    });
    assert.equal(docker('volume', 'create', borrowed), borrowed);
    createdBorrowed = true;
    const before = inspectVolume(borrowed);
    function control(readOnly, ...args) {
        assert.equal(inspectVolume(borrowed), before);
        return docker('run', '--rm', '--pull=never', '--network=none', '--entrypoint', 'sh',
            '--mount', 'type=volume,source=' + borrowed + ',target=/control' + (readOnly ? ',readonly' : ''), image, '-ec', ...args);
    }
    control(false, 'printf %s "$1" >/control/sentinel', 'sh', marker);

    const files = join(dir, 'upstream');
    mkdirSync(files);
    writeFileSync(join(files, 'compose.yaml'), `# Upstream fixture
services:
  php:
    image: ${JSON.stringify(image)}
    pull_policy: never
    entrypoint: ["sh", "-c", "exec sleep 600"]
    volumes:
      - caddy_data:/data
      - borrowed:/control:ro
volumes:
  caddy_data:
  borrowed:
    external: true
    name: ${borrowed}
`);
    // Match the pinned upstream: the development override introduces /app/var.
    writeFileSync(join(files, 'compose.override.yaml'), `services:
  php:
    volumes:
      - ./:/app
      - /app/var
`);
    const installer = fileURLToPath(new URL('../../../fasttrack/install.sh', import.meta.url));
    const wrapper = join(dir, 'install.sh');
    // Match the real curl | bash entry. A file-backed driver with closed stdin
    // keeps child tools from consuming the Bash pipe that carries the observer.
    writeFileSync(wrapper, 'exec bash "$CONTROL_DIR/drive.sh" "$@" </dev/null\n');
    writeFileSync(join(dir, 'drive.sh'), `
        source <(sed '/^main "\\$@"/,$d' "$PR_LAUNCHER")
        fixture=$CONTROL_DIR
        revision=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
        fetch() { tar -czf "$2" -C "$fixture" upstream; }
        php_exec() {
            if [[ $1 == composer ]]; then
                local cid
                cid=$(compose ps -q php)
                docker inspect --format '{{.Id}} {{index .Config.Labels "com.docker.compose.project"}} {{range .Mounts}}{{if eq .Destination "/app/var"}}{{.Name}}{{end}}{{end}} {{range .Mounts}}{{if eq .Destination "/control"}}{{.Name}}{{end}}{{end}} {{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}' "$cid" > "$fixture/mounted-volumes"
                echo mounted > "$fixture/phase"
                return 41
            fi
            compose exec -T php "$@"
        }
        echo starting > "$fixture/phase"
        set +e
        (set -e; main "$@" </dev/null)
        status=$?
        set -e
        printf '%s' "$status" > "$fixture/primary-status"
        echo observing > "$fixture/phase"
        read -r cid project_name var_name foreign data_name < "$fixture/mounted-volumes"
        # Inspect an existing volume before mounting it. Docker run can create a missing volume.
        docker volume inspect --format '{{.Name}} {{.CreatedAt}}' "$FOREIGN_VOLUME" > "$fixture/foreign-after-install"
        docker run --rm --pull=never --network=none --entrypoint sh \
            --mount "type=volume,source=$FOREIGN_VOLUME,target=/control,readonly" "$FASTTRACK_TEST_PHP_IMAGE" \
            -ec 'cat /control/sentinel' > "$fixture/sentinel-after-install"
        docker volume inspect --format '{{index .Labels "com.docker.compose.project"}}' "$data_name" > "$fixture/data-owner-after-install"
        echo observed > "$fixture/phase"
        exit "$status"
    `);
    const root = fileURLToPath(new URL('../../../', import.meta.url));
    const cli = createRequire(import.meta.url).resolve('@playwright/test/cli');
    const result = spawnSync(process.execPath, [cli, 'test', '-c', 'tools/tests/fasttrack/playwright.config.mjs',
        '--project=fasttrack-blank', '-g', 'Mate finds', '--workers=1', '--reporter=line', '--output', join(dir, 'browser')], {
        cwd: root, encoding: 'utf8', timeout: 120_000, env: { ...process.env,
            UXOR_FASTTRACK_TEST_URL: pathToFileURL(wrapper).href, PR_LAUNCHER: installer, CONTROL_DIR: dir,
            FOREIGN_VOLUME: borrowed },
    });
    assert.ifError(result.error);
    const read = name => readFileSync(join(dir, name), 'utf8').trim();
    const phase = existsSync(join(dir, 'phase')) ? read('phase') : 'none';
    const status = existsSync(join(dir, 'primary-status')) ? read('primary-status') : '';
    assert.equal(result.status, 1, 'The real Playwright worker must observe the injected installer failure');
    assert.match(phase, /^(starting|mounted|observing|observed|none)$/);
    assert.ok(status === '41', `Installer must return 41 (phase ${phase}, exit ${/^\d+$/.test(status) ? status : 'unrecorded'})`);
    assert.equal(phase, 'observed', 'Recovery storage and the borrowed control must survive the installer failure');
    const [container, project, owned, reused, recovery] = read('mounted-volumes').split(' ');
    assert.match(container, /^[a-f0-9]{64}$/);
    assert.match(project, /^fasttrack-[a-z0-9]+$/);
    assert.ok(owned && recovery && new Set([owned, recovery, borrowed]).size === 3, 'All three mounts must be distinct');
    assert.equal(reused, borrowed);
    assert.equal(read('data-owner-after-install'), project, 'The failed project must keep its own recovery data volume');
    assert.equal(read('foreign-after-install'), before);
    assert.ok(read('sentinel-after-install') === marker, 'Borrowed sentinel changed during launcher cleanup');
    assert.ok(control(true, 'cat /control/sentinel') === marker, 'Borrowed sentinel changed during final fixture cleanup');
    assert.equal(volumeExists(recovery), false, 'The real fixture must finish its explicit final volumes teardown');
    assert.equal(volumeExists(owned), false, 'The owned /app/var volume remains after the actual Playwright fixture teardown');
});
