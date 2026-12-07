#!/usr/bin/env node
// Validate tools/ontology.json, enforce retired-term bans across tracked files, and generate/check docs/ONTOLOGY.md.
//
//   node tools/ontology.mjs --check   # validate ontology, scan tracked files, verify docs/ONTOLOGY.md is up to date
//   node tools/ontology.mjs --write   # validate ontology and regenerate docs/ONTOLOGY.md
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { REPO_ROOT as root } from './lib/kit.mjs';
import { loadOntology, renderOntologyDoc, scanRepository, validateOntology } from './lib/ontology.mjs';

const args = new Set(process.argv.slice(2));
const checkOnly = args.has('--check');
const writeMode = args.has('--write');

if (checkOnly === writeMode) {
    console.error('Usage: node tools/ontology.mjs <--check | --write>');
    process.exit(2);
}

const ontology = loadOntology(root);
const schemaProblems = validateOntology(ontology, root);
if (schemaProblems.length) {
    console.error('Ontology validation failed:');
    for (const problem of schemaProblems) {
        console.error(`  - ${problem}`);
    }
    process.exit(1);
}

const docPath = join(root, 'docs/ONTOLOGY.md');
const rendered = renderOntologyDoc(ontology);

if (writeMode) {
    mkdirSync(dirname(docPath), { recursive: true });
    writeFileSync(docPath, rendered);
    console.log(`Wrote docs/ONTOLOGY.md (${ontology.boundaries.length} boundaries, ${ontology.terms.length} terms, ${ontology.banned.length} banned rules).`);
    process.exit(0);
}

const errors = [];
if (!existsSync(docPath) || readFileSync(docPath, 'utf8') !== rendered) {
    errors.push('docs/ONTOLOGY.md is out of date; run `node tools/ontology.mjs --write`.');
}

const findings = scanRepository(ontology, root);
for (const finding of findings) {
    errors.push(
        `${finding.file}:${finding.line}: banned term "${finding.match}" (${finding.ruleId}) — use ${finding.replacement}. ${finding.reason}`,
    );
}

if (errors.length) {
    console.error(`Ontology check failed (${errors.length} issue(s)):`);
    for (const error of errors) {
        console.error(`  - ${error}`);
    }
    process.exit(1);
}

console.log(
    `Ontology verified (${ontology.boundaries.length} boundaries, ${ontology.terms.length} terms, ${ontology.banned.length} banned rules; 0 violations).`,
);
