import { defineConfig } from '@playwright/test';

const wsEndpoint = process.env.PW_BROWSER_WS_ENDPOINT;

export default defineConfig({
    testDir: '.',
    projects: [...['blank', 'website'].map(template => ({
        name: `fasttrack-${template}`,
        testMatch: [`${template}.spec.mjs`, 'mate.spec.mjs'],
    })), { name: 'fasttrack-recovery', testMatch: 'recovery.spec.mjs' }],
    workers: 1,
    retries: 0,
    forbidOnly: Boolean(process.env.CI),
    timeout: 120_000,
    use: {
        browserName: 'chromium',
        colorScheme: 'light',
        // The generated Caddy instance issues its own local development certificate.
        ignoreHTTPSErrors: true,
        ...(wsEndpoint ? { connectOptions: { wsEndpoint } } : {
            launchOptions: { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH },
        }),
    },
});
