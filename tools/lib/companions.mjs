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
    return raw.map((entry) => {
        const docsUrl = entry.docsUrl ? (entry.docsUrl.endsWith('/') ? entry.docsUrl : `${entry.docsUrl}/`) : null;
        return {
            ...entry,
            title: entry.title ?? entry.packageName,
            docsUrl,
            llmsUrl: docsUrl ? `${docsUrl}llms.txt` : null,
            llmsFullUrl: docsUrl ? `${docsUrl}llms-full.txt` : null,
            links: docsUrl
                ? (entry.docsLinks ?? []).map(({ label, path }) => ({ label, url: `${docsUrl}${path}` }))
                : [],
            sourceUrl: `https://github.com/${entry.repo}`,
            packagistUrl: `https://packagist.org/packages/${entry.packageName}`,
            securityUrl: `https://github.com/${entry.repo}/security/advisories/new`,
            provenanceFields: (entry.provenancePatterns ?? []).map((pattern) => new RegExp(pattern)),
        };
    });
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

/** Render the Markdown table and documentation links block for `INSTALL.md` (`## Optional companion packages`). */
export function renderInstallCompanionsBlock(companions) {
    const lines = [
        '<!-- companions:start: written by tools/llms-txt.mjs from tools/companions.json; edit that file, then run it -->',
        '| Package | Canonical docs, source &amp; registry | Private security disclosure | Type, compatibility &amp; provenance |',
        '| --- | --- | --- | --- |',
    ];
    for (const entry of companions) {
        const sourceLinks = [
            ...(entry.docsUrl ? [`[Docs](${entry.docsUrl})`] : []),
            `[${entry.repo}](${entry.sourceUrl})`,
            `[Packagist](${entry.packagistUrl})`,
        ].join(' · ');
        const details = `Composer \`${entry.composerType}\` (${entry.installQualifier}). Tested on ${entry.testedCompatibility}. ${interpolateSummary(entry)}`;
        lines.push(
            `| \`${entry.packageName}\` | ${sourceLinks} | [Report privately](${entry.securityUrl}) | ${details} |`,
        );
    }
    const guideBullets = companions
        .filter((entry) => entry.docsUrl && entry.links.length > 0)
        .map((entry) => {
            const guides = entry.links.map(({ label, url }) => `[${label}](${url})`).join(' · ');
            return `- **${entry.title}** (\`${entry.packageName}\`): ${entry.role} Guides: ${guides}.`;
        });
    if (guideBullets.length > 0) {
        lines.push('', ...guideBullets);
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

/** Render the evergreen companion-package section for `llms.txt`. */
export function renderLlmsCompanionsLines(companions, handoffUrl) {
    if (!Array.isArray(companions) || companions.length === 0) {
        return [];
    }
    const lines = [
        '## Optional companion packages',
        '',
        `Independent \`require-dev\` Composer packages with their own repositories, release schedules, and security boundaries (see [Optional companion packages](${handoffUrl})):`,
        '',
    ];
    for (const entry of companions) {
        const parts = [];
        if (entry.docsUrl) parts.push(`[Docs](${entry.docsUrl})`);
        if (entry.llmsUrl) parts.push(`[llms.txt](${entry.llmsUrl})`);
        if (entry.llmsFullUrl) parts.push(`[llms-full.txt](${entry.llmsFullUrl})`);
        parts.push(`[GitHub](${entry.sourceUrl})`, `[Packagist](${entry.packagistUrl})`);
        const lead = entry.role ?? `Composer \`${entry.composerType}\` companion package.`;
        lines.push(`- **${entry.title}** (\`${entry.packageName}\`, Composer \`${entry.composerType}\`): ${lead} ${parts.join(' · ')}`);
    }
    lines.push('');
    return lines;
}
