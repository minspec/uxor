/*
 * What the specs cover, in one place: the kit's recipes, every README example, and the /demo pages screenshotted at
 * each viewport. examples/baselines.spec.ts checks that every committed screenshot belongs to one of them.
 */
import { execFileSync } from 'node:child_process';
import { existsSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import labPages from './lab-pages.json' with { type: 'json' };

export const root = fileURLToPath(new URL('../..', import.meta.url));

// Recipes as the UX Toolkit discovers them: "<dir>/manifest.json" at depth 1 of the kit root.
export const recipes = readdirSync(root, { withFileTypes: true })
    .filter((entry) => entry.isDirectory() && existsSync(join(root, entry.name, 'manifest.json')))
    .map((entry) => entry.name)
    .sort();

// The README examples as the demo renders them. PHP_BINARY lets a machine without PHP 8.4 on its PATH point at
// another binary or wrapper.
export const examples: { recipe: string; id: string }[] = JSON.parse(
    execFileSync(process.env.PHP_BINARY ?? 'php', ['bin/console', 'app:examples'], { cwd: join(root, 'demo'), encoding: 'utf8' }),
);

/**
 * The page rendering README example `id` of `recipe` alone (demo/src/Controller/PreviewController.php), in `theme`:
 * what the examples' screenshots and the recipe specs open.
 */
export const previewUrl = (recipe: string, id: string, theme: 'light' | 'dark' = 'light') => `/preview/${recipe}/${id}?theme=${theme}`;

// The layouts and blocks as pages of the /demo application (examples/pages.spec.ts)
export const demoPages = {
    dashboard: '/demo',
    login: '/demo/login',
    signup: '/demo/signup',
    'forgot-password': '/demo/forgot-password',
    'settings-profile': '/demo/settings/profile',
    'settings-notifications': '/demo/settings/notifications',
    'settings-billing': '/demo/settings/billing',
    'not-found': '/demo/not-found',
    blank: '/demo/blank',
};

// The shell, accessibility and favicon checks also exercise routes without a screenshot baseline.
export const demoRoutePaths = [...Object.values(demoPages), '/demo/revenue-assistant'];
export const demoAppScreenshots = ['tests', 'e2e', 'examples', 'demo-app-screenshots'];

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
export const viewports = { desktop: { width: 1280, height: 800 }, mobile: { width: 390, height: 844 } };
