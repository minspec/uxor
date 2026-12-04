import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../../../', import.meta.url));
const installer = join(root, 'fasttrack/install.sh');

function scratch(t) {
    const dir = mkdtempSync(join(tmpdir(), 'fasttrack-evidence-'));
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    return dir;
}

test('A failed installation reports its primary failure and the failed cleanup step independently', t => {
    const dir = scratch(t);
    // Run the real EXIT handler. The injected stop failure writes its receipt
    // separately, so the receipt cannot satisfy the user-visible diagnostic.
    const script = `
        source <(sed '/^main "\\$@"/,$d' "$1")
        work=$(mktemp -d "$2/work.XXXXXX")
        project=$2/app
        reserved=1 started=1 signal='' template=website suffix=fixture
        distribution_url=https://example.invalid
        HTTP_PORT=8080 HTTPS_PORT=8443 HTTP3_PORT=8443
        operation='installing the website template'
        compose() {
            if [[ $1 == stop ]]; then echo stop > "$project-stop-receipt"; return 73; fi
            return 0
        }
        trap finish EXIT
        exit 41
    `;
    const result = spawnSync('bash', ['-c', script, 'fixture', installer, dir], { encoding: 'utf8' });
    assert.ifError(result.error);
    assert.equal(readFileSync(join(dir, 'app-stop-receipt'), 'utf8').trim(), 'stop');
    assert.equal(result.status, 41, 'The launcher must return the original failure despite a cleanup error');
    const report = result.stdout + result.stderr;
    assert.match(report, /failed[^\n]*installing the website template/i);
    assert.match(report, /(?:stop[^\n]*\b73\b|\b73\b[^\n]*stop)/i, 'The cleanup report must identify the failed stop and its status');
    assert.match(report, /(?:installing the website template[^\n]*\b41\b|\b41\b[^\n]*installing the website template)/i,
        'The primary report must identify the stage and its own exit status');
});
