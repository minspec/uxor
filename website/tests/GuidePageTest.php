<?php

namespace UXor\Website\Tests;

use Symfony\Component\Filesystem\Filesystem;
use UXor\Website\Website;

final class GuidePageTest extends WebsiteTestCase
{
    public function testEachRegisteredGuideHasOneTitleAndLinksItsMarkdown(): void
    {
        foreach (self::guides() as $slug => $guide) {
            $source = file(self::source().'/'.$guide['file'], FILE_IGNORE_NEW_LINES);
            self::assertIsArray($source);
            self::assertStringStartsWith('# ', $source[0]);
            $title = substr($source[0], 2);
            $html = self::page($slug.'/index.html');
            $dom = \Dom\HTMLDocument::createFromString($html, LIBXML_NOERROR);
            self::assertCount(1, $dom->querySelectorAll('h1'), $slug);
            $heading = $dom->querySelector('h1');
            self::assertSame($title, $heading->textContent, $slug);
            self::assertSame(strtolower(str_replace(' ', '-', $title)), $heading->getAttribute('id'), $slug);
            self::assertNotNull($dom->querySelector('a[type="text/markdown"][href="/uxor/'.$slug.'.md"]'), $slug);
            self::assertStringStartsWith('# '.$title."\n", self::page($slug.'.md'));

            preg_match_all('/(?<![\w-])id="([^"]+)"/', $html, $ids);
            self::assertSame(array_unique($ids[1]), $ids[1], $slug.': unique ids');
            foreach ($dom->querySelectorAll('a[href]') as $link) {
                self::assertMatchesRegularExpression('#^(?:https?:|mailto:|/|\#)#', $link->getAttribute('href'));
            }
            self::assertNotNull($dom->querySelector('nav[aria-label="Main"] a[href="/uxor/#guides"]'), $slug);
        }
    }

    public function testTheGuideDirectoryGroupsTheCatalogEntriesByTheirDeclaredSections(): void
    {
        $dom = \Dom\HTMLDocument::createFromString(self::page('index.html'), LIBXML_NOERROR);
        $directory = $dom->querySelector('main #guides');
        self::assertNotNull($directory);
        $expected = [];
        foreach (self::guides() as $slug => $guide) {
            $expected[$guide['section']][] = '/uxor/'.$slug.'/';
            $link = $directory->querySelector('a[href="/uxor/'.$slug.'/"]');
            self::assertNotNull($link, $slug);
            self::assertStringContainsString($guide['title'], $link->textContent);
            self::assertStringContainsString($guide['description'], $directory->textContent);
        }

        $actual = [];
        $current = '';
        foreach ($directory->querySelectorAll('h3, a[href]') as $element) {
            if ('h3' === $element->localName) {
                $current = trim($element->textContent);
            } elseif (str_starts_with($element->getAttribute('href'), '/uxor/')) {
                $actual[$current][] = $element->getAttribute('href');
            }
        }
        self::assertEqualsCanonicalizing($expected, $actual);
        $recipe = \Dom\HTMLDocument::createFromString(self::recipeHtml('button'), LIBXML_NOERROR);
        self::assertNotNull($recipe->querySelector('nav[aria-label="Main"] a[href="/uxor/#guides"]'));
    }

    public function testTheContentsLinksUseTheRenderedChapterHeadingsAndTheirUniqueIds(): void
    {
        $dom = \Dom\HTMLDocument::createFromString(self::page('nested-detail/index.html'), LIBXML_NOERROR);
        $headings = [];
        foreach ($dom->querySelectorAll('[data-testid="guide"] h2[id]') as $heading) {
            $headings['#'.$heading->getAttribute('id')] = trim($heading->textContent);
        }
        self::assertSame(['Local tools', 'Repeated heading', 'Repeated heading'], array_values($headings));
        $lists = $dom->querySelectorAll('nav[aria-label="On this page"] ul');
        self::assertGreaterThan(0, $lists->length);
        foreach ($lists as $list) {
            $links = [];
            foreach ($list->querySelectorAll('a') as $link) {
                $links[$link->getAttribute('href')] = trim($link->textContent);
            }
            self::assertSame($headings, $links);
        }
    }

    public function testTheInstallCommandsNameTheReleaseACopyOfOneShows(): void
    {
        foreach (['install/index.html', 'docs/index.html', 'install.md', 'docs.md'] as $page) {
            $content = self::page($page);
            self::assertStringContainsString('--kit=https://github.com/minspec/uxor:0.4.0', $content, $page);
            self::assertStringNotContainsString('uxor:&lt;version&gt;', $content);
            self::assertStringNotContainsString('uxor:<version>', $content);
        }
        self::assertStringContainsString('uxor:&lt;version&gt;', self::page('install/index.html', null, 'dev'));
        self::assertStringContainsString('uxor:<version>', self::page('install.md', null, 'dev'));
    }

    public function testTheGuidesLinksReachTheWebsitesPagesOrGitHub(): void
    {
        $guide = self::page('docs/index.html');
        self::assertStringContainsString('href="/uxor/install/"', $guide);
        self::assertStringContainsString('href="/uxor/r/dropzone/#in-a-live-component"', $guide);
        self::assertStringContainsString('id="in-a-live-component"', self::recipeHtml('dropzone'));
        self::assertStringContainsString('href="/uxor/changelog/"', $guide);
        $install = self::page('install/index.html');
        self::assertStringContainsString('href="/uxor/#recipes"', $install);
        self::assertStringContainsString('href="https://github.com/minspec/uxor/releases"', $install);
        self::assertStringContainsString('href="/uxor/application-testing/"', $install);

        $contributing = self::page('contributing/index.html');
        self::assertStringContainsString('href="/uxor/ci/"', $contributing);
        self::assertStringContainsString('href="/uxor/testing/"', $contributing);
        self::assertStringContainsString('href="/uxor/agent-assurance/"', $contributing);
        self::assertStringContainsString('href="https://github.com/minspec/uxor/blob/0.4.0/tools/check"', $contributing);
        $ci = self::page('ci/index.html');
        self::assertStringContainsString('href="/uxor/contributing/"', $ci);
        self::assertStringContainsString('href="/uxor/testing/#release-checks"', $ci);
        self::assertStringContainsString('href="https://github.com/minspec/uxor/blob/0.4.0/.github/workflows/ci.yml"', $ci);
        self::assertStringContainsString('](ci.md)', self::page('contributing.md'));
        self::assertStringContainsString('](https://github.com/minspec/uxor/blob/0.4.0/tools/check)', self::page('contributing.md'));
        self::assertStringContainsString('](contributing.md)', self::page('ci.md'));
        self::assertStringContainsString('](https://github.com/minspec/uxor/blob/0.4.0/.github/workflows/ci.yml)', self::page('ci.md'));
    }

    public function testContributingGuideOffersOnboardingTracksAndCrossLinksSiblingContributorGuides(): void
    {
        $contributingHtml = self::page('contributing/index.html');
        foreach ([
            'Track 1: Docs &amp; Website',
            'Track 2: Recipe &amp; PHP',
            'Track 3: Interactive &amp; E2E',
            './tools/check --changed',
            'composer -d website install',
            'website/vendor/bin/phpunit -c website/phpunit.xml.dist',
            'composer -d test-host install',
            'php tools/sync-test-host',
            'php test-host/bin/console tailwind:build',
            'CREATE_SNAPSHOTS=false test-host/vendor/bin/phpunit -c test-host/phpunit.dist.xml',
            'docker compose --project-directory test-host up --wait',
            'npx playwright test --project=smoke --project=examples --workers=2',
        ] as $expected) {
            self::assertStringContainsString($expected, $contributingHtml, 'contributing page includes '.$expected);
        }
        foreach ([
            './tools/doctor',
            './tools/dev',
            './tools/setup-agent',
            '--changed --json',
        ] as $unreleased) {
            self::assertStringNotContainsString($unreleased, $contributingHtml, 'contributing page omits unreleased command '.$unreleased);
        }

        foreach (['contributing', 'ci', 'testing', 'agent-assurance'] as $slug) {
            $dom = \Dom\HTMLDocument::createFromString(self::page($slug.'/index.html'), LIBXML_NOERROR);
            $hub = $dom->querySelector('nav[aria-label="Contributing guides"]');
            self::assertNotNull($hub, $slug.' renders the contributor guides hub');
            foreach (['contributing', 'ci', 'testing', 'agent-assurance'] as $sibling) {
                $link = $hub->querySelector('a[href="/uxor/'.$sibling.'/"]');
                self::assertNotNull($link, $slug.' links sibling contributor guide '.$sibling);
                if ($sibling === $slug) {
                    self::assertSame('page', $link->getAttribute('aria-current'), $slug.' marks current contributor guide');
                } else {
                    self::assertNull($link->getAttribute('aria-current'), $slug.' does not mark sibling '.$sibling.' as current');
                }
            }
        }

        foreach (['install', 'docs'] as $consumerSlug) {
            $dom = \Dom\HTMLDocument::createFromString(self::page($consumerSlug.'/index.html'), LIBXML_NOERROR);
            self::assertNull($dom->querySelector('nav[aria-label="Contributing guides"]'), $consumerSlug.' omits contributor hub');
        }
    }

    public function testNestedGuidesResolveSiblingAndRootLinksInHtmlAndMarkdown(): void
    {
        $start = self::page('nested-start/index.html');
        self::assertStringContainsString('href="/uxor/nested-detail/#local-tools"', $start);
        self::assertStringContainsString('id="local-tools"', self::page('nested-detail/index.html'));
        self::assertStringContainsString('href="/uxor/install/">Install</a>', $start);
        $portable = self::page('nested-start.md');
        self::assertStringContainsString('](nested-detail.md#local-tools)', $portable);
        self::assertStringContainsString('[Install](install.md)', $portable);
        self::assertStringContainsString('](nested-start.md)', self::page('nested-detail.md'));
    }

    public function testEachGuideIsPortableMarkdownBesideTheRecipes(): void
    {
        $markdown = self::page('docs.md');
        self::assertStringContainsString('](install.md)', $markdown);
        self::assertStringContainsString('](r/dropzone.md#in-a-live-component)', $markdown);
        self::assertStringContainsString('](changelog.md)', $markdown);
        $guideSlugs = implode('|', array_keys(self::guides()));
        self::assertDoesNotMatchRegularExpression('#\]\((?!https?:|mailto:|/|\#|(?:'.$guideSlugs.')\.md|r/[a-z0-9-]+\.md)#', $markdown);
        $install = self::page('install.md');
        self::assertStringContainsString('](application-testing.md)', $install);
        foreach (['docs/RECIPES.md', 'docs/PROJECT-AGENTS-SNIPPET.md'] as $document) {
            self::assertStringContainsString('](https://github.com/minspec/uxor/blob/0.4.0/'.$document.')', $install);
        }
        self::assertStringContainsString('](https://github.com/minspec/uxor/releases)', $install);
    }

    public function testTheHomeAndInstallPagesOfferBothQuickStartLanes(): void
    {
        $home = self::page('index.html');
        $homeDom = \Dom\HTMLDocument::createFromString($home, LIBXML_NOERROR);
        $agentLane = $homeDom->querySelector('#quickstart-agent');
        $recipesLane = $homeDom->querySelector('#install');
        self::assertNotNull($agentLane, 'homepage exposes Option 1 coding-agent quick start');
        self::assertNotNull($recipesLane, 'homepage exposes Option 2 recipes-only quick start');
        self::assertStringContainsString('composer require --dev minspec/uxor-companion', $agentLane->textContent);
        self::assertStringContainsString('allow-plugins.minspec/symple true', $agentLane->textContent);
        self::assertNotNull($agentLane->querySelector('a[href="/uxor/install/#optional-companion-packages"]'));
        self::assertCount(1, $recipesLane->querySelectorAll('pre'), '#install keeps one code block for copy-button checks');
        self::assertStringContainsString('php bin/console ux:install theme --kit=https://github.com/minspec/uxor:'.self::RELEASE, $recipesLane->textContent);
        self::assertNotNull($recipesLane->querySelector('a[href="/uxor/install/"]'));
        self::assertNotNull($recipesLane->querySelector('a[href="/uxor/llms.txt"]'));
        self::assertNotNull($recipesLane->querySelector('a[href="/uxor/recipes.json"]'));

        preg_match_all('/(?<![\w-])id="([^"]+)"/', $home, $ids);
        self::assertSame(array_unique($ids[1]), $ids[1], 'homepage keeps unique ids');

        $install = self::page('install/index.html');
        self::assertStringContainsString('composer require --dev minspec/uxor-companion', $install);
        self::assertStringContainsString('uxor-setup', $install);
        self::assertStringContainsString('Option 2 — Recipes only', $install);
    }

    public function testHistoricalPinnedRepositoryLinksInChangelogKeepTheirOriginalReleaseRef(): void
    {
        $source = file_get_contents(self::source().'/CHANGELOG.md');
        self::assertIsString($source);
        preg_match_all('#https://github\.com/xormania/uxor/blob/0\.3\.7/[^\s)]+#', $source, $matches);
        self::assertNotEmpty($matches[0], 'CHANGELOG.md contains historical 0.3.7 blob links');
        foreach (array_unique($matches[0]) as $historical) {
            $rewritten = str_replace('/blob/0.3.7/', '/blob/'.self::RELEASE.'/', $historical);
            foreach (['changelog/index.html', 'changelog.md', 'llms-full.txt'] as $page) {
                $content = self::page($page);
                self::assertStringContainsString($historical, $content, $page);
                self::assertStringNotContainsString($rewritten, $content, $page);
            }
        }
    }

    public function testGuideAndRecipeMarkdownStripRawHtmlAndBlockUnsafeLinks(): void
    {
        $fs = new Filesystem();
        $tmp = sys_get_temp_dir().'/uxor-xss-'.bin2hex(random_bytes(8));
        try {
            $source = $tmp.'/source';
            $output = $tmp.'/out';
            $fs->mirror(self::source(), $source);

            $payload = implode("\n\n", [
                '<script>window.__xss = 1;</script>',
                '<img src="x" onerror="window.__xss = 2">',
                '<svg onload="window.__xss = 3"></svg>',
                '[evil js](javascript:alert(1)) and [evil data](data:text/html,<script>alert(1)</script>)',
                '[Safe link](https://example.com) and `<script>inline-code</script>`.',
            ]);

            $fs->dumpFile($source.'/handbook/nested/start.md', "# First steps\n\n".$payload."\n");
            $fs->dumpFile(
                $source.'/duplicate-snippets/README.md',
                "# Duplicate snippets\n\nSummary.\n\n## Usage\n\n".$payload."\n",
            );

            (new Website($source, '/uxor', self::SITE, self::RELEASE, 'main', 'abc1234def', '0.3.7', self::LASTMOD))->build($output);

            foreach ([
                ['nested-start/index.html', '[data-testid="guide"]'],
                ['r/duplicate-snippets/index.html', '[data-testid="recipe-doc"]'],
            ] as [$page, $selector]) {
                $html = $fs->readFile($output.'/'.$page);
                $dom = \Dom\HTMLDocument::createFromString($html, LIBXML_NOERROR);
                $container = $dom->querySelector($selector);
                self::assertNotNull($container, $page);
                self::assertCount(0, $container->querySelectorAll('script'), $page.': raw <script> stripped');
                self::assertCount(0, $container->querySelectorAll('img'), $page.': raw <img> stripped');
                self::assertCount(0, $container->querySelectorAll('svg'), $page.': raw <svg> stripped');
                foreach ($container->querySelectorAll('*') as $node) {
                    foreach ($node->attributes as $attr) {
                        self::assertStringStartsNotWith('on', strtolower($attr->name), $page.': no inline event handler');
                    }
                }
                foreach ($container->querySelectorAll('a[href]') as $link) {
                    $href = strtolower(trim($link->getAttribute('href')));
                    self::assertStringStartsNotWith('javascript:', $href, $page.': no javascript: href');
                    self::assertStringStartsNotWith('data:', $href, $page.': no data: href');
                }
                self::assertNotNull($container->querySelector('a[href="https://example.com"]'), $page.': safe link kept');
                self::assertStringContainsString('&lt;script&gt;inline-code&lt;/script&gt;', $html, $page.': inline code escaped');
            }
        } finally {
            $fs->remove($tmp);
        }
    }
}
