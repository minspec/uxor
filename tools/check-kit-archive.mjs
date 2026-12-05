#!/usr/bin/env node
// Fail-closed allowlist check for the exported Symfony UX Toolkit kit archive (`git archive HEAD`).
//
// GitHub's release archives (`archive/<version>.zip`) honor `.gitattributes` `export-ignore` identically to
// `git archive`. `ux-toolkit-kit-lint` rejects unexpected top-level directories, not arbitrary root files,
// symlinks, or non-regular tar entries. This check inspects the raw POSIX tar stream from `git archive` and
// permits only the exact shipped root files and derived recipe payload (excluding `<recipe>/tests/**`).
//
//   node tools/check-kit-archive.mjs [--root <dir>] [--revision <rev>]
import { execFileSync } from 'node:child_process';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const script = fileURLToPath(import.meta.url);
const defaultRoot = dirname(dirname(script));

export const ALLOWED_ROOT_FILES = new Set([
    'INSTALL.md',
    'LICENSE',
    'NOTICE',
    'README.md',
    'icon.svg',
    'kit.css',
    'kit.js',
    'manifest.json',
]);

export const REQUIRED_ROOT_FILES = new Set(ALLOWED_ROOT_FILES);

const SAFE_REVISION_RE = /^[A-Za-z0-9._/@^~-]+$/;

function readNullTerminated(buffer, start, length) {
    const slice = buffer.subarray(start, start + length);
    const nul = slice.indexOf(0);
    return (nul >= 0 ? slice.subarray(0, nul) : slice).toString('utf8');
}

function parseOctal(buffer, start, length) {
    const raw = readNullTerminated(buffer, start, length).trim();
    if (!raw) return 0;
    const value = Number.parseInt(raw, 8);
    if (!Number.isFinite(value) || value < 0) {
        throw new Error(`Invalid tar octal field: ${raw}`);
    }
    return value;
}

function parsePaxRecords(text) {
    const records = {};
    let offset = 0;
    while (offset < text.length) {
        const space = text.indexOf(' ', offset);
        if (space === -1) break;
        const length = Number.parseInt(text.slice(offset, space), 10);
        if (!Number.isFinite(length) || length <= 0) break;
        const record = text.slice(space + 1, offset + length).replace(/\n$/, '');
        const eq = record.indexOf('=');
        if (eq > 0) {
            records[record.slice(0, eq)] = record.slice(eq + 1);
        }
        offset += length;
    }
    return records;
}

/**
 * Parse a POSIX/ustar/PAX tar buffer into entry descriptors without extracting to disk.
 * Each entry has `{ name, typeflag, size, linkname, content }`.
 */
export function parseTarEntries(buffer) {
    if (!Buffer.isBuffer(buffer)) {
        throw new TypeError('Tar input must be a Buffer');
    }
    const entries = [];
    let offset = 0;
    let nextPax = null;
    let nextGnuLongName = null;
    let nextGnuLongLink = null;

    while (offset + 512 <= buffer.length) {
        const header = buffer.subarray(offset, offset + 512);
        offset += 512;
        if (header.every((byte) => byte === 0)) {
            break;
        }

        const namePart = readNullTerminated(header, 0, 100);
        const prefix = readNullTerminated(header, 345, 155);
        const rawType = header[156];
        const typeflag = rawType === 0 ? '0' : String.fromCharCode(rawType);
        const size = parseOctal(header, 124, 12);
        const rawLinkname = readNullTerminated(header, 157, 100);
        const dataEnd = offset + size;
        if (dataEnd > buffer.length) {
            throw new Error(`Truncated tar entry payload for ${namePart || '<unnamed>'}`);
        }
        const payload = buffer.subarray(offset, dataEnd);
        const padded = Math.ceil(size / 512) * 512;
        offset += padded;

        if (typeflag === 'g') {
            // Global PAX header (e.g. git archive commit comment): metadata only.
            continue;
        }
        if (typeflag === 'x') {
            nextPax = parsePaxRecords(payload.toString('utf8'));
            continue;
        }
        if (typeflag === 'L') {
            nextGnuLongName = payload.toString('utf8').replace(/\0+$/, '');
            continue;
        }
        if (typeflag === 'K') {
            nextGnuLongLink = payload.toString('utf8').replace(/\0+$/, '');
            continue;
        }

        let name = prefix ? `${prefix}/${namePart}` : namePart;
        let linkname = rawLinkname;
        if (nextPax?.path) name = nextPax.path;
        if (nextPax?.linkpath) linkname = nextPax.linkpath;
        if (nextGnuLongName !== null) name = nextGnuLongName;
        if (nextGnuLongLink !== null) linkname = nextGnuLongLink;
        nextPax = null;
        nextGnuLongName = null;
        nextGnuLongLink = null;

        entries.push({ name, typeflag, size, linkname, content: typeflag === '0' ? payload : null });
    }
    return entries;
}

/**
 * Validate parsed tar entries against the strict kit archive allowlist.
 *
 * @param {Array<{name: string, typeflag: string, size?: number, linkname?: string, content?: Buffer|null}>} entries
 * @param {{
 *   recipes: Iterable<string>,
 *   expectedRecipeFiles: Iterable<string>,
 *   allowedRootFiles?: Iterable<string>,
 *   requiredRootFiles?: Iterable<string>,
 * }} expected
 * @returns {{ problems: string[], fileCount: number, recipeCount: number }}
 */
export function verifyKitArchive(entries, expected) {
    const problems = [];
    const recipes = new Set(expected.recipes);
    const expectedRecipeFiles = new Set(expected.expectedRecipeFiles);
    const allowedRootFiles = new Set(expected.allowedRootFiles ?? ALLOWED_ROOT_FILES);
    const requiredRootFiles = new Set(expected.requiredRootFiles ?? REQUIRED_ROOT_FILES);
    const exportedFiles = new Map();
    const exportedDirs = new Set();

    if (recipes.size === 0) {
        problems.push('No recipes found in source tree (expected at least one <recipe>/manifest.json).');
    }

    for (const entry of entries) {
        const rawName = entry.name;
        if (typeof rawName !== 'string' || rawName.length === 0) {
            problems.push('Archive contains an entry with an empty path.');
            continue;
        }
        if (rawName.includes('\0') || rawName.includes('\\')) {
            problems.push(`Unsafe archive path: ${rawName}`);
            continue;
        }
        if (rawName.startsWith('/')) {
            problems.push(`Unsafe absolute archive path: ${rawName}`);
            continue;
        }

        const isDir = entry.typeflag === '5';
        const isFile = entry.typeflag === '0';
        const trimmed = rawName.replace(/^\.\//, '').replace(/\/+$/, '');

        if (trimmed === '' || trimmed === '.') {
            if (!isDir) {
                problems.push(`Archive root entry is not a directory: ${rawName} (type=${entry.typeflag})`);
            }
            continue;
        }

        const parts = trimmed.split('/');
        if (parts.some((part) => part === '' || part === '.' || part === '..')) {
            problems.push(`Unsafe traversal or malformed archive path: ${rawName}`);
            continue;
        }

        if (entry.typeflag === '2' || entry.typeflag === '1') {
            const kind = entry.typeflag === '2' ? 'symlink' : 'hardlink';
            problems.push(`Archive must contain only portable regular files and directories (${kind}): ${trimmed}`);
            continue;
        }
        if (!isFile && !isDir) {
            problems.push(`Archive must contain only regular files and directories (type=${entry.typeflag}): ${trimmed}`);
            continue;
        }

        if (parts.length === 1) {
            if (isDir) {
                if (!recipes.has(parts[0])) {
                    problems.push(`Unexpected top-level directory exported in kit archive: ${trimmed}/`);
                } else {
                    exportedDirs.add(trimmed);
                }
            } else {
                if (!allowedRootFiles.has(parts[0])) {
                    problems.push(`Unexpected root file exported in kit archive: ${trimmed}`);
                } else if (exportedFiles.has(trimmed)) {
                    problems.push(`Duplicate archive entry: ${trimmed}`);
                } else {
                    exportedFiles.set(trimmed, entry);
                }
            }
            continue;
        }

        const [top, second] = parts;
        if (!recipes.has(top)) {
            problems.push(`Unexpected non-recipe path exported in kit archive: ${trimmed}`);
            continue;
        }
        if (second === 'tests') {
            problems.push(`Recipe test path must be export-ignored: ${trimmed}`);
            continue;
        }
        if (isDir) {
            exportedDirs.add(trimmed);
            continue;
        }
        if (exportedFiles.has(trimmed)) {
            problems.push(`Duplicate archive entry: ${trimmed}`);
            continue;
        }
        if (!expectedRecipeFiles.has(trimmed)) {
            problems.push(`Unexpected file inside recipe directory exported in kit archive: ${trimmed}`);
            continue;
        }
        exportedFiles.set(trimmed, entry);
    }

    for (const required of requiredRootFiles) {
        if (!exportedFiles.has(required)) {
            problems.push(`Required root kit file missing from archive: ${required}`);
        }
    }

    for (const required of expectedRecipeFiles) {
        if (!exportedFiles.has(required)) {
            problems.push(`Required recipe file missing from archive: ${required}`);
        }
    }

    for (const recipe of recipes) {
        for (const required of [`${recipe}/manifest.json`, `${recipe}/README.md`]) {
            if (!exportedFiles.has(required)) {
                problems.push(`Required recipe metadata missing from archive: ${required}`);
            }
        }
    }

    const rootManifest = exportedFiles.get('manifest.json');
    if (rootManifest?.content) {
        try {
            const parsed = JSON.parse(rootManifest.content.toString('utf8'));
            if (!parsed || typeof parsed !== 'object' || typeof parsed.name !== 'string' || !parsed.name.trim()
                || typeof parsed.homepage !== 'string' || !parsed.homepage.trim()) {
                problems.push('Exported manifest.json must declare non-empty "name" and "homepage" strings.');
            }
        } catch (error) {
            problems.push(`Exported manifest.json is not valid JSON: ${error.message}`);
        }
    }

    return { problems, fileCount: exportedFiles.size, recipeCount: recipes.size };
}

/**
 * Inspect `git archive --format=tar <revision>` in a repository checkout.
 */
export function checkRepositoryArchive(root = defaultRoot, revision = 'HEAD') {
    if (!revision || revision.startsWith('-') || !SAFE_REVISION_RE.test(revision)) {
        throw new Error(`Unsafe Git revision: ${revision}`);
    }
    const resolved = execFileSync('git', ['-C', root, 'rev-parse', '--verify', `${revision}^{commit}`], {
        encoding: 'utf8',
    }).trim();
    const trackedRaw = execFileSync('git', ['-C', root, 'ls-tree', '-r', '-z', '--name-only', resolved], {
        encoding: 'utf8',
        maxBuffer: 16 * 1024 * 1024,
    });
    const tracked = trackedRaw.split('\0').filter(Boolean);

    const recipes = new Set();
    for (const path of tracked) {
        const parts = path.split('/');
        if (parts.length === 2 && parts[1] === 'manifest.json') {
            recipes.add(parts[0]);
        }
    }

    const expectedRecipeFiles = new Set();
    for (const path of tracked) {
        const parts = path.split('/');
        if (parts.length >= 2 && recipes.has(parts[0]) && parts[1] !== 'tests') {
            expectedRecipeFiles.add(path);
        }
    }

    const tarBuffer = execFileSync('git', ['-C', root, 'archive', '--format=tar', resolved], {
        maxBuffer: 64 * 1024 * 1024,
    });
    const entries = parseTarEntries(tarBuffer);
    return verifyKitArchive(entries, { recipes, expectedRecipeFiles });
}

function parseCli(argv) {
    let root = defaultRoot;
    let revision = 'HEAD';
    for (let i = 0; i < argv.length; i++) {
        if (argv[i] === '--root' && argv[i + 1]) {
            root = resolve(argv[++i]);
        } else if (argv[i] === '--revision' && argv[i + 1]) {
            revision = argv[++i];
        } else {
            throw new Error(`Unknown or incomplete argument: ${argv[i]}`);
        }
    }
    return { root, revision };
}

if (process.argv[1] && fileURLToPath(new URL(`file://${process.argv[1]}`)) === script) {
    try {
        const { root, revision } = parseCli(process.argv.slice(2));
        const result = checkRepositoryArchive(root, revision);
        if (result.problems.length > 0) {
            console.error('Kit archive allowlist check failed:');
            for (const problem of result.problems) {
                console.error(`  - ${problem}`);
            }
            process.exitCode = 1;
        } else {
            console.log(`Kit archive verified: ${result.fileCount} regular files across ${result.recipeCount} recipes; no unexpected files, directories or links exported.`);
        }
    } catch (error) {
        console.error(`check-kit-archive: ${error.message}`);
        process.exitCode = 1;
    }
}
