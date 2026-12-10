#!/usr/bin/env node
/*
 * The monthly job's JS coverage report (docs/TESTING.md, *Monthly job*): merges the V8 coverage the browser tests
 * record with JS_COVERAGE (tests/e2e/coverage.ts), one file per test and retry, possibly from several shards, and maps
 * it to the kit's controllers (<recipe>/assets/controllers/*.js) and shared libraries (<recipe>/assets/lib/*.js).
 * Scripts that are not a recipe's controller or library (the test host's own controllers) are left out; vendor and
 * importmap packages were never recorded. Non-passing test attempts are excluded, served-file SHA-256 mismatches fail
 * closed, and --shards <n> requires every shard 1..n to be present and non-empty.
 *
 * Per module: lines run (a line counts when its first non-blank character, outside comments, ran), functions run,
 * and its named methods/functions that never ran in any test, the "every controller method runs once" line. A module
 * no test loaded is reported with every method or function it declares as never run.
 *
 * Usage: node tools/monthly/js-coverage.mjs --out <dir> [--shards <n>] <raw dir>...
 * Writes <dir>/js-coverage.json and <dir>/js-coverage.md (also appended to $GITHUB_STEP_SUMMARY). Exit status: 0 a
 * report, 2 nothing to read or missing/empty shard (no recorded file, missing shard, or no recipe module loaded:
 * JS_COVERAGE was not set, a shard was lost, or the browser recorded nothing), 3 served-file SHA-256 mismatch, 64 bad
 * usage.
 */
import { createHash } from 'node:crypto';
import { appendFileSync, existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { basename, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const INTERNAL = new Set(['', '<static_initializer>', '<instance_members_initializer>']);
const ASSET_KINDS = ['controllers', 'lib'];

/**
 * Every recipe controller and shared library of the kit at `root`:
 * { key: 'controllers/uxor_tooltip_controller', name: 'uxor_tooltip_controller', kind: 'controllers', file: 'tooltip/assets/controllers/uxor_tooltip_controller.js' }
 * { key: 'lib/uxor-dialog', name: 'uxor-dialog', kind: 'lib', file: 'dialog/assets/lib/uxor-dialog.js' }
 */
export function recipeControllers(root) {
    const scripts = [];
    for (const recipe of readdirSync(root, { withFileTypes: true })) {
        if (!recipe.isDirectory() || !existsSync(join(root, recipe.name, 'manifest.json'))) {
            continue;
        }
        for (const kind of ASSET_KINDS) {
            const dir = join(root, recipe.name, 'assets', kind);
            if (!existsSync(dir)) {
                continue;
            }
            for (const file of readdirSync(dir).filter((name) => name.endsWith('.js')).sort()) {
                const name = file.slice(0, -3);
                scripts.push({ key: `${kind}/${name}`, name, kind, file: `${recipe.name}/assets/${kind}/${file}` });
            }
        }
    }

    return scripts.sort((a, b) => a.file.localeCompare(b.file));
}

/** '/assets/controllers/uxor_tooltip_controller-a_bKK47.js' (AssetMapper's 7-character digest) => 'uxor_tooltip_controller' */
export function controllerName(url) {
    const pathname = new URL(url).pathname;
    const match = pathname.match(/\/assets\/controllers\/([^/]+)-[\w-]{7}\.js$/) ?? pathname.match(/\/assets\/controllers\/([^/]+)\.js$/);

    return match ? match[1] : null;
}

/**
 * '/assets/lib/uxor-dialog-a_bKK47.js' => 'lib/uxor-dialog', '/assets/controllers/uxor_tooltip_controller-a_bKK47.js' => 'controllers/uxor_tooltip_controller'.
 * When `knownKeys` is provided, an undigested exact filename (such as `uxor-pending.js`, whose suffix after `-` is 7 chars)
 * is matched before stripping AssetMapper's 7-character digest.
 */
export function scriptAssetPath(url, knownKeys = null) {
    const pathname = new URL(url).pathname;
    const exact = pathname.match(/\/assets\/(controllers|lib)\/([^/]+)\.js$/);
    if (!exact) {
        return null;
    }
    const rawKey = `${exact[1]}/${exact[2]}`;
    if (knownKeys?.has(rawKey)) {
        return rawKey;
    }
    const digested = pathname.match(/\/assets\/(controllers|lib)\/([^/]+)-[\w-]{7}\.js$/);
    if (digested) {
        const strippedKey = `${digested[1]}/${digested[2]}`;
        if (!knownKeys || knownKeys.has(strippedKey)) {
            return strippedKey;
        }
    }

    return knownKeys ? null : rawKey;
}

/**
 * Which characters of a script ran, from V8's functions of one recording: each range paints its count over the
 * ranges enclosing it (V8 nests them; the innermost one is the most precise), so they are applied outermost first.
 */
export function ranCharacters(length, functions) {
    const ranges = functions.flatMap((fn) => fn.ranges).sort((a, b) => a.startOffset - b.startOffset || b.endOffset - a.endOffset);
    const counts = new Int8Array(length).fill(-1);
    for (const { startOffset, endOffset, count } of ranges) {
        counts.fill(count > 0 ? 1 : 0, Math.max(0, startOffset), Math.min(length, endOffset));
    }

    return counts.map((count) => (1 === count ? 1 : 0));
}

/**
 * The code lines of a source: 0-based line index => offset of its first non-blank character. Blank lines, `//` lines
 * and block comments that start a line (the controllers' doc comments) are left out; a comment after code on the same
 * line does not matter, since only the line's first character is read.
 */
export function codeLines(source) {
    const lines = new Map();
    let inBlock = false;
    let offset = 0;
    for (const [index, line] of source.split('\n').entries()) {
        let rest = line;
        let skipped = 0;
        for (;;) {
            if (inBlock) {
                const end = rest.indexOf('*/');
                if (-1 === end) {
                    rest = '';
                    break;
                }
                inBlock = false;
                skipped += end + 2;
                rest = rest.slice(end + 2);
                continue;
            }
            const lead = rest.length - rest.trimStart().length;
            if (rest.startsWith('/*', lead)) {
                inBlock = true;
                skipped += lead + 2;
                rest = rest.slice(lead + 2);
                continue;
            }
            break;
        }
        const trimmed = rest.trimStart();
        if ('' !== trimmed && !trimmed.startsWith('//')) {
            lines.set(index, offset + skipped + (rest.length - trimmed.length));
        }
        offset += line.length + 1;
    }

    return lines;
}

/** Methods a class body declares (4 spaces) and top-level functions a module declares, for a file no test loaded. */
export function declaredMethods(source) {
    const found = [];
    for (const match of source.matchAll(/^ {4}(?:static\s+)?(?:async\s+)?(?:(get|set)\s+)?(#?[A-Za-z_$][\w$]*)\s*\([^)]*\)\s*\{/gm)) {
        if (!['if', 'for', 'while', 'switch', 'catch', 'function'].includes(match[2])) {
            found.push({ index: match.index, name: match[1] ? `${match[1]} ${match[2]}` : match[2] });
        }
    }
    for (const match of source.matchAll(/^(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(/gm)) {
        found.push({ index: match.index, name: match[1] });
    }
    found.sort((a, b) => a.index - b.index);

    return [...new Set(found.map((entry) => entry.name))];
}

const pct = (covered, total) => (0 === total ? null : Math.round((covered / total) * 1000) / 10);

function jsonFilesIn(dir) {
    if (!existsSync(dir)) {
        return [];
    }
    const files = [];
    for (const entry of readdirSync(dir, { recursive: true, withFileTypes: true })) {
        if (entry.isFile() && entry.name.endsWith('.json')) {
            files.push(join(entry.parentPath ?? entry.path, entry.name));
        }
    }
    return files;
}

const isPlainObject = (value) => null !== value && 'object' === typeof value && !Array.isArray(value);

/** Validates a single JS coverage recording's schema (explicit status and scripts array); throws naming its source. */
export function validateRecording(recording, label = 'recording') {
    if (!isPlainObject(recording)) {
        throw new Error(`invalid JS coverage recording (${label}): expected JSON object`);
    }
    if ('string' !== typeof recording.status || '' === recording.status.trim()) {
        throw new Error(`invalid JS coverage recording (${label}): missing status`);
    }
    if (!Array.isArray(recording.scripts)) {
        throw new Error(`invalid JS coverage recording (${label}): missing scripts array`);
    }
    for (const [index, script] of recording.scripts.entries()) {
        if (!isPlainObject(script) || 'string' !== typeof script.url || 'string' !== typeof script.sha256 || !Array.isArray(script.functions)) {
            throw new Error(`invalid JS coverage recording (${label}): malformed scripts[${index}]`);
        }
    }

    return recording;
}

function parseRecordingFile(file) {
    let parsed;
    try {
        parsed = JSON.parse(readFileSync(file, 'utf8'));
    } catch (error) {
        throw new Error(`unreadable JS coverage recording (${file}): ${error.message}`);
    }

    return validateRecording(parsed, file);
}

/**
 * Verifies that every expected shard `1..expectedShards` is present in `dirs` (either passed directly as shard
 * directories or as immediate subdirectories under a parent directory) and contains at least one valid recording file.
 * Throws naming every missing, empty, duplicate, malformed or out-of-range shard.
 */
export function checkShards(dirs, expectedShards) {
    const shards = new Map(); // shard number => dir path
    const problems = [];
    const register = (dir) => {
        const match = /(?:^|-)(\d+)$/.exec(basename(dir));
        if (!match) {
            return false;
        }
        const n = Number(match[1]);
        if (n < 1 || n > expectedShards) {
            problems.push(`unexpected shard ${n}/${expectedShards} (${dir})`);
        } else if (shards.has(n)) {
            problems.push(`duplicate shard ${n}/${expectedShards} (${shards.get(n)} and ${dir})`);
        } else {
            shards.set(n, dir);
        }
        return true;
    };

    for (const dir of dirs) {
        if (!existsSync(dir)) {
            continue;
        }
        if (register(dir)) {
            continue;
        }
        for (const entry of readdirSync(dir, { withFileTypes: true })) {
            if (entry.isDirectory()) {
                register(join(dir, entry.name));
            }
        }
    }

    for (let n = 1; n <= expectedShards; n++) {
        const dir = shards.get(n);
        if (!dir) {
            problems.push(`shard ${n}/${expectedShards} missing`);
            continue;
        }
        const files = jsonFilesIn(dir);
        if (0 === files.length) {
            problems.push(`shard ${n}/${expectedShards} recorded no tests (${dir})`);
            continue;
        }
        for (const file of files) {
            try {
                parseRecordingFile(file);
            } catch (error) {
                problems.push(`shard ${n}/${expectedShards}: ${error.message}`);
            }
        }
    }

    if (problems.length) {
        throw new Error(`incomplete JS coverage shards: ${problems.join('; ')}`);
    }

    return [...shards.entries()].sort(([a], [b]) => a - b).map(([, dir]) => dir);
}

/** Reads and validates every recorded file below the raw dirs: [{ test, project, status, scripts }] */
export function readRecordings(dirs) {
    const recordings = [];
    for (const dir of dirs) {
        for (const file of jsonFilesIn(dir)) {
            recordings.push(parseRecordingFile(file));
        }
    }

    return recordings;
}

/** The report: per recipe controller and shared library, its lines, functions and methods run, over every passing recording. */
export function report(root, recordings) {
    const modules = recipeControllers(root);
    const byKey = new Map(modules.map((mod) => [mod.key, mod]));
    const validated = recordings.map((recording, index) => validateRecording(recording, `recordings[${index}]`));
    const passed = validated.filter((recording) => 'passed' === recording.status);
    const excluded = validated.length - passed.length;
    const scripts = new Map(); // module file => recordings of it
    for (const recording of passed) {
        for (const script of recording.scripts) {
            const mod = byKey.get(scriptAssetPath(script.url, byKey));
            if (mod) {
                scripts.set(mod.file, [...(scripts.get(mod.file) ?? []), script]);
            }
        }
    }

    const result = { controllers: {}, totals: {}, recordings: passed.length, excluded, notes: [] };
    if (excluded > 0) {
        result.notes.push(`excluded ${excluded} non-passing test recording${1 === excluded ? '' : 's'} from coverage`);
    }
    const mismatches = [];
    for (const { file } of modules) {
        const source = readFileSync(join(root, file), 'utf8');
        const sha256 = createHash('sha256').update(source).digest('hex');
        const lines = codeLines(source);
        const recorded = scripts.get(file) ?? [];
        if (0 === recorded.length) {
            const methods = declaredMethods(source);
            result.controllers[file] = {
                loaded: false,
                lines: { covered: 0, total: lines.size, pct: pct(0, lines.size) },
                functions: null,
                methods: { run: 0, total: methods.length },
                neverRun: methods,
            };
            continue;
        }
        // the copy the test host served must be the recipe's file, or the offsets do not map to its lines: fail closed
        const matching = recorded.filter((script) => script.sha256 === sha256);
        if (matching.length !== recorded.length) {
            mismatches.push(`${file}: ${recorded.length - matching.length} of ${recorded.length} recordings served another copy (run tools/sync-test-host)`);
            continue;
        }
        const ran = new Uint8Array(source.length);
        const functions = new Map(); // "start:end" => { name, ran }
        for (const script of matching) {
            ranCharacters(source.length, script.functions).forEach((value, index) => {
                ran[index] |= value;
            });
            for (const fn of script.functions) {
                const [range] = fn.ranges;
                if (!range || (0 === range.startOffset && range.endOffset >= source.length)) {
                    continue; // empty or the module's top level
                }
                const key = `${range.startOffset}:${range.endOffset}`;
                const known = functions.get(key) ?? { name: fn.functionName, ran: false, line: source.slice(0, range.startOffset).split('\n').length };
                known.ran ||= range.count > 0;
                functions.set(key, known);
            }
        }
        const covered = [...lines.values()].filter((offset) => ran[offset]).length;
        const all = [...functions.values()];
        // a callback's name V8 infers from where it is passed (`target.addEventListener.once`) is no method
        const methods = all.filter((fn) => !INTERNAL.has(fn.name) && !fn.name.includes('.'));
        // a name several functions share (an object's `run: () => …` per command) gets its line
        const shared = new Set(methods.map((fn) => fn.name).filter((name, index, names) => names.indexOf(name) !== index));
        const neverRun = methods
            .filter((fn) => !fn.ran)
            .sort((a, b) => a.line - b.line)
            .map((fn) => (shared.has(fn.name) ? `${fn.name} (line ${fn.line})` : fn.name));
        result.controllers[file] = {
            loaded: true,
            lines: { covered, total: lines.size, pct: pct(covered, lines.size) },
            functions: { run: all.filter((fn) => fn.ran).length, total: all.length },
            methods: { run: methods.length - neverRun.length, total: methods.length },
            neverRun,
        };
    }

    if (mismatches.length > 0) {
        throw new Error(`served script SHA-256 mismatch (refusing to degrade to 0%):\n${mismatches.map((line) => `- ${line}`).join('\n')}`);
    }

    const values = Object.values(result.controllers);
    const sum = (pick) => values.reduce((total, value) => total + (pick(value) ?? 0), 0);
    result.totals = {
        controllers: values.length,
        loaded: values.filter((value) => value.loaded).length,
        lines: { covered: sum((v) => v.lines.covered), total: sum((v) => v.lines.total) },
        functions: { run: sum((v) => v.functions?.run), total: sum((v) => v.functions?.total) },
        methods: { run: sum((v) => v.methods.run), total: sum((v) => v.methods.total) },
        neverRun: sum((v) => v.neverRun.length),
    };
    result.totals.lines.pct = pct(result.totals.lines.covered, result.totals.lines.total);
    result.totals.methods.pct = pct(result.totals.methods.run, result.totals.methods.total);

    return result;
}

const show = (value) => (null === value ? '—' : `${value}%`);

export function markdown(result) {
    const { totals } = result;
    const out = [
        '## JS coverage of the kit\'s controllers and libraries (Chromium, V8)',
        '',
        `${totals.controllers} modules, ${totals.loaded} loaded by the tests, from ${result.recordings} passing recorded tests. ` +
            `Lines: **${show(totals.lines.pct)}** (${totals.lines.covered}/${totals.lines.total}). ` +
            `Methods run at least once: **${totals.methods.run}/${totals.methods.total}**.`,
        '',
        0 === totals.neverRun
            ? '**Every controller method runs once:** yes, every named method or library function ran in at least one test.'
            : `**Every controller method runs once:** no, ${totals.neverRun} never ran (listed below).`,
        '',
        '| Module | Lines | Functions run | Methods never run |',
        '|---|---:|---:|---|',
    ];
    for (const [file, value] of Object.entries(result.controllers)) {
        const functions = value.functions ? `${value.functions.run}/${value.functions.total}` : 'not loaded';
        const never = value.neverRun.length ? value.neverRun.map((name) => `\`${name}\``).join(', ') : '—';
        out.push(`| \`${file}\` | ${show(value.lines.pct)} (${value.lines.covered}/${value.lines.total}) | ${functions} | ${never} |`);
    }
    for (const note of result.notes) {
        out.push('', `> ${note}`);
    }

    return `${out.join('\n')}\n`;
}

function parseArgs(argv) {
    const options = { dirs: [] };
    for (let i = 0; i < argv.length; i++) {
        const arg = argv[i];
        if ('--out' === arg || '--shards' === arg) {
            if (undefined === argv[i + 1]) {
                return null;
            }
            options[arg.slice(2)] = argv[++i];
        } else if (arg.startsWith('--')) {
            return null;
        } else {
            options.dirs.push(arg);
        }
    }
    if (!options.out) {
        return null;
    }
    if (undefined !== options.shards) {
        if (!/^[1-9]\d*$/.test(options.shards)) {
            return null;
        }
        options.shards = Number(options.shards);
    }

    return options;
}

function fail(code, message) {
    console.error(`js-coverage: ${message}`);
    if (process.env.GITHUB_STEP_SUMMARY) {
        appendFileSync(process.env.GITHUB_STEP_SUMMARY, `## JS coverage\n\n**No coverage collected:** ${message}\n`);
    }

    return code;
}

function main(argv) {
    const options = parseArgs(argv);
    if (!options) {
        console.error('Usage: node tools/monthly/js-coverage.mjs --out <dir> [--shards <n>] <raw dir>...');
        return 64;
    }
    let readDirs = options.dirs;
    if (undefined !== options.shards) {
        try {
            readDirs = checkShards(options.dirs, options.shards);
        } catch (error) {
            return fail(2, error.message);
        }
    }
    const root = fileURLToPath(new URL('../..', import.meta.url));
    let recordings;
    try {
        recordings = readRecordings(readDirs);
    } catch (error) {
        return fail(2, error.message);
    }
    let result;
    try {
        result = report(root, recordings);
    } catch (error) {
        return fail(3, error.message);
    }
    if (0 === result.recordings || 0 === result.totals.loaded) {
        const why =
            0 === recordings.length
                ? `no recorded test in ${readDirs.join(', ') || '(no directory given)'}`
                : 0 === result.recordings
                  ? `0 passing of ${recordings.length} recorded tests`
                  : `${result.recordings} passing recorded tests, none loaded a recipe controller or library`;
        return fail(2, `no JS coverage to report: ${why}. Were the tests run with JS_COVERAGE=<dir>, in Chromium?`);
    }
    mkdirSync(options.out, { recursive: true });
    writeFileSync(join(options.out, 'js-coverage.json'), `${JSON.stringify(result, null, 2)}\n`);
    const text = markdown(result);
    writeFileSync(join(options.out, 'js-coverage.md'), text);
    if (process.env.GITHUB_STEP_SUMMARY) {
        appendFileSync(process.env.GITHUB_STEP_SUMMARY, text);
    }
    console.log(text);

    return 0;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
    process.exitCode = main(process.argv.slice(2));
}
