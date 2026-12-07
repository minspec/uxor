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
        pinnedSha: 'b7b9e677159753b3ae7be9671518836527d7563f',
        composerType: 'library',
        expectedBins: ['bin/uxor'],
        expectedPluginClass: null,
        requiredComposerPlugins: ['symfony/ai-mate-composer-plugin'],
        expectedMateTools: ['uxor_catalog', 'uxor_component', 'uxor_doctor', 'uxor_project', 'uxor_reference', 'uxor_workflow'],
        bundledIndexPath: 'resources/uxor/index.json',
        capabilitiesPath: 'src/Mate/Capabilities.php',
        sourceUrl: 'https://github.com/xormania/uxor-companion',
        packagistUrl: 'https://packagist.org/packages/xormania/uxor',
        securityUrl: 'https://github.com/xormania/uxor-companion/security/advisories/new',
        provenanceFields: [/resources\/uxor\/index\.json/, /symfony\/ai-mate-composer-plugin/, /kit ref `\d+\.\d+\.\d+`/, /`inputs_sha256` `[0-9a-f]{64}`/],
    },
    {
        packageName: 'xormania/php-xor',
        repo: 'xormania/php-xor',
        defaultBranch: 'main',
        pinnedSha: 'af0e8b0699fa205973e86f0ac870d70227359619',
        composerType: 'composer-plugin',
        expectedBins: ['bin/php-xor', 'bin/php-xor-mago', 'bin/php-xor-browser'],
        expectedPluginClass: 'Xormania\\PhpXor\\Composer\\Plugin',
        requiredComposerPlugins: ['symfony/ai-mate-composer-plugin'],
        expectedMateTools: null,
        bundledIndexPath: null,
        capabilitiesPath: null,
        sourceUrl: 'https://github.com/xormania/php-xor',
        packagistUrl: 'https://packagist.org/packages/xormania/php-xor',
        securityUrl: 'https://github.com/xormania/php-xor/security/advisories/new',
        provenanceFields: [/extra\.php-xor\.auto-setup:\s*false/, /symfony\/ai-mate-composer-plugin/, /--trust-project-code/],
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
const HISTORICAL_DOC_RE = /^CHANGELOG\.md$/;

const ALLOWED_LIVE_HOSTS = new Set(['raw.githubusercontent.com', 'api.github.com', 'packagist.org', 'repo.packagist.org']);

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
            if ((entry.requiredComposerPlugins ?? []).length > 0 && /no install-time Composer plugin/i.test(installRow.detailsCell)) {
                problems.push(`INSTALL.md row for ${entry.packageName} falsely claims no install-time Composer plugin despite requiring ${entry.requiredComposerPlugins.join(', ')}`);
            }
        }

        if (Array.isArray(entry.expectedMateTools)) {
            const allowedTools = new Set(entry.expectedMateTools);
            for (const docPath of ['FOR-AGENTS.md', 'INSTALL.md']) {
                const text = docsByPath.get(docPath) ?? '';
                for (const group of text.matchAll(/\bMate\s+tools?\s*\(([^)]+)\)/gi)) {
                    for (const match of group[1].matchAll(/`(uxor_[a-z0-9_]+)`/g)) {
                        if (!allowedTools.has(match[1])) {
                            problems.push(`${docPath} names unregistered ${entry.packageName} Mate tool \`${match[1]}\` (registered: ${[...allowedTools].sort().join(', ')})`);
                        }
                    }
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

export function parseComposerRequireConstraint(readmeText, packageName) {
    if (typeof readmeText !== 'string' || !readmeText) return null;
    const escaped = packageName.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const pinned = new RegExp(`\\bcomposer\\s+require\\b[^\\n]*?['"]?${escaped}:([^\\s'"\`]+)['"]?`).exec(readmeText);
    if (pinned) return pinned[1];
    const bare = new RegExp(`\\bcomposer\\s+require\\b[^\\n]*?['"]?${escaped}(?:['"]|\\s|$)`).exec(readmeText);
    return bare ? '*' : null;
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

function compareSemver(a, b) {
    for (let i = 0; i < 4; i += 1) {
        if (a[i] !== b[i]) return a[i] - b[i];
    }
    return 0;
}

function satisfiesSingleConstraint(parsedVersion, token) {
    const raw = token.trim();
    if (!raw || raw === '*' || raw === 'x' || raw === 'X') return true;

    const caret = /^\^v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:\.(\d+))?$/.exec(raw);
    if (caret) {
        const major = Number.parseInt(caret[1], 10);
        const minor = caret[2] !== undefined ? Number.parseInt(caret[2], 10) : null;
        const patch = caret[3] !== undefined ? Number.parseInt(caret[3], 10) : null;
        const lower = [major, minor ?? 0, patch ?? 0, caret[4] !== undefined ? Number.parseInt(caret[4], 10) : 0];
        let upper;
        if (major > 0) {
            upper = [major + 1, 0, 0, 0];
        } else if (minor !== null && minor > 0) {
            upper = [0, minor + 1, 0, 0];
        } else if (patch !== null) {
            upper = [0, 0, patch + 1, 0];
        } else if (minor !== null) {
            upper = [0, 1, 0, 0];
        } else {
            upper = [1, 0, 0, 0];
        }
        return compareSemver(parsedVersion, lower) >= 0 && compareSemver(parsedVersion, upper) < 0;
    }

    const tilde = /^~v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:\.(\d+))?$/.exec(raw);
    if (tilde) {
        const major = Number.parseInt(tilde[1], 10);
        const minor = tilde[2] !== undefined ? Number.parseInt(tilde[2], 10) : null;
        const patch = tilde[3] !== undefined ? Number.parseInt(tilde[3], 10) : null;
        const lower = [major, minor ?? 0, patch ?? 0, tilde[4] !== undefined ? Number.parseInt(tilde[4], 10) : 0];
        const upper = patch !== null ? [major, (minor ?? 0) + 1, 0, 0] : [major + 1, 0, 0, 0];
        return compareSemver(parsedVersion, lower) >= 0 && compareSemver(parsedVersion, upper) < 0;
    }

    const wildcard = /^v?(\d+)(?:\.(\d+|[*xX]))?(?:\.(\d+|[*xX]))?$/.exec(raw);
    if (wildcard && (wildcard[2] === '*' || wildcard[2]?.toLowerCase() === 'x' || wildcard[3] === '*' || wildcard[3]?.toLowerCase() === 'x')) {
        const major = Number.parseInt(wildcard[1], 10);
        if (wildcard[2] === '*' || wildcard[2]?.toLowerCase() === 'x') {
            return compareSemver(parsedVersion, [major, 0, 0, 0]) >= 0 && compareSemver(parsedVersion, [major + 1, 0, 0, 0]) < 0;
        }
        const minor = Number.parseInt(wildcard[2], 10);
        return compareSemver(parsedVersion, [major, minor, 0, 0]) >= 0 && compareSemver(parsedVersion, [major, minor + 1, 0, 0]) < 0;
    }

    const opMatch = /^(>=|<=|>|<|==|=)?v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:\.(\d+))?$/.exec(raw);
    if (!opMatch) return false;
    const op = opMatch[1] || '=';
    const target = [
        Number.parseInt(opMatch[2], 10),
        opMatch[3] !== undefined ? Number.parseInt(opMatch[3], 10) : 0,
        opMatch[4] !== undefined ? Number.parseInt(opMatch[4], 10) : 0,
        opMatch[5] !== undefined ? Number.parseInt(opMatch[5], 10) : 0,
    ];
    const cmp = compareSemver(parsedVersion, target);
    if (op === '>=') return cmp >= 0;
    if (op === '>') return cmp > 0;
    if (op === '<=') return cmp <= 0;
    if (op === '<') return cmp < 0;
    return cmp === 0;
}

export function satisfiesComposerConstraint(version, constraint) {
    const parsedVersion = parseStableSemver(version);
    if (!parsedVersion || typeof constraint !== 'string' || !constraint.trim()) return false;
    const orClauses = constraint.split(/\|\||\|/).map((part) => part.trim()).filter(Boolean);
    if (orClauses.length === 0) return false;
    return orClauses.some((clause) => {
        const normalized = clause.replace(/(>=|<=|>|<|==|=)\s+/g, '$1');
        const andTokens = normalized.split(/[\s,]+/).filter(Boolean);
        return andTokens.length > 0 && andTokens.every((token) => satisfiesSingleConstraint(parsedVersion, token));
    });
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

export function extractMateToolsFromPhp(phpSource) {
    if (typeof phpSource !== 'string') return [];
    const tools = new Set();
    for (const match of phpSource.matchAll(/#\[MateTool\(\s*['"]([a-z0-9_]+)['"]/g)) {
        tools.add(match[1]);
    }
    return [...tools].sort();
}

export function validateCompanionLiveState(entry, observed, docsByPath = null) {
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
        const actualRequiredPlugins = Object.keys(composer.require ?? {}).filter((name) => /composer-plugin$/i.test(name)).sort();
        const expectedRequiredPlugins = [...(entry.requiredComposerPlugins ?? [])].sort();
        if (JSON.stringify(actualRequiredPlugins) !== JSON.stringify(expectedRequiredPlugins)) {
            problems.push(`${prefix}: pinned composer.json required Composer plugins are ${JSON.stringify(actualRequiredPlugins)}, expected ${JSON.stringify(expectedRequiredPlugins)}`);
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

    const advertisedConstraint = parseComposerRequireConstraint(observed.readmeText, entry.packageName);
    if (!advertisedConstraint) {
        problems.push(`${prefix}: pinned README.md at ${entry.pinnedSha} has no parseable "composer require" command for ${entry.packageName}`);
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

        if (advertisedConstraint) {
            const expectedRepo = normalizeGitHubRepoUrl(entry.sourceUrl);
            const p2List = expandPackagistP2Versions(observed.packagistP2Json?.packages?.[entry.packageName]);
            const apiVersions = pkg.versions && typeof pkg.versions === 'object' ? Object.values(pkg.versions) : [];
            const candidates = p2List.length > 0 ? p2List : apiVersions;
            const stableVersions = candidates.filter((item) => parseStableSemver(item?.version) !== null);
            const matchingStable = stableVersions.filter((item) => {
                if (!satisfiesComposerConstraint(item.version, advertisedConstraint)) return false;
                const versionSource = normalizeGitHubRepoUrl(item.source?.url || pkg.repository);
                return versionSource === expectedRepo;
            });
            if (p2List.length === 0) {
                problems.push(`${prefix}: Packagist Composer v2 metadata (repo.packagist.org/p2/${entry.packageName}.json) publishes no stable releases for advertised constraint "${advertisedConstraint}"`);
            } else if (matchingStable.length === 0) {
                const listed = stableVersions.map((item) => `${item.version} (${normalizeGitHubRepoUrl(item.source?.url || pkg.repository) || 'unknown'})`).join(', ') || 'none';
                problems.push(`${prefix}: no published stable Packagist release from ${expectedRepo} satisfies advertised constraint "${advertisedConstraint}" (published stable: ${listed})`);
            }
        }
    }

    if (entry.bundledIndexPath) {
        const sourceMeta = observed.bundledIndexJson?.source;
        const ref = typeof sourceMeta?.ref === 'string' ? sourceMeta.ref : '';
        const sha = typeof sourceMeta?.inputs_sha256 === 'string' ? sourceMeta.inputs_sha256 : '';
        if (!ref || !/^[0-9a-f]{64}$/.test(sha)) {
            problems.push(`${prefix}: pinned ${entry.bundledIndexPath} missing valid source.ref or source.inputs_sha256`);
        } else if (docsByPath) {
            const installRow = parseInstallCompanionRows(docsByPath.get('INSTALL.md') ?? '').rows.get(entry.packageName);
            if (installRow) {
                if (!installRow.detailsCell.includes(`kit ref \`${ref}\``)) {
                    problems.push(`INSTALL.md row for ${entry.packageName} does not match pinned ${entry.bundledIndexPath} source.ref \`${ref}\``);
                }
                if (!installRow.detailsCell.includes(`\`${sha}\``)) {
                    problems.push(`INSTALL.md row for ${entry.packageName} does not match pinned ${entry.bundledIndexPath} source.inputs_sha256 \`${sha}\``);
                }
            }
        }
    }

    if (entry.capabilitiesPath) {
        const registeredTools = extractMateToolsFromPhp(observed.capabilitiesPhp);
        const expectedTools = [...(entry.expectedMateTools ?? [])].sort();
        if (registeredTools.length === 0) {
            problems.push(`${prefix}: pinned ${entry.capabilitiesPath} missing or declares no #[MateTool] registrations`);
        } else if (JSON.stringify(registeredTools) !== JSON.stringify(expectedTools)) {
            problems.push(`${prefix}: pinned ${entry.capabilitiesPath} registers Mate tools ${JSON.stringify(registeredTools)}, expected ${JSON.stringify(expectedTools)}`);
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

async function fetchText(url, { token } = {}) {
    const response = await fetchAllowed(url, { token, accept: 'text/plain' });
    if (!response.ok) {
        return { ok: false, status: response.status, text: null };
    }
    return { ok: true, status: response.status, text: await response.text() };
}

export async function checkCompanionsLive({ token = process.env.GH_TOKEN || process.env.GITHUB_TOKEN || '', docsByPath = null } = {}) {
    const problems = [];
    for (const entry of COMPANION_POLICY) {
        if (!/^[0-9a-f]{40}$/.test(entry.pinnedSha)) {
            problems.push(`${entry.packageName}: pinnedSha must be a 40-char commit SHA`);
            continue;
        }
        const [composerRes, readmeRes, compareRes, packagistRes, packagistP2Res, pvrRes, indexRes, capabilitiesRes] = await Promise.all([
            fetchJson(`https://raw.githubusercontent.com/${entry.repo}/${entry.pinnedSha}/composer.json`),
            fetchText(`https://raw.githubusercontent.com/${entry.repo}/${entry.pinnedSha}/README.md`),
            fetchJson(`https://api.github.com/repos/${entry.repo}/compare/${entry.pinnedSha}...${entry.defaultBranch}`, { token }),
            fetchJson(`https://packagist.org/packages/${entry.packageName}.json`),
            fetchJson(`https://repo.packagist.org/p2/${entry.packageName}.json`),
            fetchJson(`https://api.github.com/repos/${entry.repo}/private-vulnerability-reporting`, { token }),
            entry.bundledIndexPath
                ? fetchJson(`https://raw.githubusercontent.com/${entry.repo}/${entry.pinnedSha}/${entry.bundledIndexPath}`)
                : Promise.resolve({ ok: true, status: 200, json: null }),
            entry.capabilitiesPath
                ? fetchText(`https://raw.githubusercontent.com/${entry.repo}/${entry.pinnedSha}/${entry.capabilitiesPath}`)
                : Promise.resolve({ ok: true, status: 200, text: null }),
        ]);
        problems.push(...validateCompanionLiveState(entry, {
            composerJson: composerRes.ok ? composerRes.json : null,
            readmeText: readmeRes.ok ? readmeRes.text : null,
            defaultBranchCompare: compareRes.ok ? compareRes.json : { status: `http-${compareRes.status}` },
            packagistJson: packagistRes.ok ? packagistRes.json : null,
            packagistP2Json: packagistP2Res.ok ? packagistP2Res.json : null,
            privateReportingJson: pvrRes.ok ? pvrRes.json : { enabled: false, status: pvrRes.status },
            bundledIndexJson: indexRes.ok ? indexRes.json : null,
            capabilitiesPhp: capabilitiesRes.ok ? capabilitiesRes.text : null,
        }, docsByPath));
    }
    return problems;
}

async function main(argv) {
    const live = argv.includes('--live');
    const docsByPath = loadTrackedMarkdown(root);
    const problems = companionDocsPolicyProblems(docsByPath);
    if (live) {
        problems.push(...await checkCompanionsLive({ docsByPath }));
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
