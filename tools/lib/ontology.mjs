// Shared loader, validator, banned-term scanner, and documentation renderer for tools/ontology.json.
import { execFileSync } from 'node:child_process';
import { existsSync, lstatSync, readFileSync } from 'node:fs';
import { extname, join, posix } from 'node:path';
import { REPO_ROOT } from './kit.mjs';

const VALID_KINDS = new Set(['deliverable', 'internal', 'external', 'concept']);
const BINARY_EXTENSIONS = new Set([
    '.png', '.jpg', '.jpeg', '.webp', '.gif', '.svg', '.ico', '.woff', '.woff2', '.ttf', '.otf', '.pdf', '.zip',
]);
const SKIPPED_FILES = new Set(['package-lock.json']);

/** Load and parse `tools/ontology.json`. */
export function loadOntology(root = REPO_ROOT) {
    const raw = JSON.parse(readFileSync(join(root, 'tools/ontology.json'), 'utf8'));
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
        throw new Error('tools/ontology.json must contain a JSON object.');
    }
    return raw;
}

/** Match a repository-relative POSIX path against an exact path, directory prefix, or `/**` glob. */
export function matchesPathPattern(filePath, pattern) {
    if (pattern.endsWith('/**')) {
        const prefix = pattern.slice(0, -2);
        return filePath.startsWith(prefix);
    }
    if (pattern.endsWith('/')) {
        return filePath.startsWith(pattern);
    }
    return filePath === pattern;
}

function compileRuleRegex(pattern, flags, label, problems) {
    try {
        return new RegExp(pattern, flags ?? '');
    } catch (error) {
        problems.push(`${label}: invalid regex /${pattern}/${flags ?? ''}: ${error.message}`);
        return null;
    }
}

/** Validate schema, referential integrity, local paths, and canonical/banned disjointness. */
export function validateOntology(ontology, root = REPO_ROOT) {
    const problems = [];
    if (ontology.version !== 1) {
        problems.push('tools/ontology.json: version must be 1');
    }
    for (const field of ['authority', 'stabilityRule', 'amendmentRule']) {
        if (typeof ontology[field] !== 'string' || !ontology[field].trim()) {
            problems.push(`tools/ontology.json: missing non-empty "${field}"`);
        }
    }
    for (const field of ['boundaries', 'terms', 'banned', 'exemptPaths']) {
        if (!Array.isArray(ontology[field])) {
            problems.push(`tools/ontology.json: "${field}" must be an array`);
        }
    }
    if (problems.length) {
        return problems;
    }

    const boundaryIds = new Set();
    for (const entry of ontology.boundaries) {
        if (!entry || typeof entry !== 'object') {
            problems.push('boundaries: every entry must be an object');
            continue;
        }
        if (typeof entry.id !== 'string' || !/^[a-z0-9-]+$/.test(entry.id)) {
            problems.push(`boundaries: invalid id "${entry.id}"`);
        } else if (boundaryIds.has(entry.id)) {
            problems.push(`boundaries: duplicate id "${entry.id}"`);
        } else {
            boundaryIds.add(entry.id);
        }
        for (const field of ['title', 'rule']) {
            if (typeof entry[field] !== 'string' || !entry[field].trim()) {
                problems.push(`boundaries.${entry.id}: missing non-empty "${field}"`);
            }
        }
        if (typeof entry.public !== 'boolean') {
            problems.push(`boundaries.${entry.id}: "public" must be a boolean`);
        }
    }

    const termsById = new Map();
    for (const entry of ontology.terms) {
        if (!entry || typeof entry !== 'object') {
            problems.push('terms: every entry must be an object');
            continue;
        }
        if (typeof entry.id !== 'string' || !/^[a-z0-9-]+$/.test(entry.id)) {
            problems.push(`terms: invalid id "${entry.id}"`);
            continue;
        }
        if (termsById.has(entry.id)) {
            problems.push(`terms: duplicate id "${entry.id}"`);
            continue;
        }
        termsById.set(entry.id, entry);

        if (typeof entry.term !== 'string' || !entry.term.trim()) {
            problems.push(`terms.${entry.id}: missing non-empty "term"`);
        }
        if (!VALID_KINDS.has(entry.kind)) {
            problems.push(`terms.${entry.id}: invalid kind "${entry.kind}" (expected one of ${[...VALID_KINDS].join(', ')})`);
        }
        for (const flag of ['public', 'inKitArchive']) {
            if (typeof entry[flag] !== 'boolean') {
                problems.push(`terms.${entry.id}: "${flag}" must be a boolean`);
            }
        }
        if (typeof entry.definition !== 'string' || !entry.definition.trim()) {
            problems.push(`terms.${entry.id}: missing non-empty "definition"`);
        }
        if (typeof entry.location !== 'string' || !entry.location.trim()) {
            problems.push(`terms.${entry.id}: missing non-empty "location"`);
        } else if (!/^https:\/\//.test(entry.location) && !existsSync(join(root, entry.location))) {
            problems.push(`terms.${entry.id}: local location "${entry.location}" does not exist`);
        }
        if (!Array.isArray(entry.aliases) || entry.aliases.some((a) => typeof a !== 'string' || !a.trim())) {
            problems.push(`terms.${entry.id}: "aliases" must be an array of non-empty strings`);
        }
        if (!Array.isArray(entry.relations)) {
            problems.push(`terms.${entry.id}: "relations" must be an array`);
        }
        if (!Array.isArray(entry.not) || entry.not.length === 0) {
            problems.push(`terms.${entry.id}: "not" (anti-definitions) must be a non-empty array`);
        }
    }

    // Referential integrity across term relations and anti-definitions
    for (const [id, entry] of termsById) {
        if (Array.isArray(entry.relations)) {
            for (const rel of entry.relations) {
                if (!rel || typeof rel.type !== 'string' || !rel.type.trim() || typeof rel.target !== 'string') {
                    problems.push(`terms.${id}: each relation must have non-empty "type" and "target"`);
                    continue;
                }
                if (rel.target === id) {
                    problems.push(`terms.${id}: relation "${rel.type}" must not self-reference "${id}"`);
                } else if (!termsById.has(rel.target)) {
                    problems.push(`terms.${id}: relation "${rel.type}" points to unknown term "${rel.target}"`);
                }
            }
        }
        if (Array.isArray(entry.not)) {
            for (const anti of entry.not) {
                if (!anti || typeof anti.prior !== 'string' || !anti.prior.trim() || typeof anti.use !== 'string' || !anti.use.trim()) {
                    problems.push(`terms.${id}: each anti-definition must have non-empty "prior" and "use"`);
                } else if (!termsById.has(anti.use)) {
                    problems.push(`terms.${id}: anti-definition redirect "${anti.use}" is not a canonical term id`);
                }
            }
        }
    }

    // Validate banned rules and verify no canonical term/alias triggers a banned rule
    const bannedIds = new Set();
    const compiledBanned = [];
    for (const rule of ontology.banned) {
        if (!rule || typeof rule !== 'object') {
            problems.push('banned: every entry must be an object');
            continue;
        }
        if (typeof rule.id !== 'string' || !/^[a-z0-9-]+$/.test(rule.id)) {
            problems.push(`banned: invalid id "${rule.id}"`);
        } else if (bannedIds.has(rule.id)) {
            problems.push(`banned: duplicate id "${rule.id}"`);
        } else {
            bannedIds.add(rule.id);
        }
        for (const field of ['term', 'pattern', 'use', 'reason']) {
            if (typeof rule[field] !== 'string' || !rule[field].trim()) {
                problems.push(`banned.${rule.id}: missing non-empty "${field}"`);
            }
        }
        if (!Array.isArray(rule.allowPaths) || rule.allowPaths.some((p) => typeof p !== 'string' || !p.trim())) {
            problems.push(`banned.${rule.id}: "allowPaths" must be an array of non-empty strings`);
        }
        if (!Array.isArray(rule.allowPatterns) || rule.allowPatterns.some((p) => typeof p !== 'string' || !p.trim())) {
            problems.push(`banned.${rule.id}: "allowPatterns" must be an array of non-empty strings`);
        }
        const re = typeof rule.pattern === 'string'
            ? compileRuleRegex(rule.pattern, rule.flags, `banned.${rule.id}`, problems)
            : null;
        if (re) {
            compiledBanned.push({ rule, re });
        }
        if (Array.isArray(rule.allowPatterns)) {
            for (const ap of rule.allowPatterns) {
                compileRuleRegex(ap, 'i', `banned.${rule.id}.allowPatterns`, problems);
            }
        }
    }

    for (const [id, entry] of termsById) {
        const names = [entry.term, ...(Array.isArray(entry.aliases) ? entry.aliases : [])];
        for (const name of names) {
            for (const { rule, re } of compiledBanned) {
                re.lastIndex = 0;
                if (re.test(name)) {
                    problems.push(`terms.${id}: canonical name or alias "${name}" collides with banned rule "${rule.id}"`);
                }
            }
        }
    }

    return problems;
}

function listTrackedFiles(root) {
    return execFileSync('git', ['ls-files', '-z'], { cwd: root, encoding: 'utf8', maxBuffer: 16 * 1024 * 1024 })
        .split('\0')
        .filter(Boolean);
}

/**
 * Scan tracked repository text files against `ontology.banned`, honoring `exemptPaths`, `allowPaths`,
 * and `allowPatterns`. Returns structured violation objects.
 */
export function scanRepository(ontology, root = REPO_ROOT, files = null) {
    const termsById = new Map(ontology.terms.map((t) => [t.id, t]));
    const exempt = ontology.exemptPaths ?? [];
    const compiled = ontology.banned.map((rule) => {
        const replacementTerm = termsById.get(rule.use);
        return {
            rule,
            regex: new RegExp(rule.pattern, rule.flags ?? ''),
            allowRegexes: (rule.allowPatterns ?? []).map((p) => new RegExp(p, 'i')),
            replacement: replacementTerm ? `${replacementTerm.term} (\`${replacementTerm.id}\`)` : rule.use,
        };
    });

    const candidates = (files ?? listTrackedFiles(root)).filter((rel) => {
        if (exempt.some((pattern) => matchesPathPattern(rel, pattern))) {
            return false;
        }
        if (SKIPPED_FILES.has(rel) || rel.endsWith('composer.lock') || BINARY_EXTENSIONS.has(extname(rel).toLowerCase())) {
            return false;
        }
        const full = join(root, rel);
        return existsSync(full) && lstatSync(full).isFile();
    });

    const findings = [];
    for (const rel of candidates) {
        const lines = readFileSync(join(root, rel), 'utf8').split('\n');
        for (const { rule, regex, allowRegexes, replacement } of compiled) {
            if ((rule.allowPaths ?? []).some((pattern) => matchesPathPattern(rel, pattern))) {
                continue;
            }
            for (let i = 0; i < lines.length; i++) {
                const line = lines[i];
                regex.lastIndex = 0;
                const match = regex.exec(line);
                if (!match) {
                    continue;
                }
                if (allowRegexes.some((allow) => allow.test(line))) {
                    continue;
                }
                findings.push({
                    file: rel,
                    line: i + 1,
                    ruleId: rule.id,
                    term: rule.term,
                    match: match[0].trim(),
                    replacement,
                    reason: rule.reason,
                });
            }
        }
    }
    return findings;
}

function formatLocationLink(location) {
    if (/^https:\/\//.test(location)) {
        return `[${location}](${location})`;
    }
    const rel = posix.relative('docs', location);
    return `[\`${location}\`](${rel})`;
}

/** Render `docs/ONTOLOGY.md` deterministically from `tools/ontology.json`. */
export function renderOntologyDoc(ontology) {
    const termsById = new Map(ontology.terms.map((t) => [t.id, t]));
    const termLink = (id) => {
        const target = termsById.get(id);
        return target ? `[${target.term}](#${id})` : `\`${id}\``;
    };

    const lines = [
        '<!-- Generated from tools/ontology.json by `node tools/ontology.mjs --write`. Do not edit by hand. -->',
        '# Project ontology',
        '',
        'Canonical vocabulary, standing boundaries, entity relationships, and retired terms for this repository.',
        '',
        `- **Sole source:** [\`tools/ontology.json\`](../tools/ontology.json)`,
        `- **Authority:** ${ontology.authority}`,
        `- **Stability:** ${ontology.stabilityRule}`,
        `- **Amendment:** ${ontology.amendmentRule}`,
        '- **Companion trust handoff:** See [Optional companion packages](../INSTALL.md#optional-companion-packages) and [SECURITY.md](../SECURITY.md#companion-packages) for companion provenance and private security disclosure.',
        '- **Specimen rule:** Banned wording in *Retired and banned terms* appears only so contributors and automated checks recognize and reject it. Never reuse a banned term outside its listed exceptions.',
        '',
        '## Standing boundaries',
        '',
    ];

    for (const boundary of ontology.boundaries) {
        lines.push(`- **${boundary.title}:** ${boundary.rule}`);
    }

    lines.push(
        '',
        '## Canonical terms and relationships',
        '',
        '| Term | ID | Kind | In kit archive | Location |',
        '| --- | --- | --- | --- | --- |',
    );

    for (const entry of ontology.terms) {
        lines.push(
            `| [${entry.term}](#${entry.id}) | \`${entry.id}\` | ${entry.kind} | ${entry.inKitArchive ? 'yes' : 'no'} | ${formatLocationLink(entry.location)} |`,
        );
    }

    for (const entry of ontology.terms) {
        const relations = entry.relations.length
            ? entry.relations.map((rel) => `${rel.type.replaceAll('_', ' ')} ${termLink(rel.target)}`).join('; ')
            : 'none';
        const aliases = entry.aliases.length
            ? entry.aliases.map((a) => `\`${a}\``).join(', ')
            : 'none';
        const anti = entry.not
            .map((item) => `not ${item.prior} — use ${termLink(item.use)}`)
            .join('; ');

        lines.push(
            '',
            `### ${entry.id}`,
            '',
            `**${entry.term}** — ${entry.definition}`,
            '',
            `- **Location:** ${formatLocationLink(entry.location)} (${entry.kind}; ${entry.inKitArchive ? 'ships in kit archive' : 'excluded from kit archive'})`,
            `- **Aliases:** ${aliases}`,
            `- **Relations:** ${relations}`,
            `- **Not:** ${anti}.`,
        );
    }

    lines.push(
        '',
        '## Retired and banned terms',
        '',
        'Checked deterministically across tracked repository files by `node tools/ontology.mjs --check`.',
        '',
        '| Banned term | Use instead | Why banned | Explicit exceptions |',
        '| --- | --- | --- | --- |',
    );

    for (const rule of ontology.banned) {
        const replacement = termsById.has(rule.use) ? termLink(rule.use) : rule.use;
        const exceptions = rule.allowPaths.length
            ? rule.allowPaths.map((p) => `\`${p}\``).join(', ')
            : 'none (beyond global exemptions)';
        lines.push(`| ${rule.term} | ${replacement} | ${rule.reason} | ${exceptions} |`);
    }

    lines.push(
        '',
        `Global checker exemptions (documents that record history, attribution, or banned specimens): ${ontology.exemptPaths.map((p) => `\`${p}\``).join(', ')}.`,
        '',
    );

    return lines.join('\n');
}

/** Render the compact public boundary and terminology lines for `llms.txt`. */
export function renderLlmsOntologyLines(ontology, ontologyDocUrl) {
    if (!ontology) {
        return [];
    }
    const publicBoundaries = (ontology.boundaries ?? []).filter((b) => b.public);
    const publicTerms = (ontology.terms ?? []).filter((t) => t.public);
    if (!publicBoundaries.length && !publicTerms.length) {
        return [];
    }
    const lines = [
        '## Terminology and boundaries',
        '',
        `Canonical project boundaries and terms (full ontology in [docs/ONTOLOGY.md](${ontologyDocUrl})):`,
        '',
    ];
    for (const boundary of publicBoundaries) {
        lines.push(`- **${boundary.title}:** ${boundary.rule}`);
    }
    if (publicTerms.length) {
        lines.push('');
        for (const entry of publicTerms) {
            const scope = entry.inKitArchive ? 'ships in kit archive' : 'outside kit archive';
            lines.push(`- **${entry.term}** (\`${entry.id}\`, ${scope}): ${entry.definition}`);
        }
    }
    lines.push('');
    return lines;
}
