import { randomUUID } from 'node:crypto';
import { existsSync } from 'node:fs';
import { mkdir, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { expect } from '@playwright/test';

export async function addFirstRoute(page, app) {
    const response = await page.goto(app.url);
    expect([200, 404], 'Blank application responds without a server failure').toContain(response.status());
    for (const path of ['templates/site/home.html.twig', 'templates/site/_menu.html.twig', 'packages/website']) {
        expect(existsSync(join(app.directory, path)), `Blank project omits the website source ${path}`).toBe(false);
    }
    for (const path of ['/about', '/help', '/contact']) {
        expect((await page.request.get(new URL(path, app.url).href)).status(),
            `Blank project has no website route at ${path}`).toBe(404);
    }
    const marker = `Owner route ${randomUUID()}`;
    const url = new URL('/my-first-route', app.url).href;
    expect((await page.request.get(url)).status()).toBe(404);
    const controllers = join(app.directory, 'src/Controller');
    await mkdir(controllers, { recursive: true });
    await writeFile(join(controllers, 'FirstRouteController.php'), String.raw`<?php
namespace App\Controller;

use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\Routing\Attribute\Route;

final class FirstRouteController
{
    #[Route('/my-first-route', name: 'app_first_route', methods: ['GET'])]
    public function __invoke(): Response
    {
        return new Response('${marker}');
    }
}
`, { flag: 'wx' });
    await expect.poll(async () => (await page.goto(url)).status(), {
        message: 'The running application discovers its new host-owned route',
        timeout: 30_000,
    }).toBe(200);
    await expect(page.getByText(marker, { exact: true })).toBeVisible();
}
