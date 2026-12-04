// Replace the private Playwright JSON with the data allowed in the journey artifact.
// The journey and its exit status have already completed when this runs.
import { execFileSync } from 'node:child_process';
import { appendFileSync, lstatSync, mkdtempSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { stripVTControlCharacters } from 'node:util';

const projects = new Set(['fasttrack-blank', 'fasttrack-website', 'fasttrack-recovery']);
const statuses = new Set(['passed', 'failed', 'timedOut', 'skipped', 'interrupted']);
const websiteStages = new Set([
    'composer config (enable Symfony contrib recipes)', 'composer require (website dependencies)',
    'ux:install theme', 'ux:install button', 'importmap:require (Flowbite CSS)', 'tailwind:build',
]);
const installerStages = new Set([
    'downloading the project sources', 'creating the project directory', 'building the PHP image (docker compose build php)',
    'recording project directory ownership and permissions', 'starting the Symfony Docker project (docker compose up)',
    'installing the UXor development package', 'looking up kbd with Mate', 'installing the website template',
    'restoring project file ownership', 'restarting the PHP service', 'checking the local HTTPS URL',
    'finalizing project ownership and removing the installation marker',
]);

function requireValue(condition) {
    if (!condition) throw new Error('Unqualified diagnostic');
}

function bounded(value, maximum) {
    requireValue(Number.isSafeInteger(value) && value >= 0 && value <= maximum);
    return value;
}

function stageFrom(line) {
    const match = /^(Fast Track website setup failed at|Fast Track failed while) (.+) \(exit ([1-9]\d{0,2})\)\.$/.exec(line);
    if (!match) return null;
    const [, prefix, stage, code] = match;
    const allowed = prefix === 'Fast Track failed while' ? installerStages : websiteStages;
    if (!allowed.has(stage) || Number(code) > 255) return null;
    return { stage, exitCode: Number(code) };
}

function qualifyFailure(result) {
    const error = result.error;
    const raw = error.message;
    const lines = raw.trimEnd().replace(/^Error: /, '').split('\n');
    const stages = lines.map(stageFrom).filter(Boolean);
    // Only reconstructed values from the allowlist may reach the log, including on denial.
    for (const { stage, exitCode } of stages) console.log('Fast Track failure at %s (exit %d).', stage, exitCode);
    const command = 'Command failed: bash -o pipefail -c url=$1; shift; curl -fsSL "$url" | bash -s -- "$@" fasttrack ';
    if (lines[0].startsWith(command)) {
        requireValue(/^(?:https?:\/\/|file:\/\/\/)\S*\/install\.sh site-[a-z0-9]{6}(?: --template website)?$/.test(lines.shift().slice(command.length)));
    }
    requireValue(stages.length > 0 && lines.length === stages.length && !error.cause);

    // The JSON reporter also represents this same error in formatted form. Allow only the
    // primary message with the reporter's snippet and stack frames; reject other errors.
    const stack = error.stack ?? raw;
    const frames = stack.indexOf('\n    at ');
    const stackMessage = frames < 0 ? stack : stack.slice(0, frames);
    requireValue(stackMessage.trimEnd() === raw.trimEnd());
    const snippet = error.snippet ? '\n\n' + stripVTControlCharacters(error.snippet) : '';
    const formatted = stackMessage + snippet + (frames < 0 ? '' : stack.slice(frames));
    requireValue(result.errors.length === 1 && result.errors[0].message.trimEnd() === formatted.trimEnd());
    return stages[0];
}

function projectReport(report) {
    requireValue(Array.isArray(report.errors) && !report.errors.length);
    const tracked = execFileSync('git', ['ls-files', '--stage', '-z', '--', 'tools/tests/fasttrack/*.spec.mjs'], { encoding: 'utf8' });
    const files = new Set(tracked.split('\0').flatMap(entry => {
        const match = /^100(?:644|755) [0-9a-f]+ 0\ttools\/tests\/fasttrack\/([\w./-]+\.spec\.mjs)$/.exec(entry);
        return match ? [match[1]] : [];
    }));
    const attempts = [];
    const suites = [...report.suites];
    while (suites.length) {
        const suite = suites.pop();
        suites.push(...(suite.suites ?? []));
        for (const spec of suite.specs) {
            requireValue(files.has(spec.file));
            for (const test of spec.tests) {
                requireValue(projects.has(test.projectName));
                for (const result of test.results) {
                    requireValue(attempts.length < 10000 && statuses.has(result.status));
                    const attempt = { project: test.projectName, file: spec.file, line: bounded(spec.line, 1000000),
                        status: result.status, retry: bounded(result.retry, 100), durationMs: bounded(result.duration, 86400000) };
                    if (result.status === 'passed') {
                        requireValue(!result.error && !result.errors.length);
                        // Successful controls can deliberately exercise failing commands.
                        // Only the typed attempt metadata is exported.
                        attempts.push(attempt);
                        continue;
                    }
                    if (result.error) attempt.failure = qualifyFailure(result);
                    else requireValue(!result.errors.length && result.status === 'skipped');
                    requireValue(!result.stdout.length && !result.stderr.length && !result.attachments.some(attachment => 'body' in attachment));
                    const steps = [...(result.steps ?? [])];
                    while (steps.length) {
                        const step = steps.pop();
                        if (step.error) requireValue(result.error && step.error.message === result.error.message && !step.error.cause);
                        steps.push(...(step.steps ?? []));
                    }
                    attempts.push(attempt);
                }
            }
        }
    }
    requireValue(attempts.length > 0);
    return { schema: 1, attempts };
}

const report = process.argv[2];
let approved = false;
let temporary;
try {
    temporary = mkdtempSync(join(dirname(report), '.qualify-'));
    const raw = join(temporary, 'raw');
    renameSync(report, raw);
    const info = lstatSync(raw);
    requireValue(info.isFile() && info.size <= 64 * 1024 * 1024);
    const projection = projectReport(JSON.parse(readFileSync(raw, 'utf8')));
    const projected = join(temporary, 'projected');
    writeFileSync(projected, JSON.stringify(projection, null, 2) + '\n', { mode: 0o600 });
    renameSync(projected, report);
    approved = true;
} catch {
    console.log('Journey report withheld because its diagnostics could not be qualified.');
} finally {
    if (temporary) rmSync(temporary, { recursive: true, force: true });
}
// Report qualification has its own CI outcome alongside the journey's original result.
appendFileSync(process.env.GITHUB_OUTPUT, 'approved=' + approved + '\n');
if (!approved) process.exitCode = 1;
