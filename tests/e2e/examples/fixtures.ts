/*
 * Adapted from symfony/ux src/Toolkit/assets/test/browser/fixtures.ts (f152d0b).
 * These fixtures support UXor's local recipe specs and checked-in screenshot baselines; page setup, clocks,
 * request blocking and error checks evolve with UXor's requirements. Local behavior:
 * - gotoExample('<kit>/<recipe>/<example>') opens this test host's /preview/<recipe>/<example>
 *   (the kit segment, "uxor" in this repository's specs, is ignored);
 * - screenshot names drop the kit segment: <recipe>/tests/screenshots/<file>.png;
 * - the page checks are the smoke project's (tests/e2e/fixtures.ts guardPage()): a Content Security Policy
 *   violation (the test host enforces a strict policy) and a failed local request fail the test too.
 */
import { expect, type Page } from '@playwright/test';
import { createWarmTurboTest, guardedTest } from '../fixtures';
import { previewUrl } from '../inventory';

export type Theme = 'light' | 'dark';

export const themes: Theme[] = ['light', 'dark'];

type GotoExampleOptions = {
    theme?: Theme;
    timers?: 'real' | 'fake';
};

type Fixtures = {
    gotoExample: (path: string, options?: GotoExampleOptions) => Promise<void>;
};

type StateOptions = {
    example: string;
    state: string;
    act: (page: Page) => Promise<void>;
};

/** A screenshot test's details: its baseline, and the @screenshot tag that keeps it out of Firefox and WebKit (playwright.config.ts). */
export const screenshotAnnotation = (name: string[]) => ({
    tag: '@screenshot',
    annotation: { type: 'screenshot', description: name.join('/') },
});

const FIXED_TIME = new Date('2026-03-15T10:00:00Z');

/** '<kit>/<recipe>/<example>' or '<recipe>/<example>' => ['<recipe>', '<example>'] */
const recipeAndExample = (path: string): [string, string] => {
    const parts = path.split('/');

    return [parts[parts.length - 2], parts[parts.length - 1]];
};

/** '<kit>/<recipe>' or '<recipe>' => '<recipe>' */
const recipeName = (recipe: string): string => recipe.split('/').pop() as string;

export const test = guardedTest.extend<Fixtures>({
    gotoExample: async ({ page }, use) => {
        await use(async (path, { theme = 'light', timers = 'real' } = {}) => {
            const [recipe, example] = recipeAndExample(path);

            // reduced motion: charts draw at once instead of animating into place
            await page.emulateMedia({ colorScheme: theme, reducedMotion: 'reduce' });
            // Any Playwright clock fakes requestAnimationFrame, which then fires without a real render.
            if ('fake' === timers) {
                await page.clock.install({ time: FIXED_TIME });
            }

            await page.goto(previewUrl(recipe, example, theme));
            const hasEditorPreview = await page.evaluate(async () => {
                await document.fonts.ready;
                return null !== document.querySelector('[data-uxor-editor-target="preview"]');
            });

            if ('fake' === timers) {
                await page.clock.runFor(1000);
            }
            // lazy controllers load after the page: an editor replaces its server-rendered content once mounted
            if (hasEditorPreview) {
                await expect(page.locator('[data-uxor-editor-target="preview"]')).toHaveCount(0);
            }
        });
    },
});

const warmFakeBase = createWarmTurboTest({ timers: 'fake', fixedTime: FIXED_TIME });
const warmRealBase = createWarmTurboTest({ timers: 'real' });

/** Warm per-worker preview test with fake timers fixed at FIXED_TIME (for examples.spec.ts). */
export const warmExampleTest = warmFakeBase.extend<Fixtures>({
    gotoExample: async ({ page, warmVisit }, use) => {
        await use(async (path, { theme = 'light', timers = 'fake' } = {}) => {
            const [recipe, example] = recipeAndExample(path);
            const { hasEditorPreview } = await warmVisit(previewUrl(recipe, example, theme), {
                theme,
                reducedMotion: 'reduce',
                waitForFonts: true,
            });
            if ('fake' === timers) {
                await page.clock.runFor(1000);
            }
            // lazy controllers load after the page: an editor replaces its server-rendered content once mounted
            if (hasEditorPreview) {
                await expect(page.locator('[data-uxor-editor-target="preview"]')).toHaveCount(0);
            }
        });
    },
});

/** Warm per-worker preview test with real timers (for fit.spec.ts). */
export const warmPreviewTest = warmRealBase.extend<Fixtures>({
    gotoExample: async ({ page, warmVisit }, use) => {
        await use(async (path, { theme = 'light' } = {}) => {
            const [recipe, example] = recipeAndExample(path);
            const { hasEditorPreview } = await warmVisit(previewUrl(recipe, example, theme), {
                theme,
                reducedMotion: 'reduce',
                waitForFonts: true,
            });
            // lazy controllers load after the page: an editor replaces its server-rendered content once mounted
            if (hasEditorPreview) {
                await expect(page.locator('[data-uxor-editor-target="preview"]')).toHaveCount(0);
            }
        });
    },
});

let currentRecipe: string | null = null;

/**
 * Groups the tests of a recipe spec, so `--grep <kit>/<recipe>` selects them and `testState()` knows the recipe.
 */
export function describeRecipe(recipe: string, callback: () => void): void {
    test.describe(recipe, () => {
        currentRecipe = recipe;
        try {
            callback();
        } finally {
            currentRecipe = null;
        }
    });
}

/**
 * Screenshots a state that only an interaction reaches, in every theme.
 *
 * It opens `example` of the recipe, runs `act` (the interaction and its assertions),
 * then compares the page with `<recipe>/tests/screenshots/<example>-<state>-<theme>.png`.
 */
export function testState(title: string, { example, state, act }: StateOptions): void {
    const recipe = currentRecipe;
    if (null === recipe) {
        throw new Error('testState() must be called inside describeRecipe().');
    }

    for (const theme of themes) {
        const name = [recipeName(recipe), 'tests', 'screenshots', `${example}-${state}-${theme}.png`];

        test(`${title} (${theme})`, screenshotAnnotation(name), async ({ page, gotoExample }) => {
            await gotoExample(`${recipe}/${example}`, { theme });
            await act(page);

            await expect(page).toHaveScreenshot(name, { fullPage: true });
        });
    }
}

export { decodedBackgroundImage, expectA11y, installMockClipboard } from '../fixtures';
export { expect };
