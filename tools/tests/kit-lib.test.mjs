// Unit tests for shared repository helpers in tools/lib/ (kit.mjs, markdown.mjs, companions.mjs).
// Run: node --test tools/tests/kit-lib.test.mjs
import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { listMarkdownFiles, listRecipeFiles, listRecipes, walkFiles } from '../lib/kit.mjs';
import { brokenRelativeMarkdownLinks, githubHeadingSlugs, scanMarkdown, stripInlineCode } from '../lib/markdown.mjs';
import { loadCompanions, replaceMarkedBlock } from '../lib/companions.mjs';

function makeTree(t, files) {
    const dir = mkdtempSync(join(tmpdir(), 'kit-lib-'));
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    for (const [rel, content] of Object.entries(files)) {
        const full = join(dir, rel);
        mkdirSync(dirname(full), { recursive: true });
        writeFileSync(full, content);
    }
    return dir;
}

test('kit discovery finds sorted recipes, markdown outside ignored dirs, and recipe subtrees', (t) => {
    const dir = makeTree(t, {
        'README.md': '# Kit\n',
        'docs/GUIDE.md': '# Guide\n',
        '.github/PULL_REQUEST_TEMPLATE.md': '# PR\n',
        '.hidden/ignored.md': '# Hidden\n',
        'test-host/README.md': '# Test host\n',
        'node_modules/pkg/README.md': '# Dep\n',
        'zeta/manifest.json': '{}',
        'zeta/templates/Zeta.html.twig': '<div />\n',
        'alpha/manifest.json': '{}',
        'alpha/templates/Alpha.html.twig': '<div />\n',
        'alpha/assets/lib/util.js': 'export const x = 1;\n',
        'not-a-recipe/templates/Other.html.twig': '<div />\n',
    });

    assert.deepEqual(listRecipes(dir), ['alpha', 'zeta']);
    assert.deepEqual(listMarkdownFiles(dir), ['.github/PULL_REQUEST_TEMPLATE.md', 'README.md', 'docs/GUIDE.md']);
    assert.deepEqual(listRecipeFiles(dir, 'templates', (p) => p.endsWith('.twig')), [
        'alpha/templates/Alpha.html.twig',
        'zeta/templates/Zeta.html.twig',
    ]);
    assert.deepEqual(walkFiles(dir, 'missing/dir'), []);
});

test('markdown helpers scan CommonMark fences, compute GitHub heading slugs, and catch broken links/anchors', () => {
    const prose = [];
    const blocks = [];
    scanMarkdown([
        '# Heading One',
        'Text with `inline` code',
        '```twig',
        '<div />',
        '```',
        '```twig do-not',
        '<div onclick="x" />',
        '```',
        '````markdown',
        '## Ignored inner prose',
        '```html',
        '<span>nested</span>',
        '```',
        '````',
    ].join('\n'), {
        onProseLine: (line, num) => prose.push([num, stripInlineCode(line)]),
        onCodeBlock: (block) => blocks.push([block.startLine, block.text]),
    });

    assert.deepEqual(prose, [[1, '# Heading One'], [2, 'Text with  code']]);
    assert.deepEqual(blocks, [[4, '<div />'], [12, '<span>nested</span>']]);

    const slugs = githubHeadingSlugs('# `Code` & **Title**\n## Repeat\n## Repeat\n## <Tag> Text\n');
    assert.ok(slugs.has('code-title'));
    assert.ok(slugs.has('repeat'));
    assert.ok(slugs.has('repeat-1'));
    assert.ok(slugs.has('text'));

    const docs = new Map([
        ['README.md', '[ok](docs/A.md#intro) [bad-file](docs/B.md) [bad-anchor](docs/A.md#nope)\n'],
        ['docs/A.md', '# Intro\n'],
    ]);
    const broken = brokenRelativeMarkdownLinks(docs, {
        fileExists: (p) => docs.has(p),
        readFile: (p) => docs.get(p) ?? '',
    });
    assert.equal(broken.length, 2);
    assert.match(broken[0], /missing target docs\/B\.md/);
    assert.match(broken[1], /missing anchor #nope in docs\/A\.md/);
});

test('companions loader derives canonical URLs and compiles provenance regexes', (t) => {
    const dir = makeTree(t, {
        'tools/companions.json': JSON.stringify([
            {
                packageName: 'example/tool',
                repo: 'example/tool-repo',
                provenancePatterns: ['foo\\s+bar'],
            },
        ]),
    });
    const [entry] = loadCompanions(dir);
    assert.equal(entry.sourceUrl, 'https://github.com/example/tool-repo');
    assert.equal(entry.packagistUrl, 'https://packagist.org/packages/example/tool');
    assert.equal(entry.securityUrl, 'https://github.com/example/tool-repo/security/advisories/new');
    assert.equal(entry.provenanceFields[0].test('foo   bar'), true);

    assert.equal(
        replaceMarkedBlock('a\n<!-- x:start note -->\nold\n<!-- x:end -->\nb', 'x', '<!-- x:start -->\nnew\n<!-- x:end -->', 'f.md'),
        'a\n<!-- x:start -->\nnew\n<!-- x:end -->\nb',
    );
    assert.throws(() => replaceMarkedBlock('no markers', 'x', 'new', 'f.md'), /f\.md has no/);
});
