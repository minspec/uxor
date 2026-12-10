#!/usr/bin/env node
// Fails when the repository's markdown teaches what the kit exists to prevent. In every code block of every
// markdown file (outside test-host/), and in the prose outside inline code, it looks for:
//
// - palette colors: a color utility (`bg-`, `text-`, `border-`, `ring-`, `fill-`…) naming a color of Tailwind's
//   palette (tools/contrast/tailwind-palette.json, as tools/contrast/check.mjs reads it) that is not one of the theme's roles
//   (theme/assets/styles/uxor.css): `bg-blue-700` and `text-white` fail, `bg-brand`, `text-fg-danger-strong` and `text-fg-on-brand` pass;
// - `dark:` color overrides (`dark:bg-…`, `dark:text-…`): the roles already switch with the theme;
// - inline event handlers (`onclick="…"`, any `on…=` attribute) and `style="…"` attributes.
//
// The recipes' templates (`<recipe>/templates/**/*.twig`) are checked for palette colors too, every line: a recipe
// colors through the roles, text on a solid fill through `fg-on-*`.
//
// Inline code is where the rules quote what they forbid ("never `bg-blue-700`"), so it is not read. A code block
// that shows what not to do says so in its info string, after the language: ```` ```twig do-not ````. A
// `markdown` block is read as a document of its own (its code blocks are checked, its prose is not).
//
//   node tools/docs-lint.mjs            # every markdown file and recipe template
//   node tools/docs-lint.mjs a.md b.md  # these files only (a .twig file is read as a template)
import { existsSync, readFileSync } from 'node:fs';
import { join, relative } from 'node:path';
import { REPO_ROOT as root, listMarkdownFiles, listRecipeFiles } from './lib/kit.mjs';
import { scanMarkdown, stripInlineCode } from './lib/markdown.mjs';

const colors = (css) => new Set([...css.matchAll(/--color-([\w-]+)\s*:/g)].map((match) => match[1]));
const roles = colors(readFileSync(join(root, 'theme/assets/styles/uxor.css'), 'utf8'));
const paletteColors = Object.keys(JSON.parse(readFileSync(join(root, 'tools/contrast/tailwind-palette.json'), 'utf8')).colors)
    .map((key) => key.replace(/^color-/, ''));
const palette = paletteColors
    .filter((name) => !roles.has(name))
    // longest first, so `blue-700` is matched before a shorter name could be
    .sort((a, b) => b.length - a.length);
const utilities = 'bg|text|border(?:-[trblxyse])?|ring(?:-offset)?|outline|divide|fill|stroke|from|via|to|decoration|accent|caret|shadow|inset-shadow|placeholder';

const paletteRule = ['palette color, use a theme role', new RegExp(`(?<![\\w-])(?:[\\w-]+:)*(?:${utilities})-(?:${palette.join('|')})(?:/\\d+)?(?![\\w-])`)];
const rules = [
    paletteRule,
    ['dark: color override, roles switch with the theme', new RegExp(`(?<![\\w-])dark:(?:${utilities})-`)],
    ['inline event handler, use a Stimulus action', /(?<![\w.$-])on[a-zA-Z]{3,}\s*=\s*["'{]/],
    ['style attribute, use classes', /(?<![\w.$-])style\s*=\s*["'{]/],
];

const problems = [];

// text: what is checked, shown: the line as written, only: the rules to apply
function check(file, line, text, shown = text, only = rules) {
    for (const [label, pattern] of only) {
        const found = [...new Set([...text.matchAll(new RegExp(pattern, 'g'))].map((match) => match[0].trim()))];
        if (found.length) {
            problems.push(`${file}:${line}: ${label} (${found.join(', ')}): ${shown.trim().slice(0, 120)}`);
        }
    }
}

function scan(file, markdown) {
    scanMarkdown(markdown, {
        onProseLine(line, lineNumber) {
            check(file, lineNumber, stripInlineCode(line), line);
        },
        onCodeBlock({ lines, startLine }) {
            lines.forEach((text, index) => check(file, startLine + index, text));
        },
    });
}

const files = process.argv.length > 2
    ? process.argv.slice(2).map((path) => relative(root, join(process.cwd(), path)))
    : [...listMarkdownFiles(root), ...listRecipeFiles(root, 'templates', (path) => path.endsWith('.twig'))];
for (const file of files.sort()) {
    if (!existsSync(join(root, file))) {
        continue;
    }
    const content = readFileSync(join(root, file), 'utf8');
    if (file.endsWith('.twig')) {
        content.split('\n').forEach((text, index) => check(file, index + 1, text, text, [paletteRule]));
    } else {
        scan(file, content);
    }
}

if (problems.length) {
    console.error(problems.join('\n'));
    console.error(`\n${problems.length} problem(s). Fix the template or the example, or mark a block that shows what not to do with \`do-not\` after its language (CONTRIBUTING.md, *Docs*).`);
    process.exit(1);
}
const templates = files.filter((file) => file.endsWith('.twig')).length;
console.log(`docs-lint: ${files.length - templates} markdown files teach no palette color, dark: override or inline handler or style; ${templates} recipe templates use no palette color.`);
