#!/usr/bin/env node
// Static companion-package boundary and readiness verification (read-only; never installs or executes companions).
//
// Usage:
//   node tools/check-companions.mjs            # offline structural Markdown & policy checks
//   node tools/check-companions.mjs --live     # offline checks + Packagist & GitHub private-reporting checks

import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { loadCompanions } from './lib/companions.mjs';
import { REPO_ROOT as root } from './lib/kit.mjs';

export const COMPANION_POLICY = loadCompanions(root);

// Non-instructional historical/planning documents exempt from per-file handoff-link requirements
// (they are still checked for stale version-matched claims).
const HISTORICAL_DOC_RE = /^CHANGELOG\.md$/;

export const ALLOWED_LIVE_HOSTS = new Set(['api.github.com', 'packagist.org', 'repo.packagist.org']);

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
            if (entry.docsUrl && !sourceUrls.has(entry.docsUrl)) {
                problems.push(`INSTALL.md row for ${entry.packageName} missing documentation site: ${entry.docsUrl}`);
            }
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
            for (const pattern of entry.boundaryFields) {
                if (!pattern.test(installRow.detailsCell)) {
                    problems.push(`INSTALL.md row for ${entry.packageName} missing boundary/trust field matching ${pattern}`);
                }
            }
            if ((entry.requiredComposerPlugins ?? []).length > 0 && /no install-time Composer plugin/i.test(installRow.detailsCell)) {
                problems.push(`INSTALL.md row for ${entry.packageName} falsely claims no install-time Composer plugin despite requiring ${entry.requiredComposerPlugins.join(', ')}`);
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

export function parseStableSemver(version) {
    if (typeof version !== 'string') return null;
    const match = /^v?(\d+)\.(\d+)(?:\.(\d+))?(?:\.(\d+))?$/.exec(version.trim());
    if (!match) return null;
    return [
        Number.parseInt(match[1], 10),
        Number.parseInt(match[2], 10),
        match[3] !== undefined ? Number.parseInt(match[3], 10) : 0,
        match[4] !== undefined ? Number.parseInt(match[4], 10) : 0,
    ];
}

export function expandPackagistP2Versions(rawVersions) {
    if (!Array.isArray(rawVersions)) return [];
    const expanded = [];
    let prev = {};
    for (const item of rawVersions) {
        if (!item || typeof item !== 'object') continue;
        const next = { ...prev };
        for (const [key, value] of Object.entries(item)) {
            if (value === '__unset') {
                delete next[key];
            } else {
                next[key] = value;
            }
        }
        expanded.push(next);
        prev = next;
    }
    return expanded;
}

export function validateCompanionLiveState(entry, observed) {
    const problems = [];
    const prefix = `${entry.packageName} (${entry.repo})`;

    if (!observed.packagistJson || typeof observed.packagistJson !== 'object' || !observed.packagistJson.package) {
        problems.push(`${prefix}: Packagist package metadata unavailable for ${entry.packagistUrl}`);
    } else {
        const pkg = observed.packagistJson.package;
        if (pkg.name !== entry.packageName) {
            problems.push(`${prefix}: Packagist package name is ${JSON.stringify(pkg.name)}, expected ${JSON.stringify(entry.packageName)}`);
        }
        const expectedRepo = normalizeGitHubRepoUrl(entry.sourceUrl);
        if (normalizeGitHubRepoUrl(pkg.repository) !== expectedRepo) {
            problems.push(`${prefix}: Packagist repository is ${JSON.stringify(pkg.repository)}, expected ${JSON.stringify(entry.sourceUrl)}`);
        }
        if (pkg.abandoned) {
            problems.push(`${prefix}: Packagist package is marked abandoned`);
        }

        const p2List = expandPackagistP2Versions(observed.packagistP2Json?.packages?.[entry.packageName]);
        const stableVersions = p2List.filter((item) => parseStableSemver(item?.version) !== null);
        const matchingStable = stableVersions.filter((item) => {
            const versionSource = normalizeGitHubRepoUrl(item.source?.url || pkg.repository);
            return versionSource === expectedRepo;
        });
        if (p2List.length === 0) {
            problems.push(`${prefix}: Packagist Composer v2 metadata (repo.packagist.org/p2/${entry.packageName}.json) publishes no releases`);
        } else if (matchingStable.length === 0) {
            const listed = stableVersions.map((item) => `${item.version} (${normalizeGitHubRepoUrl(item.source?.url || pkg.repository) || 'unknown'})`).join(', ') || 'none';
            problems.push(`${prefix}: no published stable Packagist release from ${expectedRepo} (published stable: ${listed})`);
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

async function fetchAllowed(url, { token, accept } = {}) {
    const parsed = new URL(url);
    if (parsed.protocol !== 'https:' || !ALLOWED_LIVE_HOSTS.has(parsed.hostname)) {
        throw new Error(`Refusing disallowed URL: ${url}`);
    }
    const headers = {
        Accept: accept ?? (parsed.hostname === 'api.github.com' ? 'application/vnd.github+json' : 'application/json'),
        'User-Agent': 'xormania-uxor-companion-check',
    };
    if (parsed.hostname === 'api.github.com' && token) {
        headers.Authorization = `Bearer ${token}`;
        headers['X-GitHub-Api-Version'] = '2022-11-28';
    }
    return fetch(url, { headers, signal: AbortSignal.timeout(15_000) });
}

async function fetchJson(url, { token } = {}) {
    const response = await fetchAllowed(url, { token });
    if (!response.ok) {
        return { ok: false, status: response.status, json: null };
    }
    return { ok: true, status: response.status, json: await response.json() };
}

export async function checkCompanionsLive({ token = process.env.GH_TOKEN || process.env.GITHUB_TOKEN || '' } = {}) {
    const problems = [];
    for (const entry of COMPANION_POLICY) {
        const [packagistRes, packagistP2Res, pvrRes] = await Promise.all([
            fetchJson(`https://packagist.org/packages/${entry.packageName}.json`),
            fetchJson(`https://repo.packagist.org/p2/${entry.packageName}.json`),
            fetchJson(`https://api.github.com/repos/${entry.repo}/private-vulnerability-reporting`, { token }),
        ]);
        problems.push(...validateCompanionLiveState(entry, {
            packagistJson: packagistRes.ok ? packagistRes.json : null,
            packagistP2Json: packagistP2Res.ok ? packagistP2Res.json : null,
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
