#!/usr/bin/env node
// Static companion-package boundary and readiness verification (read-only; never installs or executes companions).
//
// Usage:
//   node tools/check-companions.mjs            # offline structural Markdown & policy checks
//   node tools/check-companions.mjs --live     # offline checks + static pinned composer.json, Packagist & PVR checks

import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const root = fileURLToPath(new URL('../', import.meta.url));

export const COMPANION_POLICY = [
    {
        packageName: 'xormania/uxor',
        repo: 'xormania/uxor-companion',
        defaultBranch: 'main',
        pinnedSha: 'f3f6b31e05d76385892d7d74a97e0516f80cde38',
        composerType: 'library',
        expectedBins: ['bin/uxor'],
        expectedPluginClass: null,
        sourceUrl: 'https://github.com/xormania/uxor-companion',
        packagistUrl: 'https://packagist.org/packages/xormania/uxor',
        securityUrl: 'https://github.com/xormania/uxor-companion/security/advisories/new',
        provenanceFields: [/resources\/uxor\/index\.json/, /\b0\.3\.\d+\b/, /\b[0-9a-f]{40}\b/, /inputs_sha256/],
    },
    {
        packageName: 'xormania/php-xor',
        repo: 'xormania/php-xor',
        defaultBranch: 'main',
        pinnedSha: 'e79e8967c04926fe16988d61cb771734113c4ad4',
        composerType: 'composer-plugin',
        expectedBins: ['bin/php-xor', 'bin/php-xor-mago', 'bin/php-xor-browser'],
        expectedPluginClass: 'Xormania\\PhpXor\\Composer\\Plugin',
        sourceUrl: 'https://github.com/xormania/php-xor',
        packagistUrl: 'https://packagist.org/packages/xormania/php-xor',
        securityUrl: 'https://github.com/xormania/php-xor/security/advisories/new',
        provenanceFields: [/extra\.php-xor\.auto-setup:\s*false/, /--trust-project-code/],
    },
];

// Retired actionable identities that must not reappear in docs or companion manifests.
export const LEGACY_COMPANION_PATTERNS = [
    /\bxormania\/symfony-dev\b/i,
    /\bvendor\/bin\/symfony-dev(?:-[a-z0-9-]+)?\b/i,
    /\bextra\.symfony-dev\b/i,
    /\bsymfony_dev_[a-z0-9_]+\b/i,
    /https?:\/\/(?:github\.com\/xormania\/symfony-dev|packagist\.org\/packages\/xormania\/symfony-dev|xormania\.github\.io\/symfony-dev)\b/i,
];

// Narrow historical migration-history framing where naming a retired identity is non-actionable.
const MIGRATION_HISTORY_LINE_RE = /\b(?:formerly|renamed\s+from|replaced\s+by|superseded\s+by|migrated\s+from|legacy\s+name)\b/i;

// Non-instructional historical/planning documents exempt from per-file handoff-link requirements
// (they are still checked for stale version-matched claims and actionable legacy identities).
const HISTORICAL_DOC_RE = /^(?:CHANGELOG\.md|docs\/PLAN-[^/]+\.md|docs\/ROADMAP\.md)$/;

const ALLOWED_LIVE_HOSTS = new Set(['raw.githubusercontent.com', 'api.github.com', 'packagist.org']);

export function extractMarkdownTargets(markdown) {
    const urls = new Set();
    const relativeTargets = new Set();
    for (const [, angle, bare] of markdown.matchAll(/\[[^\]\n]+\]\(\s*(?:<([^>\n]+)>|([^\s)]+))\s*\)/g)) {
        const raw = (angle ?? bare).trim();
        if (/^https?:\/\//i.test(raw)) {
            try {
                urls.add(new URL(raw).href);
            } catch {
                // Ignore malformed URLs; they cannot satisfy exact URL policy checks.
            }
        } else {
            relativeTargets.add(raw);
        }
    }
    for (const [, autolink] of markdown.matchAll(/<(https?:\/\/[^>\s]+)>/g)) {
        try {
            urls.add(new URL(autolink).href);
        } catch {
            // Ignore malformed autolinks.
        }
    }
    return { urls, relativeTargets };
}

function extractSection(markdown, headingRe) {
    const lines = markdown.split(/\r?\n/);
    const start = lines.findIndex((line) => headingRe.test(line));
    if (start < 0) return null;
    const body = [];
    for (let i = start + 1; i < lines.length; i += 1) {
        if (/^##\s+/.test(lines[i])) break;
        body.push(lines[i]);
    }
    return body.join('\n');
}

export function parseInstallCompanionRows(markdown) {
    const section = extractSection(markdown, /^##\s+Optional companion packages\s*$/);
    if (section === null) return { sectionFound: false, rows: new Map(), duplicates: [] };

    const rows = new Map();
    const duplicates = [];
    for (const line of section.split(/\r?\n/)) {
        const trimmed = line.trim();
        if (!trimmed.startsWith('|') || !trimmed.endsWith('|')) continue;
        const cells = trimmed.slice(1, -1).split('|').map((cell) => cell.trim());
        if (cells.length < 4) continue;
        if (cells.every((cell) => /^:?-{3,}:?$/.test(cell))) continue;
        if (/^Package$/i.test(cells[0])) continue;
        const pkgMatch = /^`([a-z0-9._-]+\/[a-z0-9._-]+)`$/i.exec(cells[0]);
        if (!pkgMatch) continue;
        const packageName = pkgMatch[1];
        if (rows.has(packageName)) {
            duplicates.push(packageName);
            continue;
        }
        rows.set(packageName, {
            packageName,
            sourceCell: cells[1],
            securityCell: cells[2],
            detailsCell: cells.slice(3).join(' | '),
            raw: trimmed,
        });
    }
    return { sectionFound: true, rows, duplicates };
}

export function parseSecurityCompanionEntries(markdown) {
    const section = extractSection(markdown, /^##\s+Companion packages\s*$/);
    if (section === null) return { sectionFound: false, entries: new Map(), duplicates: [] };

    const entries = new Map();
    const duplicates = [];
    let current = null;
    const flush = () => {
        if (!current) return;
        const text = current.lines.join('\n');
        if (entries.has(current.packageName)) {
            duplicates.push(current.packageName);
        } else {
            entries.set(current.packageName, { packageName: current.packageName, text });
        }
        current = null;
    };

    for (const line of section.split(/\r?\n/)) {
        const itemMatch = /^-\s+\*\*`([a-z0-9._-]+\/[a-z0-9._-]+)`\*\*(.*)$/i.exec(line);
        if (itemMatch) {
            flush();
            current = { packageName: itemMatch[1], lines: [line] };
        } else if (current) {
            if (line.trim() === '' || /^-\s+/.test(line) || !/^\s+/.test(line)) {
                flush();
            } else {
                current.lines.push(line);
            }
        }
    }
    flush();

    return { sectionFound: true, entries, duplicates };
}

function legacyIdentityViolations(path, text) {
    const violations = [];
    const allowHistoricalNote = HISTORICAL_DOC_RE.test(path);
    const lines = text.split(/\r?\n/);
    for (let i = 0; i < lines.length; i += 1) {
        const line = lines[i];
        if (allowHistoricalNote && MIGRATION_HISTORY_LINE_RE.test(line)) continue;
        for (const pattern of LEGACY_COMPANION_PATTERNS) {
            const match = pattern.exec(line);
            if (match) {
                violations.push(`${path}:${i + 1} references retired companion identity ${match[0]}`);
                break;
            }
        }
    }
    return violations;
}

export function companionDocsPolicyProblems(docsByPath) {
    const problems = [];
    const install = docsByPath.get('INSTALL.md') ?? '';
    const security = docsByPath.get('SECURITY.md') ?? '';

    const parsedInstall = parseInstallCompanionRows(install);
    if (!parsedInstall.sectionFound) {
        problems.push('INSTALL.md missing "## Optional companion packages" section');
    }
    for (const dup of parsedInstall.duplicates) {
        problems.push(`INSTALL.md has duplicate companion row for ${dup}`);
    }

    const parsedSecurity = parseSecurityCompanionEntries(security);
    if (!parsedSecurity.sectionFound) {
        problems.push('SECURITY.md missing "## Companion packages" section');
    }
    for (const dup of parsedSecurity.duplicates) {
        problems.push(`SECURITY.md has duplicate companion entry for ${dup}`);
    }

    const expectedNames = new Set(COMPANION_POLICY.map((entry) => entry.packageName));
    for (const name of parsedInstall.rows.keys()) {
        if (!expectedNames.has(name)) {
            problems.push(`INSTALL.md lists undeclared companion package ${name}`);
        }
    }
    for (const name of parsedSecurity.entries.keys()) {
        if (!expectedNames.has(name)) {
            problems.push(`SECURITY.md lists undeclared companion package ${name}`);
        }
    }

    for (const entry of COMPANION_POLICY) {
        const installRow = parsedInstall.rows.get(entry.packageName);
        if (!installRow) {
            problems.push(`INSTALL.md missing companion table row for ${entry.packageName}`);
        } else {
            const sourceUrls = extractMarkdownTargets(installRow.sourceCell).urls;
            const securityUrls = extractMarkdownTargets(installRow.securityCell).urls;
            if (!sourceUrls.has(entry.sourceUrl)) {
                problems.push(`INSTALL.md row for ${entry.packageName} missing canonical source: ${entry.sourceUrl}`);
            }
            if (!sourceUrls.has(entry.packagistUrl)) {
                problems.push(`INSTALL.md row for ${entry.packageName} missing Packagist registry: ${entry.packagistUrl}`);
            }
            if (!securityUrls.has(entry.securityUrl)) {
                problems.push(`INSTALL.md row for ${entry.packageName} missing private security disclosure: ${entry.securityUrl}`);
            }
            if (!new RegExp(`\`${entry.composerType}\``).test(installRow.detailsCell)) {
                problems.push(`INSTALL.md row for ${entry.packageName} missing Composer type \`${entry.composerType}\``);
            }
            if (!/PHP\s*8\.4/i.test(installRow.detailsCell) || !/Symfony\s*7\.4/i.test(installRow.detailsCell)) {
                problems.push(`INSTALL.md row for ${entry.packageName} missing tested compatibility`);
            }
            for (const pattern of entry.provenanceFields) {
                if (!pattern.test(installRow.detailsCell)) {
                    problems.push(`INSTALL.md row for ${entry.packageName} missing provenance/trust field matching ${pattern}`);
                }
            }
        }

        const securityEntry = parsedSecurity.entries.get(entry.packageName);
        if (!securityEntry) {
            problems.push(`SECURITY.md missing companion entry for ${entry.packageName}`);
        } else {
            const entryUrls = extractMarkdownTargets(securityEntry.text).urls;
            for (const [label, value] of [
                ['canonical source', entry.sourceUrl],
                ['Packagist registry', entry.packagistUrl],
                ['private security disclosure', entry.securityUrl],
            ]) {
                if (!entryUrls.has(value)) {
                    problems.push(`SECURITY.md entry for ${entry.packageName} missing ${label}: ${value}`);
                }
            }
            if (!new RegExp(`\`${entry.composerType}\``).test(securityEntry.text)) {
                problems.push(`SECURITY.md entry for ${entry.packageName} missing Composer type \`${entry.composerType}\``);
            }
        }
    }

    const companionActionRe = /\b(?:xormania\/php-xor|composer\s+require\b[^\n]*xormania\/uxor|vendor\/bin\/(?:uxor|php-xor)(?:-[a-z0-9-]+)?|extra\.php-xor\b|php_xor_[a-z0-9_]+)\b/;

    for (const [path, text] of docsByPath) {
        if (/\b(?:version-matched|shared[- ]version)\b/i.test(text)) {
            problems.push(`${path} must not claim shared/version-matched companion versioning`);
        }
        problems.push(...legacyIdentityViolations(path, text));

        if (path === 'INSTALL.md' || path === 'SECURITY.md' || HISTORICAL_DOC_RE.test(path)) continue;
        if (companionActionRe.test(text)) {
            const { urls, relativeTargets } = extractMarkdownTargets(text);
            const linksHandoff = [...relativeTargets].some((target) =>
                target.endsWith('INSTALL.md#optional-companion-packages') || target.endsWith('SECURITY.md#companion-packages')
            ) || COMPANION_POLICY.every((entry) => urls.has(entry.securityUrl));
            if (!linksHandoff) {
                problems.push(`${path} advertises executable companion tooling without linking its trust/security handoff`);
            }
        }
    }

    return problems;
}

function normalizeGitHubRepoUrl(url) {
    if (typeof url !== 'string') return '';
    return url.trim().replace(/\.git$/i, '').replace(/\/+$/, '');
}

export function validateCompanionLiveState(entry, observed) {
    const problems = [];
    const prefix = `${entry.packageName} (${entry.repo})`;

    if (!observed.composerJson || typeof observed.composerJson !== 'object') {
        problems.push(`${prefix}: missing pinned composer.json at ${entry.pinnedSha}`);
    } else {
        const composer = observed.composerJson;
        if (composer.name !== entry.packageName) {
            problems.push(`${prefix}: pinned composer.json name is ${JSON.stringify(composer.name)}, expected ${JSON.stringify(entry.packageName)}`);
        }
        if (composer.type !== entry.composerType) {
            problems.push(`${prefix}: pinned composer.json type is ${JSON.stringify(composer.type)}, expected ${JSON.stringify(entry.composerType)}`);
        }
        const actualBins = Array.isArray(composer.bin) ? [...composer.bin].sort() : [];
        const expectedBins = [...entry.expectedBins].sort();
        if (JSON.stringify(actualBins) !== JSON.stringify(expectedBins)) {
            problems.push(`${prefix}: pinned composer.json bin is ${JSON.stringify(actualBins)}, expected ${JSON.stringify(expectedBins)}`);
        }
        const actualPluginClass = composer.extra && typeof composer.extra === 'object' ? (composer.extra.class ?? null) : null;
        if (entry.expectedPluginClass === null) {
            if (actualPluginClass !== null) {
                problems.push(`${prefix}: library companion unexpectedly declares extra.class=${JSON.stringify(actualPluginClass)}`);
            }
        } else if (actualPluginClass !== entry.expectedPluginClass) {
            problems.push(`${prefix}: plugin extra.class is ${JSON.stringify(actualPluginClass)}, expected ${JSON.stringify(entry.expectedPluginClass)}`);
        }
        const supportSource = composer.support && typeof composer.support === 'object' ? normalizeGitHubRepoUrl(composer.support.source) : '';
        if (supportSource !== normalizeGitHubRepoUrl(entry.sourceUrl)) {
            problems.push(`${prefix}: pinned composer.json support.source is ${JSON.stringify(supportSource)}, expected ${JSON.stringify(entry.sourceUrl)}`);
        }
        for (const section of ['require', 'require-dev', 'suggest']) {
            const deps = composer[section];
            if (deps && typeof deps === 'object' && Object.keys(deps).some((name) => /^xormania\/symfony-dev$/i.test(name))) {
                problems.push(`${prefix}: pinned composer.json ${section} still references retired xormania/symfony-dev`);
            }
        }
    }

    const compareStatus = observed.defaultBranchCompare?.status;
    if (compareStatus !== 'identical' && compareStatus !== 'ahead') {
        problems.push(`${prefix}: pinned commit ${entry.pinnedSha} is not on ${entry.defaultBranch} (compare status: ${JSON.stringify(compareStatus ?? 'unavailable')})`);
    }

    if (!observed.packagistJson || typeof observed.packagistJson !== 'object' || !observed.packagistJson.package) {
        problems.push(`${prefix}: Packagist package metadata unavailable for ${entry.packagistUrl}`);
    } else {
        const pkg = observed.packagistJson.package;
        if (pkg.name !== entry.packageName) {
            problems.push(`${prefix}: Packagist package name is ${JSON.stringify(pkg.name)}, expected ${JSON.stringify(entry.packageName)}`);
        }
        if (normalizeGitHubRepoUrl(pkg.repository) !== normalizeGitHubRepoUrl(entry.sourceUrl)) {
            problems.push(`${prefix}: Packagist repository is ${JSON.stringify(pkg.repository)}, expected ${JSON.stringify(entry.sourceUrl)}`);
        }
        if (pkg.abandoned) {
            problems.push(`${prefix}: Packagist package is marked abandoned`);
        }
    }

    if (observed.privateReportingJson?.enabled !== true) {
        problems.push(`${prefix}: GitHub private vulnerability reporting is not enabled (${entry.securityUrl})`);
    }

    return problems;
}

export function loadTrackedMarkdown(dir = root) {
    const output = execFileSync('git', ['ls-files', '-z', '*.md'], { cwd: dir, encoding: 'utf8', maxBuffer: 16 * 1024 * 1024 });
    const docsByPath = new Map();
    for (const path of output.split('\0').filter(Boolean)) {
        docsByPath.set(path, readFileSync(join(dir, path), 'utf8'));
    }
    return docsByPath;
}

async function fetchJson(url, { token } = {}) {
    const parsed = new URL(url);
    if (parsed.protocol !== 'https:' || !ALLOWED_LIVE_HOSTS.has(parsed.hostname)) {
        throw new Error(`Refusing disallowed URL: ${url}`);
    }
    const headers = {
        Accept: parsed.hostname === 'api.github.com' ? 'application/vnd.github+json' : 'application/json',
        'User-Agent': 'xormania-uxor-companion-check',
    };
    if (parsed.hostname === 'api.github.com' && token) {
        headers.Authorization = `Bearer ${token}`;
        headers['X-GitHub-Api-Version'] = '2022-11-28';
    }
    const response = await fetch(url, { headers, signal: AbortSignal.timeout(15_000) });
    if (!response.ok) {
        return { ok: false, status: response.status, json: null };
    }
    return { ok: true, status: response.status, json: await response.json() };
}

export async function checkCompanionsLive({ token = process.env.GH_TOKEN || process.env.GITHUB_TOKEN || '' } = {}) {
    const problems = [];
    for (const entry of COMPANION_POLICY) {
        if (!/^[0-9a-f]{40}$/.test(entry.pinnedSha)) {
            problems.push(`${entry.packageName}: pinnedSha must be a 40-char commit SHA`);
            continue;
        }
        const [composerRes, compareRes, packagistRes, pvrRes] = await Promise.all([
            fetchJson(`https://raw.githubusercontent.com/${entry.repo}/${entry.pinnedSha}/composer.json`),
            fetchJson(`https://api.github.com/repos/${entry.repo}/compare/${entry.pinnedSha}...${entry.defaultBranch}`, { token }),
            fetchJson(`https://packagist.org/packages/${entry.packageName}.json`),
            fetchJson(`https://api.github.com/repos/${entry.repo}/private-vulnerability-reporting`, { token }),
        ]);
        problems.push(...validateCompanionLiveState(entry, {
            composerJson: composerRes.ok ? composerRes.json : null,
            defaultBranchCompare: compareRes.ok ? compareRes.json : { status: `http-${compareRes.status}` },
            packagistJson: packagistRes.ok ? packagistRes.json : null,
            privateReportingJson: pvrRes.ok ? pvrRes.json : { enabled: false, status: pvrRes.status },
        }));
    }
    return problems;
}

async function main(argv) {
    const live = argv.includes('--live');
    const docsByPath = loadTrackedMarkdown(root);
    const problems = companionDocsPolicyProblems(docsByPath);
    if (live) {
        problems.push(...await checkCompanionsLive());
    }
    if (problems.length > 0) {
        for (const problem of problems) {
            console.error(`companion check: ${problem}`);
        }
        process.exitCode = 1;
        return;
    }
    console.log(`companion check passed (${docsByPath.size} tracked Markdown files${live ? '; live companion metadata verified' : '; offline'}).`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
    main(process.argv.slice(2)).catch((error) => {
        console.error(`companion check failed: ${error.message}`);
        process.exitCode = 1;
    });
}
