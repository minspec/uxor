// Unit and live-repository tests for tools/ontology.json, tools/lib/ontology.mjs, and tools/ontology.mjs.
// Run: node --test tools/tests/ontology.test.mjs
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { REPO_ROOT as root } from '../lib/kit.mjs';
import {
    loadOntology,
    matchesPathPattern,
    renderLlmsOntologyLines,
    renderOntologyDoc,
    scanRepository,
    validateOntology,
} from '../lib/ontology.mjs';

function makeFixture(t) {
    const dir = mkdtempSync(join(tmpdir(), 'uxor-ontology-'));
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    const write = (rel, content) => {
        const full = join(dir, rel);
        mkdirSync(dirname(full), { recursive: true });
        writeFileSync(full, content);
    };
    write('manifest.json', '{}');
    write('test-host/README.md', '# Test host\n');
    write('website/index.html', '<h1>Docs</h1>\n');
    const ontology = {
        version: 1,
        authority: 'Maintainers',
        stabilityRule: 'Low-entropy carrier: change only by dedicated maintainer-ratified amendment.',
        amendmentRule: 'Edit tools/ontology.json and regenerate docs/ONTOLOGY.md.',
        boundaries: [
            { id: 'kit-vs-host', title: 'Kit vs. test host', rule: 'Keep kit and test host separate.', public: true },
        ],
        terms: [
            {
                id: 'kit',
                term: 'UXor kit',
                kind: 'deliverable',
                public: true,
                location: 'manifest.json',
                inKitArchive: true,
                definition: 'The shipped kit.',
                aliases: ['kit'],
                relations: [{ type: 'verified_by', target: 'test-host' }],
                not: [{ prior: 'internal test harness', use: 'test-host' }],
            },
            {
                id: 'test-host',
                term: 'test host',
                kind: 'internal',
                public: false,
                location: 'test-host',
                inKitArchive: false,
                definition: 'Internal fixture host.',
                aliases: [],
                relations: [{ type: 'verifies', target: 'kit' }],
                not: [{ prior: 'the shipped kit', use: 'kit' }],
            },
            {
                id: 'website',
                term: 'documentation website',
                kind: 'deliverable',
                public: true,
                location: 'website',
                inKitArchive: false,
                definition: 'Static documentation website.',
                aliases: [],
                relations: [{ type: 'documents', target: 'kit' }],
                not: [{ prior: 'dynamic host', use: 'test-host' }],
            },
        ],
        banned: [
            {
                id: 'legacy-demo-dir',
                term: 'demo/',
                pattern: '(?:^|[\\s(`\'\"/])demo/',
                flags: '',
                use: 'test-host',
                reason: 'Collides with public demo app.',
                allowPaths: ['fixtures/older/**'],
                allowPatterns: ['https://example\\.invalid/demo/'],
            },
            {
                id: 'legacy-gallery',
                term: 'gallery',
                pattern: '\\bgallery\\b',
                flags: 'i',
                use: 'website',
                reason: 'Use documentation website.',
                allowPaths: [],
                allowPatterns: [],
            },
        ],
        exemptPaths: ['CHANGELOG.md', 'docs/ONTOLOGY.md'],
    };
    return { dir, write, ontology };
}

test('matchesPathPattern handles exact paths, directory prefixes, and recursive globs', () => {
    assert.equal(matchesPathPattern('CHANGELOG.md', 'CHANGELOG.md'), true);
    assert.equal(matchesPathPattern('docs/CHANGELOG.md', 'CHANGELOG.md'), false);
    assert.equal(matchesPathPattern('fixtures/older/a/b.html', 'fixtures/older/**'), true);
    assert.equal(matchesPathPattern('fixtures/other/b.html', 'fixtures/older/**'), false);
    assert.equal(matchesPathPattern('fixtures/older/a.html', 'fixtures/older/'), true);
});

test('validateOntology catches missing locations, broken relations, bad anti-definitions, and canonical/banned collisions', (t) => {
    const { dir, ontology } = makeFixture(t);
    assert.deepEqual(validateOntology(ontology, dir), []);

    const missingStability = structuredClone(ontology);
    missingStability.stabilityRule = '';
    assert.match(validateOntology(missingStability, dir).join('\n'), /missing non-empty "stabilityRule"/);

    const broken = structuredClone(ontology);
    broken.terms[0].location = 'does/not/exist.json';
    broken.terms[0].relations.push({ type: 'verifies', target: 'nonexistent-term' });
    broken.terms[0].relations.push({ type: 'loops', target: 'kit' });
    broken.terms[0].not.push({ prior: 'bad redirect', use: 'unknown-target' });
    broken.terms[2].aliases = ['gallery'];

    const problems = validateOntology(broken, dir).join('\n');
    assert.match(problems, /local location "does\/not\/exist\.json" does not exist/);
    assert.match(problems, /points to unknown term "nonexistent-term"/);
    assert.match(problems, /must not self-reference "kit"/);
    assert.match(problems, /anti-definition redirect "unknown-target" is not a canonical term id/);
    assert.match(problems, /alias "gallery" collides with banned rule "legacy-gallery"/);
});

test('scanRepository flags banned terms and respects exemptPaths, allowPaths, and allowPatterns', (t) => {
    const { dir, write, ontology } = makeFixture(t);
    write('src/clean.md', 'See test-host/ and https://example.invalid/demo/page.\n');
    write('src/bad.md', 'Run cd demo/ and open the gallery.\n');
    write('fixtures/older/legacy.html', '<a href="/demo/old">Old</a>\n');
    write('CHANGELOG.md', 'Renamed demo/ and gallery.\n');

    const findings = scanRepository(ontology, dir, [
        'src/clean.md',
        'src/bad.md',
        'fixtures/older/legacy.html',
        'CHANGELOG.md',
    ]);
    assert.equal(findings.length, 2);
    assert.deepEqual(
        findings.map((f) => [f.file, f.line, f.ruleId]),
        [
            ['src/bad.md', 1, 'legacy-demo-dir'],
            ['src/bad.md', 1, 'legacy-gallery'],
        ],
    );
});

test('renderOntologyDoc and renderLlmsOntologyLines render deterministic docs and filter internal terms from public output', (t) => {
    const { ontology } = makeFixture(t);
    const doc = renderOntologyDoc(ontology);
    assert.match(doc, /<!-- Generated from tools\/ontology\.json/);
    assert.match(doc, /\*\*Stability:\*\* Low-entropy carrier:/);
    assert.match(doc, /Specimen rule:/);
    assert.match(doc, /### test-host/);
    assert.match(doc, /\| demo\/ \| \[test host\]\(#test-host\) \|/);

    const llms = renderLlmsOntologyLines(ontology, 'https://example.invalid/docs/ONTOLOGY.md').join('\n');
    assert.match(llms, /## Terminology and boundaries/);
    assert.match(llms, /\*\*UXor kit\*\* \(`kit`, ships in kit archive\)/);
    assert.match(llms, /\*\*documentation website\*\* \(`website`, outside kit archive\)/);
    assert.doesNotMatch(llms, /\*\*test host\*\* \(`test-host`/);
});

test('live repository ontology passes validation, banned-term scan, and docs/ONTOLOGY.md freshness check', () => {
    const ontology = loadOntology(root);
    assert.deepEqual(validateOntology(ontology, root), []);
    assert.equal(readFileSync(join(root, 'docs/ONTOLOGY.md'), 'utf8'), renderOntologyDoc(ontology));
    assert.deepEqual(scanRepository(ontology, root), []);

    const out = execFileSync('node', ['tools/ontology.mjs', '--check'], { cwd: root, encoding: 'utf8' });
    assert.match(out, /Ontology verified/);
});
