#!/usr/bin/env node
// Writes the website and agent-facing lists of recipes from docs/RECIPES.md's tables (the row a person reads is the line an agent
// reads), checked against the directories holding a manifest.json, so a recipe cannot be left out or listed twice:
//
// - llms.txt (https://llmstxt.org/): the kit's pages for agents, one line each, linked as raw markdown. It describes a
//   published release, never a branch: the version of CHANGELOG.md's latest
//   `## [X.Y.Z]` heading, the tag release.yml puts on the commit that adds the heading. On that commit, before the tag
//   exists, it is written from the working tree with its links at the version; once the tag exists, it is the tag's own
//   llms.txt, so work merged since (a recipe not released yet) never appears in it. The tags must be fetched.
// - FOR-AGENTS.md, *Which recipe*: the table between the `recipes:start` and `recipes:end` comments.
// - INSTALL.md and SECURITY.md: the companion-package table and list between `companions:start` and `companions:end`,
//   rendered from tools/companions.json.
// - website/resources/recipe-categories.json: the current checkout’s categories and recipe names, in display order.
// - Each recipe README: the published catalog link and revision installation guide link beside its Toolkit installation directive.
//
// It also checks that FOR-AGENTS.md and docs/PROJECT-AGENTS-SNIPPET.md name only recipes that exist
// (`ux:install <name>`, `<name>/README.md` links).
//
//   node tools/llms-txt.mjs           # writes the release index, agent table, companion sections, website categories and recipe source notes
//   node tools/llms-txt.mjs --check   # compares every generated file and validates the sources (CI)
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { kitIdentity } from './kit-identity.mjs';
import {
    loadCompanions,
    renderInstallCompanionsBlock,
    renderLlmsCompanionsLines,
    renderSecurityCompanionsBlock,
    replaceMarkedBlock,
} from './lib/companions.mjs';
import { REPO_ROOT as root, listRecipes } from './lib/kit.mjs';
import { loadOntology, renderLlmsOntologyLines } from './lib/ontology.mjs';
const read = (path) => readFileSync(join(root, path), 'utf8');
// table text as plain markdown: links keep their text, the ✦ marker goes
const plain = (text) => text.replace(/\[([^\]]+)\]\([^)]+\)/g, '$1').replace(/\s*✦\s*/g, ' ').trim();
const errors = [];

// The release the links name: CHANGELOG.md's latest `## [X.Y.Z]` heading (its versions come newest first, after
// `## [Unreleased]`), never a branch
const changelog = read('CHANGELOG.md');
const ref = changelog.match(/^## \[(\d+\.\d+\.\d+)\]/m)?.[1];
if (!ref) {
    console.error('CHANGELOG.md has no `## [X.Y.Z]` heading: no release for the links.');
    process.exit(1);
}
// once the release is tagged, its llms.txt is the one the tag holds
const tagged = spawnSync('git', ['-C', root, 'show', `refs/tags/${ref}:llms.txt`], { encoding: 'utf8' });
const released = tagged.status === 0 ? tagged.stdout : null;
const manifest = JSON.parse(read('manifest.json'));
// the kit's name and repository: manifest.json's name and homepage (tools/kit-identity.mjs)
const kit = kitIdentity(manifest);
const raw = kit.raw(ref);
const recipes = listRecipes(root);

// docs/RECIPES.md: each "## Group" heading, then rows "| [`name`](../name/README.md) … | description |"
const groups = [];
for (const line of read('docs/RECIPES.md').split('\n')) {
    const heading = line.match(/^## (.+)$/);
    if (heading) {
        groups.push({ title: plain(heading[1]), rows: [] });
        continue;
    }
    const row = line.match(/^\| \[`([a-z0-9-]+)`\]\((?:\.\.\/)?\1\/README\.md\)[^|]*\| (.+) \|$/);
    if (row && groups.length > 0) {
        groups.at(-1).rows.push({ name: row[1], description: row[2].trim() });
    }
}

const listed = groups.flatMap((group) => group.rows.map((row) => row.name));
const missing = recipes.filter((name) => !listed.includes(name));
const unknown = listed.filter((name) => !recipes.includes(name));
const twice = listed.filter((name, index) => listed.indexOf(name) !== index);
if (missing.length || unknown.length || twice.length) {
    console.error('docs/RECIPES.md\'s recipe tables do not match the recipe directories:');
    for (const [label, names] of [['missing', missing], ['not a recipe', unknown], ['listed twice', twice]]) {
        if (names.length) {
            console.error(`  ${label}: ${names.join(', ')}`);
        }
    }
    process.exit(1);
}
// a recipe ships when its directory has a manifest.json and docs/RECIPES.md lists it
const ships = (name) => recipes.includes(name) && listed.includes(name);

// --- llms.txt
const guides = Object.values(JSON.parse(read('website/resources/guides.json')));
const guideSections = Map.groupBy(guides, (guide) => guide.section ?? 'Guides');
const lines = [
    `# ${kit.name}`,
    '',
    `> ${manifest.description}`,
    '',
    `The UXor Symfony UX Toolkit supplies recipes that copy source files directly into your Symfony application. Each recipe documents its use and any component API.`,
    '',
    `The links below point at release \`${ref}\`, the version this file was written for: install recipes directly with \`--kit=${kit.homepage}:${ref}\` (zero dev companion packages) or start with an optional \`require-dev\` companion package listed below.`,
    '',
    '## Start here',
    '',
    ...Array.from(guideSections, ([section, entries]) => [
        `### ${section}`, '',
        ...entries.map(({ title, file, description }) => `- [${title}](${raw}/${file}): ${description}`),
        '',
    ]).flat(),
    '### Repository and agent references',
    '',
    `- [For agents](${raw}/FOR-AGENTS.md): use UXor in the selected Symfony application`,
    `- [Project agents snippet](${raw}/docs/PROJECT-AGENTS-SNIPPET.md): optional application guidance when existing project or package-managed instructions need a short UXor entry`,
    `- [README](${raw}/README.md): what the kit is, how to install it, requirements`,
    `- [Recipes](${raw}/docs/RECIPES.md): every recipe, one line each`,
    '',
];
for (const group of groups) {
    lines.push(`## ${group.title}`, '');
    for (const row of group.rows) {
        lines.push(`- [${row.name}](${raw}/${row.name}/README.md): ${plain(row.description)}`);
    }
    lines.push('');
}
const companions = existsSync(join(root, 'tools/companions.json')) ? loadCompanions(root) : null;
const ontology = existsSync(join(root, 'tools/ontology.json')) ? loadOntology(root) : null;
const optionalDocs = [
    ...(!guides.some((guide) => guide.file === 'CHANGELOG.md') ? [`- [Changelog](${raw}/CHANGELOG.md): what each version changes`] : []),
    `- [Security](${raw}/SECURITY.md): reporting a vulnerability`,
    ...(ontology ? [`- [Ontology](${raw}/docs/ONTOLOGY.md): canonical project terms, boundaries, relationships, and retired vocabulary`] : []),
    `- [Contributing](${raw}/CONTRIBUTING.md): developing the kit: project boundaries, conventions and checks`,
];
lines.push(
    ...renderLlmsCompanionsLines(companions, `${raw}/INSTALL.md#optional-companion-packages`),
    ...renderLlmsOntologyLines(ontology, `${raw}/docs/ONTOLOGY.md`),
    '## Optional',
    '',
    ...optionalDocs,
    '',
);
const llms = released ?? lines.join('\n');

// --- FOR-AGENTS.md, *Which recipe*: one table per group, as docs/RECIPES.md has them (without the ✦)
const start = '<!-- recipes:start: written by tools/llms-txt.mjs from docs/RECIPES.md\'s tables; edit those, then run it -->';
const end = '<!-- recipes:end -->';
const table = [start];
for (const group of groups) {
    table.push('', `**${group.title}**`, '', '| Install | What it is |', '|---|---|');
    for (const row of group.rows) {
        table.push(`| [\`${row.name}\`](${row.name}/README.md) | ${row.description} |`);
    }
}
table.push('', end);
const forAgents = read('FOR-AGENTS.md');
let forAgentsOutput;
try {
    forAgentsOutput = replaceMarkedBlock(forAgents, 'recipes', table.join('\n'), 'FOR-AGENTS.md');
} catch (error) {
    console.error(`${error.message} Put them where the recipe table goes.`);
    process.exit(1);
}

// --- the agent pages name only recipes that exist
for (const path of ['FOR-AGENTS.md', 'docs/PROJECT-AGENTS-SNIPPET.md']) {
    const text = read(path);
    const named = [
        ...[...text.matchAll(/ux:install ([a-z0-9][a-z0-9-]*)/g)].map((match) => match[1]),
        ...[...text.matchAll(/\]\(([a-z0-9][a-z0-9-]*)\/README\.md/g)].map((match) => match[1]),
    ];
    for (const name of new Set(named)) {
        if (!ships(name)) {
            errors.push(`${path} names \`${name}\`, which is not a recipe (no ${name}/manifest.json, or not in docs/RECIPES.md's tables).`);
        }
    }
}

// --- write or check
const categories = groups.filter(({ rows }) => rows.length).map(({ title, rows }) => ({
    title: title.replaceAll('`', ''),
    recipes: rows.map(({ name }) => name),
}));
const outputs = [
    ['llms.txt', llms],
    ['FOR-AGENTS.md', forAgentsOutput],
    ['website/resources/recipe-categories.json', JSON.stringify(categories, null, 2) + '\n'],
];
for (const recipe of recipes) {
    const path = `${recipe}/README.md`;
    const current = read(path);
    // The website replaces the directive with release-specific instructions. GitHub and offline readers see the README.
    const installation = /^::: installation[ \t]*(?=\r?$)(?:(\r?\n)\1[^\r\n]* <!-- recipe-source-note -->(?=\r?$))?/gm;
    if ([...current.matchAll(installation)].length !== 1) {
        errors.push(`${path}: expected one Toolkit installation directive for the published recipe link.`);
        continue;
    }
    const newline = current.match(/\r?\n/)?.[0] ?? '\n';
    const note = `[Find this recipe in the latest published catalog](${kit.pages}?recipe=${recipe}#recipes). To install \`${recipe}\` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->`;
    outputs.push([path, current.replace(installation, `::: installation${newline}${newline}${note}`)]);
}
// Shipped kit entry docs (README.md, INSTALL.md) keep repository links pinned to the release ref, never moving refs.
// When tools/companions.json is present, INSTALL.md and SECURITY.md also render their companion sections from it.
const escapeRegex = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const repoBlobRef = new RegExp(`(${escapeRegex(kit.homepage)}/blob/)(?:\\d+\\.\\d+\\.\\d+|main|master|dev|HEAD)(/)`, 'g');
for (const entryDoc of ['README.md', 'INSTALL.md']) {
    if (!existsSync(join(root, entryDoc))) {
        continue;
    }
    let next = read(entryDoc).replace(repoBlobRef, `$1${ref}$2`);
    if (entryDoc === 'INSTALL.md' && companions && next.includes('<!-- companions:start')) {
        next = replaceMarkedBlock(next, 'companions', renderInstallCompanionsBlock(companions), 'INSTALL.md');
    } else if (entryDoc === 'INSTALL.md' && companions && /^## Optional companion packages$/m.test(next)) {
        errors.push('INSTALL.md has "## Optional companion packages" without "<!-- companions:start" … "<!-- companions:end -->" markers.');
    }
    outputs.push([entryDoc, next]);
}
if (companions && existsSync(join(root, 'SECURITY.md'))) {
    const current = read('SECURITY.md');
    if (current.includes('<!-- companions:start')) {
        outputs.push(['SECURITY.md', replaceMarkedBlock(current, 'companions', renderSecurityCompanionsBlock(companions), 'SECURITY.md')]);
    } else if (/^## Companion packages$/m.test(current)) {
        errors.push('SECURITY.md has "## Companion packages" without "<!-- companions:start" … "<!-- companions:end -->" markers.');
    }
}
if (process.argv.includes('--check')) {
    for (const [path, output] of outputs) {
        const current = existsSync(join(root, path)) ? read(path) : '';
        if (current !== output) {
            errors.push(`${path} is stale: run \`node tools/llms-txt.mjs\` (with the release tags fetched: git fetch --tags) and commit the result.`);
        }
    }
    if (errors.length) {
        errors.forEach((error) => console.error(error));
        process.exit(1);
    }
    console.log(`Website categories, recipe source notes, llms.txt and FOR-AGENTS.md are up to date (${listed.length} recipes, llms.txt ${released ? `as tag ${ref} holds it` : `links at ${ref}`}).`);
} else {
    for (const [path, output] of outputs) {
        const file = join(root, path);
        mkdirSync(dirname(file), { recursive: true });
        writeFileSync(file, output);
    }
    errors.forEach((error) => console.error(error));
    console.log(`Wrote website categories, recipe source notes, llms.txt and FOR-AGENTS.md (${listed.length} recipes, llms.txt ${released ? `as tag ${ref} holds it` : `links at ${ref}`}).`);
    process.exit(errors.length ? 1 : 0);
}
