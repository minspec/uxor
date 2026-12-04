import { test } from './project.mjs';
import { paintedTheme, themeControl, visitWebsite } from './website.mjs';
import { editContactLabel, editWebsite } from './edit.mjs';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { expect } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';

test('Composer identifies the generated website as its root project', async ({ app }) => {
    const root = await app.compose('exec', '-T', 'php', 'php', '-r',
        String.raw`require 'vendor/autoload.php'; echo json_encode(Composer\InstalledVersions::getRootPackage());`);
    expect(JSON.parse(root)).toMatchObject({ name: 'xormania/website', type: 'project' });
});

test('The About page renders through an app-owned controller with an injected Twig environment', async ({ app }) => {
    // Use the controller selected by the live kernel rather than prescribing a class or service name.
    const result = await app.compose('exec', '-T', 'php', 'php', '-r', String.raw`
        require 'vendor/autoload.php';
        (new Symfony\Component\Dotenv\Dotenv())->bootEnv('.env');
        $kernel = new App\Kernel('dev', true);
        $request = Symfony\Component\HttpFoundation\Request::create('/about');
        $response = $kernel->handle($request);
        $controller = $request->attributes->get('_controller');
        [$class, $action] = is_array($controller) ? $controller : array_pad(explode('::', $controller, 2), 2, '__invoke');
        $type = new ReflectionClass($class);
        $file = $type->getFileName();
        $owned = $file && str_starts_with($file, realpath('.').'/') && !str_starts_with($file, realpath('vendor').'/');
        $twig = false;
        foreach (array_filter([$type->getConstructor(), $type->getMethod($action)]) as $method) {
            foreach ($method->getParameters() as $parameter) {
                $hint = $parameter->getType();
                if ($hint instanceof ReflectionNamedType && is_a($hint->getName(), Twig\Environment::class, true)) {
                    $twig = true;
                }
            }
        }
        echo json_encode(['status' => $response->getStatusCode(), 'appOwned' => $owned, 'injectsTwig' => $twig]);
        $kernel->terminate($request, $response);
    `);
    expect(JSON.parse(result)).toEqual({ status: 200, appOwned: true, injectsTwig: true });
});

test('The generated website declares the runtime dependencies that render its pages and styles', async ({ app }) => {
    const manifest = JSON.parse(await readFile(join(app.directory, 'composer.json'), 'utf8'));
    for (const dependency of ['symfony/twig-bundle', 'symfony/asset-mapper', 'symfonycasts/tailwind-bundle']) {
        expect(manifest.require?.[dependency], `The generated application requires ${dependency}`).toBeTruthy();
    }
});

test('The generated website includes the selected UXor notices alongside the host license', async ({ app }) => {
    for (const name of ['LICENSE', 'NOTICE']) {
        const selected = execFileSync('git', ['show', `${app.revision}:${name}`], { encoding: 'utf8' });
        expect(await readFile(join(app.directory, 'licenses/uxor', name), 'utf8')).toBe(selected);
        const atRoot = await readFile(join(app.directory, name), 'utf8').catch(error => {
            if (error.code !== 'ENOENT') throw error;
        });
        expect(atRoot, `The website leaves the app-root ${name} to the host`).not.toBe(selected);
    }
});

test('Visitors can follow, directly open, reload and return home from every website page', async ({ page, app }) => {
    await visitWebsite(page, app.url);
});

test('Turbo restores Help with closed answers and a working theme control after Back', async ({ page, app }) => {
    await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'reduce' });
    const helpUrl = new URL('/help', app.url).href;
    const aboutUrl = new URL('/about', app.url).href;
    expect((await page.goto(helpUrl)).status()).toBe(200);
    const navigation = page.getByRole('navigation');
    const heading = page.getByRole('main').getByRole('heading', { level: 1 });
    const helpTitle = (await heading.innerText()).trim();
    const current = navigation.getByRole('link').and(page.locator('[aria-current="page"]'));
    await expect(current).toHaveText('Help');
    const toggle = themeControl(page);
    await toggle.click();
    await expect.poll(() => paintedTheme(page)).toBe('dark');

    const details = page.getByRole('main').locator('details').first();
    const question = details.locator('summary');
    await expect(question).toBeVisible();
    await expect(details).toHaveJSProperty('open', false);
    await question.click();
    await expect(details).toHaveJSProperty('open', true);
    const questionText = await question.innerText();
    const answerText = (await details.innerText()).replace(questionText, '').trim();
    expect(answerText).not.toBe('');
    // A full load loses the window probe. Only Help's cached DOM retains the question marker.
    const marker = randomUUID();
    await question.evaluate((element, value) => element.setAttribute('data-visit-probe', value), marker);
    await page.evaluate(() => {
        window.websiteTurboVisits = [];
        document.addEventListener('turbo:load', () => window.websiteTurboVisits.push(location.pathname));
    });
    const visits = () => page.evaluate(() => window.websiteTurboVisits?.slice(-2) ?? []);

    await navigation.getByRole('link', { name: 'About', exact: true }).click();
    await expect(page).toHaveURL(aboutUrl);
    await expect(current).toHaveText('About');
    await expect(heading).not.toHaveText(helpTitle);
    await expect.poll(visits, { message: 'Turbo reports the same-document visit to About' }).toContain('/about');

    await page.goBack();
    await expect(page).toHaveURL(helpUrl);
    await expect(heading).toHaveText(helpTitle);
    await expect(current).toHaveText('Help');
    await expect.poll(visits).toEqual(['/about', '/help']);
    await expect(question).toHaveAttribute('data-visit-probe', marker);
    await expect(page.getByRole('main').locator('details[open]')).toHaveCount(0);
    await question.click();
    await expect(details).toHaveJSProperty('open', true);
    await expect(details).toContainText(answerText);
    await expect.poll(() => paintedTheme(page)).toBe('dark');
    await toggle.click();
    await expect.poll(() => paintedTheme(page)).toBe('light');
});

test('A keyboard user can switch the visible theme and keep it across navigation and reload', async ({ page, app }) => {
    await page.emulateMedia({ colorScheme: 'dark', reducedMotion: 'reduce' });
    await page.goto(app.url);
    const toggle = themeControl(page);
    await expect(toggle).toBeVisible();
    await expect.poll(() => paintedTheme(page)).toBe('dark');
    await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'reduce' });
    await expect.poll(() => paintedTheme(page)).toBe('light');
    // Reach the control through normal sequential keyboard navigation.
    const stops = await page.locator('a, button, input, select, textarea, [tabindex], summary').count();
    for (let i = 0; i <= stops; i++) {
        await page.keyboard.press('Tab');
        if (await toggle.evaluate(control => control === document.activeElement)) break;
    }
    await expect(toggle).toBeFocused();
    await page.keyboard.press('Space');
    await expect.poll(() => paintedTheme(page)).toBe('dark');
    await page.getByRole('navigation').getByRole('link', { name: 'About', exact: true }).click();
    await expect(page).toHaveURL(new URL('/about', app.url).href);
    await expect.poll(() => paintedTheme(page)).toBe('dark');
    await page.reload();
    await expect.poll(() => paintedTheme(page)).toBe('dark');
    await toggle.click();
    await expect.poll(() => paintedTheme(page)).toBe('light');
});

test('A visitor can reach Help from the navigation on a narrow screen', async ({ page, app }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(app.url);
    const help = page.getByRole('navigation').getByRole('link', { name: 'Help', exact: true });
    const menu = page.getByRole('button', { name: /menu|navigation/i });
    if (!await help.isVisible() && await menu.isVisible()) await menu.click();
    await expect(help).toBeVisible();
    await help.click();
    await expect(page).toHaveURL(new URL('/help', app.url).href);
    await expect(page.getByRole('main').getByRole('heading', { level: 1 })).toBeVisible();
});

test('Host edits to two pages and shared navigation persist with the chosen theme after a stop and start', async ({ page, app }) => {
    const info = test.info();
    await editWebsite(page, app, async name => {
        const label = `${name}-edited-${app.revision}`;
        const path = info.outputPath(label + '.png');
        await page.screenshot({ path });
        await info.attach(label, { path, contentType: 'image/png' });
    });
});

test('The production build renders all four edited pages and their compiled styles without development tools', async ({ page, app }) => {
    test.setTimeout(450_000);
    const dockerfile = await readFile(join(app.directory, 'Dockerfile'), 'utf8');
    const preparation = [...dockerfile.matchAll(/^RUN[ \t]+<<-?['"]?(\w+)['"]?[ \t]*\r?\n([\s\S]*?)^[ \t]*\1[ \t]*\r?$/gm)]
        .map(match => match[2])
        .filter(script => /composer run-script\b.*\bpost-install-cmd\b/.test(script) && /\bbin\/console asset-map:compile\b/.test(script));
    expect(preparation, 'The generated Dockerfile has one production preparation block for Composer and AssetMapper').toHaveLength(1);
    const directory = (await app.compose('exec', '-T', 'php', 'mktemp', '-d', '/tmp/website-deploy.XXXXXXXX')).trim();
    const prod = (...args) => app.compose('exec', '-T', '-w', directory, '-e', 'APP_ENV=prod', '-e', 'APP_DEBUG=0', 'php', ...args);
    try {
        // Stage application inputs only. The production scripts must supply vendors and all built assets.
        await app.compose('exec', '-T', 'php', 'bash', '-o', 'pipefail', '-c',
            'tar --exclude=assets/vendor --exclude=public/assets --exclude=config/secrets --exclude=".env*" ' +
            '--exclude="*.pem" --exclude=auth.json -cf - assets bin composer.json composer.lock config importmap.php ' +
            'licenses public src symfony.lock templates | tar -xf - -C "$1"',
            'deploy', directory);
        await prod('php', '-r', String.raw`
            file_put_contents('.env', "APP_ENV=prod\nAPP_DEBUG=0\nDEFAULT_URI=http://localhost\nAPP_SECRET=".bin2hex(random_bytes(32))."\n");
        `);
        const edits = [];
        const marker = randomUUID();
        for (const [path, template] of [['/', 'home'], ['/about', 'about'], ['/help', 'help'], ['/contact', 'contact']]) {
            const response = await page.goto(new URL(path, app.url).href);
            expect(response.status()).toBe(200);
            const original = (await page.getByRole('main').getByRole('heading', { level: 1 }).innerText()).trim();
            const title = `Owner ${template} ${marker}`;
            edits.push({ path, file: `templates/site/${template}.html.twig`, original, title });
        }
        const contact = 'Owner contact ' + marker;
        const menuPath = 'templates/site/_menu.html.twig';
        const sharedMenu = await readFile(join(app.directory, menuPath), 'utf8');
        await prod('php', '-r', 'file_put_contents($argv[1], $argv[2]);', menuPath, editContactLabel(sharedMenu, contact));
        await prod('php', '-r', String.raw`
            foreach (json_decode($argv[1], true, flags: JSON_THROW_ON_ERROR) as $edit) {
                $text = str_replace($edit['original'], $edit['title'], file_get_contents($edit['file']), $count);
                if (!$count) throw new RuntimeException('The host template must contain its rendered heading: '.$edit['file']);
                file_put_contents($edit['file'], $text);
            }
        `, JSON.stringify(edits));
        await prod('test', '-s', 'composer.lock');
        await prod('composer', 'install', '--no-dev', '--no-scripts', '--no-autoloader', '--prefer-dist', '--no-interaction', '--no-progress');
        await prod('bash', '-euo', 'pipefail', '-c', preparation[0]);
        const installed = JSON.parse(await prod('php', '-r', String.raw`
            require 'vendor/autoload.php';
            echo json_encode([Composer\InstalledVersions::isInstalled('xormania/uxor'),
                Composer\InstalledVersions::isInstalled('symfony/ai-mate'), file_exists('vendor/bin/mate')]);
        `));
        expect(installed, 'A production deployment excludes the UXor package, Mate package and Mate command').toEqual([false, false, false]);
        const routes = JSON.parse(await prod('php', '-r', String.raw`
            require 'vendor/autoload.php';
            (new Symfony\Component\Dotenv\Dotenv())->bootEnv('.env');
            $kernel = new App\Kernel('prod', false);
            $pages = [];
            foreach (json_decode($argv[1], true, flags: JSON_THROW_ON_ERROR) as $edit) {
                $request = Symfony\Component\HttpFoundation\Request::create($edit['path']);
                $response = $kernel->handle($request);
                $doc = new DOMDocument();
                $doc->loadHTML($response->getContent(), LIBXML_NOERROR | LIBXML_NOWARNING | LIBXML_NONET);
                $xpath = new DOMXPath($doc);
                $styles = [];
                foreach ($xpath->query('//link[@rel="stylesheet"]/@href') as $href) {
                    $url = parse_url($href->value);
                    if (isset($url['host']) || !str_starts_with($url['path'], '/')) continue;
                    $file = 'public'.rawurldecode($url['path']);
                    $styles[$url['path']] = is_file($file) && filesize($file) > 0;
                }
                $pages[$edit['path']] = ['status' => $response->getStatusCode(),
                    'heading' => $xpath->evaluate('normalize-space(//main//h1)'),
                    'body' => $xpath->evaluate('normalize-space(//main)'), 'styles' => $styles,
                    'contactLinks' => array_map(fn ($link) => trim($link->textContent), iterator_to_array($xpath->query('//nav//a[@href="/contact"]')))];
                if ($edit['path'] === '/' && ($action = $xpath->query('//main//a[@href]')->item(0))) {
                    $pages['/']['actionHtml'] = $doc->saveHTML($action);
                }
                $kernel->terminate($request, $response);
            }
            $kernel->shutdown();
            echo json_encode($pages, JSON_THROW_ON_ERROR);
        `, JSON.stringify(edits)));
        for (const { path, title } of edits) {
            const rendered = routes[path];
            expect(rendered, path).toMatchObject({ status: 200, heading: title });
            expect(rendered.contactLinks, `Shared navigation on ${path}`).toContain(contact);
            expect(rendered.body.replace(title, '').trim(), `Content beyond the edited heading on ${path}`).not.toBe('');
            expect(Object.keys(rendered.styles).length, `Linked production styles on ${path}`).toBeGreaterThan(0);
            expect(Object.values(rendered.styles), `Every local stylesheet exists under the deployed public directory on ${path}`).not.toContain(false);
        }
        // Compare the actual Home action before and after applying the production response's local styles.
        expect(routes['/'].actionHtml, 'Home presents a primary action in its content').toBeTruthy();
        await page.goto('about:blank');
        await page.setContent(routes['/'].actionHtml);
        const action = page.getByRole('link');
        await expect(action).toBeVisible();
        await expect(action).toHaveAccessibleName(/\S/);
        const paint = () => action.evaluate(link => {
            const canvas = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
            const style = getComputedStyle(link);
            return [style.color, style.backgroundColor].map(color => {
                canvas.clearRect(0, 0, 1, 1);
                canvas.fillStyle = color;
                canvas.fillRect(0, 0, 1, 1);
                return [...canvas.getImageData(0, 0, 1, 1).data];
            });
        });
        const [plainInk, plainFill] = await paint();
        for (const url of Object.keys(routes['/'].styles)) {
            const css = await prod('cat', '--', 'public' + decodeURIComponent(url));
            await page.addStyleTag({ content: css });
        }
        const [ink, fill] = await paint();
        expect(fill[3], 'The stock primary action has a visible fill').toBeGreaterThan(0);
        expect(fill).not.toEqual(plainFill);
        expect(ink).not.toEqual(plainInk);
        expect(ink.slice(0, 3)).not.toEqual(fill.slice(0, 3));
    } finally {
        await app.compose('exec', '-T', 'php', 'rm', '-rf', '--', directory);
    }
});
