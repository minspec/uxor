import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { defineConfig } from '@playwright/test';
import { fileURLToPath } from 'node:url';

const repoRoot = fileURLToPath(new URL('..', import.meta.url));
const projectConfig = JSON.parse(readFileSync(join(repoRoot, 'config/project/project.json'), 'utf8'));
const basePath = new URL(projectConfig.docsUrl).pathname.replace(/\/?$/, '/');
const port = Number(process.env.WEBSITE_PORT ?? projectConfig.ports.website);
const origin = `http://127.0.0.1:${port}`;
const browserEndpoint = process.env.PW_BROWSER_WS_ENDPOINT;

export default defineConfig({
    testDir: './tests/browser',
    outputDir: fileURLToPath(new URL('../test-results/website', import.meta.url)),
    fullyParallel: true,
    forbidOnly: !!process.env.CI,
    workers: 4,
    use: {
        baseURL: `${origin}${basePath}`,
        browserName: 'chromium',
        serviceWorkers: 'block',
        ...(browserEndpoint ? { connectOptions: { wsEndpoint: browserEndpoint, ...(process.env.PW_DIRECT_NETWORK ? {} : { exposeNetwork: '<loopback>' }) } } : {}),
    },
    webServer: {
        command: `python3 website/tests/browser/serve.py ${port}`,
        cwd: repoRoot,
        url: `${origin}${basePath}`,
        reuseExistingServer: false,
    },
});
