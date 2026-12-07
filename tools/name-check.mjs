#!/usr/bin/env node
// Fails when a file names this kit's repository by a URL whose repository name differs in case from manifest.json's
// homepage (`https://github.com/<owner>/<repo>…`, `https://raw.githubusercontent.com/<owner>/<repo>/…`, or
// `https://<owner>.github.io/<repo>/`). Owners compare in any case, as GitHub reads them.
//
// It reads every file git tracks or would add (not ignored), or every file under --root outside dependencies and
// build output when that is not a git checkout. CHANGELOG.md's released sections (from the first `## [X.Y.Z]`
// heading) are history and are not read, except its link references (`[0.1.0]: https://…`), which must still work.
//
//   node tools/name-check.mjs                 # this repository
//   node tools/name-check.mjs --root <dir>    # another kit (the tests' scratch kits)
import { execFileSync } from 'node:child_process';
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative, resolve } from 'node:path';
import { kitIdentity, repoRoot } from './kit-identity.mjs';

const args = process.argv.slice(2);
const rootIndex = args.indexOf('--root');
const root = rootIndex >= 0 ? resolve(args[rootIndex + 1] ?? '') : repoRoot;

let kit;
try {
    kit = kitIdentity(JSON.parse(readFileSync(join(root, 'manifest.json'), 'utf8')));
} catch (error) {
    console.error(`name-check: ${error.message}`);
    process.exit(1);
}

// dependencies and build output, never the kit's own text
const skipped = new Set(['.git', 'node_modules', 'vendor', 'var', 'test-results', 'playwright-report', 'playwright-results']);

function walk(dir) {
    return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
        if (skipped.has(entry.name)) {
            return [];
        }
        const path = join(dir, entry.name);
        return entry.isDirectory() ? walk(path) : entry.isFile() ? [relative(root, path)] : [];
    });
}

function files() {
    if (existsSync(join(root, '.git'))) {
        const listed = execFileSync('git', ['-C', root, 'ls-files', '-z', '--cached', '--others', '--exclude-standard'], { encoding: 'utf8' });
        return listed.split('\0').filter((path) => path && !path.split('/').some((part) => skipped.has(part)));
    }
    return walk(root);
}

const owner = kit.owner.toLowerCase();
const repo = kit.repo;
// [the URL as written, its owner, its repository name]
const patterns = [
    /https?:\/\/(?:www\.)?github\.com\/([A-Za-z0-9-]+)\/([A-Za-z0-9._-]+)/g,
    /https?:\/\/raw\.githubusercontent\.com\/([A-Za-z0-9-]+)\/([A-Za-z0-9._-]+)/g,
];
const pages = /https?:\/\/([A-Za-z0-9-]+)\.github\.io\/([A-Za-z0-9._-]+)/g;

/** The URLs of `line` that name this repository in another case than manifest.json's homepage. */
function stale(line) {
    const found = [];
    const consider = (url, urlOwner, urlRepo) => {
        const name = urlRepo.replace(/\.git$/, '').replace(/\.+$/, '');
        const miscased = urlOwner.toLowerCase() === owner && name.toLowerCase() === repo.toLowerCase() && name !== repo;
        if (miscased) {
            found.push(url);
        }
    };
    for (const pattern of patterns) {
        for (const match of line.matchAll(pattern)) {
            consider(match[0], match[1], match[2]);
        }
    }
    for (const match of line.matchAll(pages)) {
        consider(match[0], match[1], match[2]);
    }
    return found;
}

const problems = [];
for (const path of files().sort()) {
    const absolute = join(root, path);
    if (!existsSync(absolute) || !statSync(absolute).isFile()) {
        continue; // deleted in the working tree
    }
    const content = readFileSync(absolute);
    if (content.includes(0)) {
        continue; // binary
    }
    let history = false;
    content.toString('utf8').split('\n').forEach((line, index) => {
        if (path === 'CHANGELOG.md') {
            history ||= /^## \[\d+\.\d+\.\d+\]/.test(line);
            if (history && !/^\[[^\]]+\]: /.test(line)) {
                return;
            }
        }
        for (const url of stale(line)) {
            problems.push(`${path}:${index + 1}: ${url}`);
        }
    });
}

if (problems.length > 0) {
    console.error(`URLs of the kit's repository that are not manifest.json's homepage (${kit.homepage}):`);
    for (const problem of problems) {
        console.error(`  ${problem}`);
    }
    console.error('Point each one at the homepage (its owner and repository name, as written there).');
    process.exit(1);
}
console.log(`name-check: every URL of the kit's repository is ${kit.homepage} (${kit.name}).`);
