#!/usr/bin/env node
// Fails when docs/TEST-INVENTORY.md has fallen behind the repository:
//
// - a recipe shipping a Stimulus controller (`<recipe>/assets/controllers/*_controller.js`) has no row in the
//   inventory's matrix (its first column, `sidebar, navbar` naming two);
// - a test the inventory names does not exist: a spec named in a matrix cell or anywhere as `lab.<name>`
//   (`tests/e2e/<name>.spec.ts`), `recipe:<name>` (a spec in `<name>/tests/`), `shot:<recipe>` (a recipe), a PHPUnit
//   class (`FooTest`, `FooTest::testBar`, in `test-host/tests/` or `website/tests/`), a spec, test file, or `tools/` script. Struck text
//   (`~~…~~`) is history and is not read;
// - a test the inventory does not name: every `tests/e2e/*.spec.ts` must be cited (as `tests/e2e/<name>.spec.ts`,
//   `` `<name>` ``, a `lab.<name>` anywhere, a matrix cell, or a name in a table row's last cell, its tests column)
//   and every PHPUnit class in `test-host/tests/` as `` `FooTest` ``;
// - a rule of FOR-AGENTS.md's "Working well" (a bullet's bold lead-in) has no row in the inventory's "Rules and their
//   tests" (its first column, the lead-in as written), a row names a rule that is gone, or a row names no test and is
//   not marked `advice` or `gap`.
//
// It checks names, not what the tests establish: a row's claims stay the reviewer's.
//
//   node tools/test-inventory.mjs
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { REPO_ROOT as root, listRecipes, walkFiles } from './lib/kit.mjs';

const REQUIRED_TURBO_COLUMNS = ['Back', 'Permanent', 'Frame, advance'];

/**
 * Parse the first Markdown pipe table in `text`, returning its trimmed header row and data rows.
 *
 * @param {string} text
 * @returns {{ headers: string[], rows: string[][] }}
 */
export function parseMarkdownTable(text) {
    const lines = text
        .split('\n')
        .filter((line) => line.startsWith('|') && !/^\|[-| ]+\|$/.test(line))
        .map((line) => line.slice(1, -1).split('|').map((cell) => cell.trim()));
    if (0 === lines.length) {
        return { headers: [], rows: [] };
    }
    return { headers: lines[0], rows: lines.slice(1) };
}

/**
 * Verify that every recipe whose Stimulus controller uses Turbo cache or native `<dialog>` lifecycle does not mark
 * Back, Permanent, and Frame, advance all as `·`. Column positions are derived from the matrix header row so column
 * reordering cannot silently make the guard fail open.
 *
 * @param {string} matrixSectionText
 * @param {Map<string, string>} controllerSourcesByRecipe
 * @returns {string[]}
 */
export function checkTurboDialogMatrixRows(matrixSectionText, controllerSourcesByRecipe) {
    const { headers, rows } = parseMarkdownTable(matrixSectionText);
    const errors = [];
    const valueHeaders = headers.slice(1);
    const indices = {};
    for (const column of REQUIRED_TURBO_COLUMNS) {
        const index = valueHeaders.indexOf(column);
        if (-1 === index) {
            errors.push(`docs/TEST-INVENTORY.md: matrix header is missing required column "${column}"`);
        } else {
            indices[column] = index;
        }
    }
    if (errors.length > 0) {
        return errors;
    }

    for (const [first, ...cells] of rows) {
        const rowRecipes = first.split(',').map((name) => name.trim()).filter(Boolean);
        for (const recipe of rowRecipes) {
            const sources = controllerSourcesByRecipe.get(recipe);
            if (!sources) {
                continue;
            }
            const usesTurboOrDialog = /turbo:before-cache|uxor-turbo\.js|uxor-dialog\.js|showModal\s*\(/.test(sources);
            if (!usesTurboOrDialog) {
                continue;
            }
            const backCell = cells[indices.Back] ?? '·';
            const permanentCell = cells[indices.Permanent] ?? '·';
            const frameAdvanceCell = cells[indices['Frame, advance']] ?? '·';
            if (backCell === '·' && permanentCell === '·' && frameAdvanceCell === '·') {
                errors.push(
                    `docs/TEST-INVENTORY.md: ${recipe} uses Turbo cache or <dialog> lifecycle and cannot mark Back, Permanent, and Frame, advance all as "·"`,
                );
            }
        }
    }
    return errors;
}

export function validateTestInventory(repoRoot = root) {
const read = (path) => readFileSync(join(repoRoot, path), 'utf8');
const errors = [];

const recipes = listRecipes(repoRoot);
const inventory = read('docs/TEST-INVENTORY.md').replace(/~~[^~]*~~/g, '');

// A section's text, by the start of its heading
const section = (markdown, file, heading) => {
    const found = markdown.split(/^## /m).find((text) => text.startsWith(heading));
    if (undefined === found) {
        errors.push(`${file}: no "## ${heading}" section`);
    }
    return found ?? '';
};
// The rows of a section's table, each an array of trimmed cells
const table = (text) => parseMarkdownTable(text).rows;

// The matrix: the table of the "The matrix" section
const matrixSection = section(inventory, 'docs/TEST-INVENTORY.md', 'The matrix');
const matrix = table(matrixSection);

// 1. Every recipe with a controller has a row
const rows = new Set(matrix.flatMap(([first]) => first.split(',').map((name) => name.trim())));
const controllerSourcesByRecipe = new Map();
for (const recipe of recipes) {
    const controllers = join(repoRoot, recipe, 'assets', 'controllers');
    if (existsSync(controllers)) {
        const files = readdirSync(controllers).filter((file) => file.endsWith('_controller.js'));
        if (files.length > 0) {
            controllerSourcesByRecipe.set(
                recipe,
                files.map((file) => readFileSync(join(controllers, file), 'utf8')).join('\n'),
            );
            if (!rows.has(recipe)) {
                errors.push(`docs/TEST-INVENTORY.md: ${recipe} ships a Stimulus controller and has no row in the matrix`);
            }
        }
    }
}

// 2. Every test it names exists, every G<n> gap names the recipe it covers, and Turbo/dialog controllers cannot use all `·`
const gapRows = new Map(
    table(section(inventory, 'docs/TEST-INVENTORY.md', 'Known gaps')).map(([id, ...rest]) => [id, rest.join(' ')]),
);
const spec = (name, where) => {
    if (!existsSync(join(repoRoot, 'tests/e2e', `${name}.spec.ts`))) {
        errors.push(`docs/TEST-INVENTORY.md: ${where} names ${name}, and tests/e2e/${name}.spec.ts does not exist`);
    }
};
const escapeWord = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
for (const [first, ...cells] of matrix) {
    const rowRecipes = first.split(',').map((name) => name.trim()).filter(Boolean);
    for (const cell of cells) {
        for (const name of cell.replace(/\([^)]*\)/g, '').split(',').map((part) => part.trim())) {
            if (/^G\d+$/.test(name)) {
                const gapText = gapRows.get(name);
                if (undefined === gapText) {
                    errors.push(`docs/TEST-INVENTORY.md: the matrix row ${first} cites ${name}, which has no row in "## Known gaps"`);
                } else {
                    for (const recipe of rowRecipes) {
                        if (!new RegExp(`(?<![\\w-])${escapeWord(recipe)}(?![\\w-])`).test(gapText)) {
                            errors.push(
                                `docs/TEST-INVENTORY.md: the matrix row ${first} cites ${name}, but "## Known gaps" (${name}) does not name ${recipe}`,
                            );
                        }
                    }
                }
            } else if (!['', '·', 'css'].includes(name) && !/^T\d$/.test(name)) {
                spec(name, `the matrix row ${first}`);
            }
        }
    }
}
errors.push(...checkTurboDialogMatrixRows(matrixSection, controllerSourcesByRecipe));
// Every recipe shipping `<recipe>/tests/*.spec.ts` must be cited via `recipe:<recipe>`
const citedRecipeSpecs = new Set([...inventory.matchAll(/\brecipe:([a-z0-9-]+)/g)].map(([, name]) => name));
for (const recipe of recipes) {
    const testsDir = join(repoRoot, recipe, 'tests');
    if (existsSync(testsDir) && readdirSync(testsDir).some((file) => file.endsWith('.spec.ts')) && !citedRecipeSpecs.has(recipe)) {
        errors.push(`docs/TEST-INVENTORY.md: ${recipe}/tests/*.spec.ts exists but recipe:${recipe} is cited nowhere`);
    }
}
for (const [, name] of inventory.matchAll(/(?<![\w.-])(lab\.[a-z0-9]+(?:-[a-z0-9]+)*)/g)) {
    spec(name, 'the text');
}
for (const [, name] of inventory.matchAll(/\brecipe:([a-z0-9-]+)/g)) {
    const tests = join(repoRoot, name, 'tests');
    if (!existsSync(tests) || !readdirSync(tests).some((file) => file.endsWith('.spec.ts'))) {
        errors.push(`docs/TEST-INVENTORY.md: recipe:${name} names no spec (${name}/tests/*.spec.ts)`);
    }
}
for (const [, name] of inventory.matchAll(/\bshot:([a-z0-9-]+)/g)) {
    if (!recipes.includes(name)) {
        errors.push(`docs/TEST-INVENTORY.md: shot:${name} names no recipe`);
    }
}
const phpTests = new Map();
const testHostPhpTests = [];
for (const path of [
    ...walkFiles(repoRoot, 'test-host/tests', (file) => file.endsWith('Test.php')),
    ...walkFiles(repoRoot, 'website/tests', (file) => file.endsWith('Test.php')),
]) {
    const className = path.split('/').at(-1).slice(0, -4);
    phpTests.set(className, read(path));
    if (path.startsWith('test-host/')) {
        testHostPhpTests.push(path);
    }
}
const citedPhpTests = new Set();
for (const [, test, method] of inventory.matchAll(/`([A-Z]\w*Test)(?:::(test\w+))?`/g)) {
    citedPhpTests.add(test);
    const source = phpTests.get(test);
    if (undefined === source) {
        errors.push(`docs/TEST-INVENTORY.md: ${test} is not a test class in test-host/tests/ or website/tests/`);
    } else if (undefined !== method && !new RegExp(`function ${method}\\(`).test(source)) {
        errors.push(`docs/TEST-INVENTORY.md: ${test} has no ${method}()`);
    }
}
for (const [, path] of inventory.matchAll(/`([\w./-]+(?:\.spec\.ts|Test\.php)|tools\/[\w./-]+\.(?:mjs|py|sh))`/g)) {
    if (!existsSync(join(repoRoot, path))) {
        errors.push(`docs/TEST-INVENTORY.md: ${path} does not exist`);
    }
}

// 3. Every browser spec and every test-host PHPUnit class is cited
const escape = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const testsColumns = [
    ...matrix.flatMap(([, ...cells]) => cells),
    ...inventory.split('\n').filter((line) => line.startsWith('|') && !/^\|[-| ]+\|$/.test(line)).map((line) => line.slice(1, -1).split('|').at(-1)),
].join('\n');
const specFiles = readdirSync(join(repoRoot, 'tests/e2e')).filter((name) => name.endsWith('.spec.ts')).sort();
for (const file of specFiles) {
    const name = escape(file.slice(0, -'.spec.ts'.length));
    const cited = new RegExp(`tests/e2e/${name}\\.spec\\.ts|\`${name}\``).test(inventory)
        || (file.startsWith('lab.') && new RegExp(`(?<![\\w.-])${name}(?![\\w-])`).test(inventory))
        || new RegExp(`(?<![\\w./:-])${name}(?![\\w-]|\\.\\w)`).test(testsColumns);
    if (!cited) {
        errors.push(`docs/TEST-INVENTORY.md: tests/e2e/${file} is cited nowhere: add a row naming what it covers`);
    }
}
for (const path of testHostPhpTests.sort()) {
    const test = path.split('/').at(-1).slice(0, -4);
    if (!citedPhpTests.has(test)) {
        errors.push(`docs/TEST-INVENTORY.md: ${path} is cited nowhere: add a row naming \`${test}\``);
    }
}

// 4. Every rule of FOR-AGENTS.md's "Working well" has a row naming its tests (checked above), or `advice` or `gap`
const rules = [...section(read('FOR-AGENTS.md'), 'FOR-AGENTS.md', 'Working well').matchAll(/^- \*\*(.+?)\*\*/gm)].map(([, rule]) => rule);
const ruleRows = table(section(inventory, 'docs/TEST-INVENTORY.md', 'Rules and their tests'));
for (const rule of rules) {
    const count = ruleRows.filter(([first]) => first === rule).length;
    if (0 === count) {
        errors.push(`FOR-AGENTS.md: the rule "${rule}" has no row in "Rules and their tests" of docs/TEST-INVENTORY.md`);
    } else if (count > 1) {
        errors.push(`docs/TEST-INVENTORY.md: "Rules and their tests" has ${count} rows for "${rule}"`);
    }
}
const named = /(?<![\w.-])lab\.[a-z0-9]|\b(?:recipe|shot):[a-z0-9]|`[A-Z]\w*Test(?:::test\w+)?`|`[\w./-]+(?:\.spec\.ts|Test\.php)`|`tools\/[\w./-]+\.(?:mjs|py|sh)`/;
for (const [rule, tests = ''] of ruleRows) {
    if (!rules.includes(rule)) {
        errors.push(`docs/TEST-INVENTORY.md: "Rules and their tests" has a row for "${rule}", which is not a rule of FOR-AGENTS.md's "Working well"`);
    }
    if (!/^(advice|gap)\b/.test(tests) && !named.test(tests)) {
        errors.push(`docs/TEST-INVENTORY.md: the rule "${rule}" names no test, and is not marked advice or gap`);
    }
}

return {
    errors: [...new Set(errors)],
    summary: `test-inventory: ${rows.size} matrix rows, ${rules.length} rules, ${phpTests.size} PHPUnit classes checked; ${specFiles.length} specs and ${testHostPhpTests.length} test-host PHPUnit classes cited`,
};
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? '').href) {
    const { errors, summary } = validateTestInventory(root);
    if (errors.length > 0) {
        console.error(errors.join('\n'));
        process.exit(1);
    }
    console.log(summary);
}
