// Shared loader and documentation renderer for tools/companions.json.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { REPO_ROOT } from './kit.mjs';

/**
 * Load declarative companion metadata from `tools/companions.json`, deriving canonical URLs and compiling
 * provenance regex patterns once.
 */
export function loadCompanions(root = REPO_ROOT) {
    const raw = JSON.parse(readFileSync(join(root, 'tools/companions.json'), 'utf8'));
    if (!Array.isArray(raw)) {
        throw new Error('tools/companions.json must contain a JSON array.');
    }
    return raw.map((entry) => ({
        ...entry,
        sourceUrl: `https://github.com/${entry.repo}`,
        packagistUrl: `https://packagist.org/packages/${entry.packageName}`,
        securityUrl: `https://github.com/${entry.repo}/security/advisories/new`,
        provenanceFields: (entry.provenancePatterns ?? []).map((pattern) => new RegExp(pattern)),
    }));
}

/** Replace a `<!-- <name>:start ... -->` ... `<!-- <name>:end -->` block inside a Markdown document. */
export function replaceMarkedBlock(markdown, markerName, content, filePath) {
    const startToken = `<!-- ${markerName}:start`;
    const endToken = `<!-- ${markerName}:end -->`;
    const from = markdown.indexOf(startToken);
    const to = markdown.indexOf(endToken);
    if (from < 0 || to < from) {
        throw new Error(`${filePath} has no "${startToken}" … "${endToken}" pair.`);
    }
    return markdown.slice(0, from) + content + markdown.slice(to + endToken.length);
}

function interpolateSummary(entry) {
    let summary = entry.installSummary ?? '';
    if (entry.bundledReference) {
        summary = summary
            .replaceAll('{{kitRef}}', entry.bundledReference.kitRef)
            .replaceAll('{{inputsSha256}}', entry.bundledReference.inputsSha256);
    }
    return summary;
}

/** Render the Markdown table block for `INSTALL.md` (`## Optional companion packages`). */
export function renderInstallCompanionsBlock(companions) {
    const lines = [
        '<!-- companions:start: written by tools/llms-txt.mjs from tools/companions.json; edit that file, then run it -->',
        '| Package | Canonical source &amp; registry | Private security disclosure | Type, compatibility &amp; provenance |',
        '| --- | --- | --- | --- |',
    ];
    for (const entry of companions) {
        const details = `Composer \`${entry.composerType}\` (${entry.installQualifier}). Tested on ${entry.testedCompatibility}. ${interpolateSummary(entry)}`;
        lines.push(
            `| \`${entry.packageName}\` | [${entry.repo}](${entry.sourceUrl}) · [Packagist](${entry.packagistUrl}) | [Report privately](${entry.securityUrl}) | ${details} |`,
        );
    }
    lines.push('<!-- companions:end -->');
    return lines.join('\n');
}

/** Render the Markdown bullet list block for `SECURITY.md` (`## Companion packages`). */
export function renderSecurityCompanionsBlock(companions) {
    const lines = [
        '<!-- companions:start: written by tools/llms-txt.mjs from tools/companions.json; edit that file, then run it -->',
    ];
    for (const entry of companions) {
        lines.push(
            `- **\`${entry.packageName}\`** ([\`${entry.repo}\`](${entry.sourceUrl}), [Packagist](${entry.packagistUrl})) — Composer \`${entry.composerType}\` ${entry.securitySummary}. Report vulnerabilities privately at <${entry.securityUrl}>.`,
        );
    }
    lines.push('<!-- companions:end -->');
    return lines.join('\n');
}
