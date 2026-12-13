/*
 * What the specs cover, in one place: the kit's recipes, every README example, and the layout fixture's pages
 * screenshotted at each viewport. examples/baselines.spec.ts checks that every committed screenshot belongs to one
 * of them.
 */
import { execFileSync } from 'node:child_process';
import { createHash, randomBytes } from 'node:crypto';
import { existsSync, mkdirSync, readdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import labPages from '../../config/tests/lab-pages.json' with { type: 'json' };

export const root = fileURLToPath(new URL('../..', import.meta.url));

// Recipes as the UX Toolkit discovers them: "<dir>/manifest.json" at depth 1 of the kit root.
export const recipes = readdirSync(root, { withFileTypes: true })
    .filter((entry) => entry.isDirectory() && existsSync(join(root, entry.name, 'manifest.json')))
    .map((entry) => entry.name)
    .sort();

// The README examples as the test host renders them, cached by an input hash of every manifest, README, and
// discovery source file so repeated `--list` calls and parallel workers share one `bin/console app:examples` run.
function loadExamples(): { recipe: string; id: string }[] {
    const phpBinary = process.env.PHP_BINARY ?? 'php';
    const hash = createHash('sha256');
    hash.update(`${phpBinary}\0`);
    for (const file of ['manifest.json', 'test-host/composer.lock', 'test-host/src/Command/ExamplesCommand.php', 'tools/kit/KitReader.php']) {
        const full = join(root, file);
        if (existsSync(full)) {
            hash.update(`${file}\0`);
            hash.update(readFileSync(full));
        }
    }
    for (const recipe of recipes) {
        for (const rel of [`${recipe}/manifest.json`, `${recipe}/README.md`]) {
            const full = join(root, rel);
            if (existsSync(full)) {
                hash.update(`${rel}\0`);
                hash.update(readFileSync(full));
            }
        }
    }
    const cacheDir = join(root, 'tests', '.prepare');
    const cacheFile = join(cacheDir, `examples-${hash.digest('hex').slice(0, 16)}.json`);
    if (existsSync(cacheFile)) {
        try {
            return JSON.parse(readFileSync(cacheFile, 'utf8')) as { recipe: string; id: string }[];
        } catch {
            // fall through and regenerate cleanly
        }
    }
    const raw = execFileSync(phpBinary, ['bin/console', 'app:examples'], { cwd: join(root, 'test-host'), encoding: 'utf8' });
    const parsed = JSON.parse(raw) as { recipe: string; id: string }[];
    try {
        mkdirSync(cacheDir, { recursive: true });
        const tmp = `${cacheFile}.${process.pid}.${randomBytes(4).toString('hex')}`;
        writeFileSync(tmp, raw);
        renameSync(tmp, cacheFile);
    } catch {
        // cache is strictly an optimization
    }
    return parsed;
}

export const examples: { recipe: string; id: string }[] = loadExamples();

/**
 * The page rendering README example `id` of `recipe` alone (test-host/src/Controller/PreviewController.php), in `theme`:
 * what the examples' screenshots and the recipe specs open.
 */
export const previewUrl = (recipe: string, id: string, theme: 'light' | 'dark' = 'light') => `/preview/${recipe}/${id}?theme=${theme}`;

// The layout fixture (/lab/layouts): each of the kit's five page layouts as a minimal page holding the blocks it is
// made for (lab.layouts.spec.ts). The error page answers 404 on purpose. Its routes are the ones lab-pages.json lists
// (LabPageInventoryTest, the axe scan); `layoutPages` names them for the specs, and lab.layouts.spec.ts checks that the
// names cover exactly those routes.
export const layoutRoutePaths: string[] = labPages.filter((path) => path.startsWith('/lab/layouts/'));
export const layoutPages = {
    app: '/lab/layouts/app',
    'settings-profile': '/lab/layouts/settings/profile',
    'settings-two': '/lab/layouts/settings/two',
    'settings-three': '/lab/layouts/settings/three',
    login: '/lab/layouts/auth/login',
    signup: '/lab/layouts/auth/signup',
    'forgot-password': '/lab/layouts/auth/forgot-password',
    blank: '/lab/layouts/blank',
    error: '/lab/layouts/error',
} as const;
// One page of each layout, screenshotted at each viewport (examples/pages.spec.ts) into layout-screenshots/ beside it
export const layoutScreenshotPages = {
    app: layoutPages.app,
    settings: layoutPages['settings-profile'],
    auth: layoutPages.login,
    blank: layoutPages.blank,
    error: layoutPages.error,
} as const;
export const layoutScreenshots = ['tests', 'e2e', 'examples', 'layout-screenshots'];
export const viewports = { desktop: { width: 1280, height: 800 }, mobile: { width: 390, height: 844 } };
