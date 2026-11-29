/*
 * The kit's five page layouts, one layout fixture page each (/lab/layouts), at desktop and phone width, compared with
 * layout-screenshots/<layout>-<viewport>.png beside this spec.
 */
import { layoutScreenshotPages, layoutScreenshots, viewports } from '../inventory';
import { expect, screenshotAnnotation, test } from './fixtures';

for (const [viewportName, viewport] of Object.entries(viewports)) {
    test.describe(viewportName, () => {
        test.use({ viewport, deviceScaleFactor: 1 });
        for (const [name, path] of Object.entries(layoutScreenshotPages)) {
            test.describe(name, () => {
                // the error page answers 404 on purpose
                test.use({ documentStatus: 'error' === name ? 404 : 200 });
                const screenshot = [...layoutScreenshots, `${name}-${viewportName}.png`];
                test(`${name} ${viewportName}`, screenshotAnnotation(screenshot), async ({ page }) => {
                    // reduced motion, as for the examples (gotoExample): the page enters without a transition, so two
                    // consecutive screenshots match
                    await page.emulateMedia({ reducedMotion: 'reduce' });
                    await page.goto(path);
                    await expect(page).toHaveScreenshot(screenshot);
                });
            });
        }
    });
}
