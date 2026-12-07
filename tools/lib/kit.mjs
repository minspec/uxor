// Shared repository and recipe filesystem discovery helpers for Node checks.
import { existsSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

export const REPO_ROOT = fileURLToPath(new URL('../..', import.meta.url));

/** Top-level directories skipped when scanning repository-wide documentation or assets. */
export const DEFAULT_IGNORED_DIRS = [
    'test-host',
    'node_modules',
    'vendor',
    'test-results',
    'playwright-report',
    'playwright-results',
];

/** Sorted names of every top-level recipe directory (containing `manifest.json`) under `root`. */
export function listRecipes(root = REPO_ROOT) {
    return readdirSync(root, { withFileTypes: true })
        .filter((entry) => entry.isDirectory() && existsSync(join(root, entry.name, 'manifest.json')))
        .map((entry) => entry.name)
        .sort();
}

/**
 * Recursively walk `dir` relative to `root`, returning POSIX-style relative paths matching `predicate`.
 *
 * @param {string} root
 * @param {string} [dir]
 * @param {(relPath: string, name: string) => boolean} [predicate]
 * @param {{ skipDirs?: Iterable<string>, skipDotDirs?: boolean, includeDotDirs?: Iterable<string>, skipDotFiles?: boolean }} [options]
 */
export function walkFiles(root, dir = '', predicate = () => true, options = {}) {
    const start = dir ? join(root, dir) : root;
    if (!existsSync(start)) {
        return [];
    }
    const skipDirs = new Set(options.skipDirs ?? []);
    const includeDotDirs = new Set(options.includeDotDirs ?? []);
    const skipDotDirs = Boolean(options.skipDotDirs);
    const skipDotFiles = Boolean(options.skipDotFiles);

    const walk = (relDir) => {
        const absDir = relDir ? join(root, relDir) : root;
        const found = [];
        for (const entry of readdirSync(absDir, { withFileTypes: true })) {
            const relPath = relDir ? `${relDir}/${entry.name}` : entry.name;
            if (entry.isDirectory()) {
                if (skipDirs.has(entry.name)) continue;
                if (skipDotDirs && entry.name.startsWith('.') && !includeDotDirs.has(entry.name)) continue;
                found.push(...walk(relPath));
            } else {
                if (skipDotFiles && entry.name.startsWith('.')) continue;
                if (predicate(relPath, entry.name)) {
                    found.push(relPath);
                }
            }
        }
        return found;
    };

    return walk(dir).sort();
}

/** All repository Markdown files outside test-host/build/vendor directories (keeping `.github/`). */
export function listMarkdownFiles(root = REPO_ROOT) {
    return walkFiles(root, '', (path) => path.endsWith('.md'), {
        skipDirs: DEFAULT_IGNORED_DIRS,
        skipDotDirs: true,
        includeDotDirs: ['.github'],
    });
}

/** All files under `<recipe>/<subdir>/` across every recipe in `root` matching `predicate`. */
export function listRecipeFiles(root, subdir, predicate = () => true, options = {}) {
    const found = [];
    for (const recipe of listRecipes(root)) {
        found.push(...walkFiles(root, `${recipe}/${subdir}`, predicate, options));
    }
    return found.sort();
}
