// Kit PHP's order in ci.yml: the cheap, deterministic checks (kit PHP syntax and every template the test host
// compiles) run before PHPUnit and report on their own, and neither PHPUnit nor PHPStan hides the other's failure.
// Its check of the test host's Mate guidance compares every committed file discovery writes, the list of extensions included.
// Run: node --test tools/tests/*.test.mjs
import { execFileSync, spawnSync } from 'node:child_process';
import { chmodSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';
import assert from 'node:assert/strict';

const root = fileURLToPath(new URL('../..', import.meta.url));
const workflow = readFileSync(join(root, '.github/workflows/ci.yml'), 'utf8');
const job = workflow.split(/\n(?= {4}[a-z0-9-]+:\n)/).find((text) => /^ {4}php:\n {8}name: Kit PHP$/m.test(text));
const steps = job.split(/\n(?= {12}- )/).slice(1);
const named = (name) => {
    const index = steps.findIndex((step) => step.includes(`- name: ${name}\n`));
    assert.ok(index >= 0, `Kit PHP has a step named ${name}`);
    return { index, text: steps[index], if: steps[index].match(/^ {14}if: (.+)$/m)?.[1] ?? '' };
};

test('Kit PHP installs the analyzer and extensions from the committed lock', () => {
    const source = named('Install PHPStan').text;
    for (const extension of ['json', 'lock']) {
        assert.ok(source.includes(`git show "$GITHUB_SHA:tools/ci/phpstan/composer.${extension}" > "$RUNNER_TEMP/phpstan/composer.${extension}"`));
    }
    assert.ok(source.includes('composer install --working-dir="$RUNNER_TEMP/phpstan"'));
});

test('Kit PHP checks tracked PHP outside the website, including its scripts without an extension, before PHPUnit', () => {
    const syntax = named('Syntax');
    assert.ok(syntax.text.includes("git ls-files -z '*.php' ':(exclude)website/**'"));
    for (const script of ['test-host/bin/console', 'tools/sync-test-host']) {
        assert.ok(syntax.text.includes(script), `${script} (PHP without an extension)`);
    }
    assert.match(syntax.text, /php -l/);
    assert.ok(syntax.index < named('PHPUnit').index, 'before PHPUnit');
});

test('Kit PHP compiles every template the test host renders, its own and the recipes\', before PHPUnit, even when the syntax check failed', () => {
    const twig = named('Twig syntax');
    assert.ok(twig.index < named('PHPUnit').index, 'before PHPUnit');
    assert.match(twig.if, /!cancelled\(\)/, 'it runs after a failed step before it');
    assert.match(twig.if, /steps\.test-host-install\.outcome == 'success'/, 'only once the test host is installed: it boots the test host\'s Twig');
});

test('PHPUnit and PHPStan each run once the test host is installed, whatever the other found', () => {
    const install = named('Install the test host');
    assert.match(install.text, /^ {14}id: test-host-install$/m);
    assert.match(install.if, /!cancelled\(\)/, 'the install runs after a failed syntax check, so the checks after it still report');
    for (const name of ['PHPUnit', 'Install PHPStan', 'PHPStan']) {
        const step = named(name);
        assert.match(step.if, /!cancelled\(\)/, `${name} runs after a failed step before it`);
        assert.match(step.if, /steps\.test-host-install\.outcome == 'success'/, `${name} needs the installed test host`);
        assert.doesNotMatch(step.if, /phpunit/i, `${name} is not conditional on PHPUnit`);
    }
    assert.match(named('PHPStan').if, /steps\.phpstan-install\.outcome == 'success'/, 'PHPStan runs once installed');
});

test('the checks after the PHP setup run only on that PHP: a failed setup is not followed by checks on the runner\'s own', () => {
    const setup = steps.findIndex((step) => /uses: shivammathur\/setup-php@/.test(step));
    assert.ok(setup >= 0, 'Kit PHP sets PHP up');
    assert.match(steps[setup], /^ {14}id: php-setup$/m);
    const download = steps.findIndex((step) => /name: importmap-packages/.test(step));
    for (const [what, step] of [['the importmap packages\' download', steps[download]], ['Install the test host', named('Install the test host').text]]) {
        assert.match(step.match(/^ {14}if: (.+)$/m)?.[1] ?? '', /steps\.php-setup\.outcome == 'success'/, `${what} runs only after the PHP setup passed`);
    }
});

test('PHPStan reads the paths it analyses in its own step, not from a file an earlier step could rewrite', () => {
    const phpstan = named('PHPStan');
    assert.match(phpstan.text, /\*\/manifest\.json/, 'it finds the recipes\' src directories itself');
    assert.doesNotMatch(job, /php-dirs/, 'no file of paths passed between steps');
});

// A tracked path whose first part starts with a dash reaches PHP (or PHPStan) as an option when it is passed bare: today
// `-n.php` is a usage error and `-d/x.php` defines an INI entry and lints standard input, so neither file is linted and
// the second passes. Each check runs as written (the step's script, the documented command) in a scratch repository.
const BROKEN = '<?php\nfunction (\n';
const run = (script, cwd, env = {}) => spawnSync('bash', ['--noprofile', '--norc', '-eo', 'pipefail', '-c', script], { cwd, encoding: 'utf8', env: { ...process.env, ...env } });

function repository(files) {
    const dir = mkdtempSync(join(tmpdir(), 'kit-php-dash-'));
    for (const [path, text] of Object.entries(files)) {
        mkdirSync(join(dir, dirname(path)), { recursive: true });
        writeFileSync(join(dir, path), text);
    }
    execFileSync('git', ['init', '-q'], { cwd: dir });
    execFileSync('git', ['add', '--', ...Object.keys(files)], { cwd: dir });
    const temp = join(dir, '.runner-temp');
    mkdirSync(temp);
    return { dir, temp };
}

/** Whether PHP's lint reported a parse error in `path` (as given, or with ./ before it): whole lines, no pattern built from the path. */
const linted = (output, path) => output.split('\n').some((line) => line === `Errors parsing ${path}` || line === `Errors parsing ./${path}`);

const script = (step) => step.text.match(/^ {14}run: \|\n([\s\S]*)$/m)[1].replace(/^ {18}/gm, '');

test('Syntax lints a tracked file whose path starts with a dash as a file, never as PHP\'s options', () => {
    const { dir, temp } = repository({ '-n.php': BROKEN, '-d/x.php': BROKEN, 'ok.php': '<?php echo 1;\n', 'website/src/Site.php': BROKEN });
    const result = run(script(named('Syntax')), dir, { RUNNER_TEMP: temp });
    const output = result.stdout + result.stderr;
    assert.notEqual(result.status, 0, `two syntax errors fail the step:\n${output}`);
    for (const path of ['-n.php', '-d/x.php']) {
        assert.ok(linted(output, path), `${path} is linted:\n${output}`);
    }
    assert.doesNotMatch(output, /Standard input|Usage: php/, 'no path read as an option');
    assert.equal(linted(output, 'website/src/Site.php'), false, 'the standalone website owns its PHP syntax');
    assert.match(output, /^1 files without a syntax error$/m);
});

test('the documented local commands lint a tracked file whose path starts with a dash as a file', () => {
    const testing = readFileSync(join(root, 'docs/TESTING.md'), 'utf8');
    const local = testing.slice(testing.indexOf('```sh', testing.indexOf('**Twig syntax:**'))).split('\n')[1];
    assert.match(local, /git ls-files -z '\*\.php'/, 'docs/TESTING.md\'s Kit PHP syntax command');
    const contributing = readFileSync(join(root, 'CONTRIBUTING.md'), 'utf8').split('\n').find((line) => /^find .*php -l/.test(line)).replace(/ +# .*$/, '');
    for (const [where, command, files, path] of [
        ['docs/TESTING.md', local, { '-d/x.php': BROKEN }, '-d/x.php'],
        ['CONTRIBUTING.md', contributing, { '-d/src/X.php': BROKEN, 'ok/src/Y.php': '<?php\n' }, '-d/src/X.php'],
    ]) {
        const { dir } = repository(files);
        const result = run(`${command} || true`, dir);
        const output = result.stdout + result.stderr;
        assert.ok(linted(output, path), `${where}: ${path} is linted:\n${output}`);
        assert.doesNotMatch(output, /Standard input|Usage: php|unknown predicate/, `${where}: no path read as an option`);
    }
});

test('Kit PHP lints Twig in the test host and recipes without compiling standalone website templates', (t) => {
    const { dir } = repository({
        'test-host/bin/console': '#!/bin/sh\nprintf "%s\\n" "$@"\n',
        'test-host/templates/home.html.twig': 'Runtime',
        'button/manifest.json': '{}',
        'button/templates/Button.html.twig': 'Recipe',
        'website/templates/pages/guide.html.twig': '{% website_only_tag %}',
    });
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    chmodSync(join(dir, 'test-host/bin/console'), 0o755);
    const result = run(script(named('Twig syntax')), join(dir, 'test-host'));
    assert.equal(result.status, 0, result.stderr);
    assert.deepEqual(result.stdout.trim().split('\n'), ['lint:twig', 'templates', '../button/templates']);
});

test('PHPStan is given a recipe directory whose name starts with a dash as a path, never as its options', () => {
    const { dir, temp } = repository({ '-l/manifest.json': '{}', '-l/src/A.php': '<?php\n', 'ok/manifest.json': '{}', 'ok/src/B.php': '<?php\n', 'test-host/bin/console': '#!/bin/sh\n' });
    chmodSync(join(dir, 'test-host/bin/console'), 0o755);
    const stub = join(temp, 'phpstan/vendor/bin/phpstan');
    mkdirSync(dirname(stub), { recursive: true });
    writeFileSync(stub, `#!/bin/sh\nprintf '%s\\n' "$@" > "${temp}/args"\n`);
    chmodSync(stub, 0o755);
    const result = run(script(named('PHPStan')), dir, { RUNNER_TEMP: temp });
    assert.equal(result.status, 0, result.stdout + result.stderr);
    const args = readFileSync(join(temp, 'args'), 'utf8').trimEnd().split('\n');
    const end = args.indexOf('--');
    // as a Symfony Console command reads them: before `--`, an argument starting with a dash is an option
    const paths = args.filter((arg, index) => (end >= 0 && index > end) || (!arg.startsWith('-') && (end < 0 || index < end))).map((arg) => arg.replace(/^\.\//, ''));
    for (const path of ['-l/src', 'ok/src', 'test-host/src/DataTable', 'test-host/tests']) {
        assert.ok(paths.includes(path), `${path} is a path PHPStan analyses: ${JSON.stringify(args)}`);
    }
});

// In test-host/, the step runs discovery with the locked Mate, then fails unless the committed files are what it wrote.
// Mate's Composer plugin runs discovery on every install and switches on each installed package's extension by default,
// and a switched-on extension's instructions reach the test host's agent files. mate/extensions.php is the committed,
// reviewable list of those extensions, so the step compares it with the guidance.
test('the test host\'s Mate guidance check compares the committed list of extensions with what discovery writes', () => {
    const step = named('Check the test host\'s Mate guidance');
    assert.match(step.text, /^ {14}working-directory: test-host$/m, 'the step runs in test-host/');
    const lines = step.text.split('\n').map((line) => line.trim());
    const discover = lines.findIndex((line) => /^php vendor\/bin\/mate discover\b/.test(line));
    const diff = lines.findIndex((line) => line.startsWith('git diff --exit-code HEAD -- '));
    assert.ok(discover >= 0, 'the step runs discovery');
    assert.ok(diff > discover, 'then compares the committed files with what discovery wrote');
    const compared = lines[diff].slice('git diff --exit-code HEAD -- '.length).split(/\s+/);
    const required = ['AGENTS.md', 'CLAUDE.md', 'mate/AGENT_INSTRUCTIONS.md', 'mate/extensions.php'];
    assert.deepEqual(Object.fromEntries(required.map((path) => [path, compared.includes(path)])),
        Object.fromEntries(required.map((path) => [path, true])), 'the committed files the step compares after discovery');
});
