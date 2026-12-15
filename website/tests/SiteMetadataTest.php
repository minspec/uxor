<?php

namespace UXor\Website\Tests;

use UXor\Website\Website;

final class SiteMetadataTest extends WebsiteTestCase
{
    public function testEachPublicPageNamesItsCanonicalUrlAndDescribesItself(): void
    {
        $descriptions = [];
        $guidePaths = array_map(static fn (string $slug): string => $slug.'/', array_keys(self::guides()));
        foreach (['', ...$guidePaths, 'r/button/', 'r/data-table/'] as $path) {
            $html = self::page($path.'index.html');
            $dom = \Dom\HTMLDocument::createFromString($html, LIBXML_NOERROR);
            $url = self::SITE.'/'.$path;
            $title = $dom->querySelector('title')->textContent;
            self::assertSame($url, $dom->querySelector('link[rel="canonical"]')?->getAttribute('href'), $path);
            self::assertSame($title, $dom->querySelector('meta[property="og:title"]')?->getAttribute('content'), $path);
            self::assertSame($title, $dom->querySelector('meta[name="twitter:title"]')?->getAttribute('content'), $path);
            self::assertSame($url, $dom->querySelector('meta[property="og:url"]')?->getAttribute('content'));
            self::assertSame('' === $path ? 'website' : 'article', $dom->querySelector('meta[property="og:type"]')?->getAttribute('content'), $path);
            self::assertSame('en_US', $dom->querySelector('meta[property="og:locale"]')?->getAttribute('content'));
            self::assertSame(self::SITE.'/website-assets/og-image.jpg', $dom->querySelector('meta[property="og:image"]')?->getAttribute('content'));
            self::assertSame('1200', $dom->querySelector('meta[property="og:image:width"]')?->getAttribute('content'));
            self::assertSame('630', $dom->querySelector('meta[property="og:image:height"]')?->getAttribute('content'));
            self::assertSame('summary_large_image', $dom->querySelector('meta[name="twitter:card"]')?->getAttribute('content'));
            self::assertSame(self::SITE.'/website-assets/og-image.jpg', $dom->querySelector('meta[name="twitter:image"]')?->getAttribute('content'));
            self::assertSame('index, follow', $dom->querySelector('meta[name="robots"]')?->getAttribute('content'));
            $markdown = $dom->querySelector('head link[rel="alternate"][type="text/markdown"]')?->getAttribute('href');
            self::assertSame('' === $path ? null : '/uxor/'.rtrim($path, '/').'.md', $markdown, $path);
            self::assertNotNull($dom->querySelector('head link[rel="alternate"][type="text/plain"][href="/uxor/llms.txt"]'));
            self::assertNotNull($dom->querySelector('head link[rel="alternate"][type="text/plain"][href="/uxor/llms-full.txt"]'));
            $description = $dom->querySelector('meta[name="description"]')?->getAttribute('content');
            self::assertNotEmpty($description);
            self::assertSame($description, $dom->querySelector('meta[property="og:description"]')?->getAttribute('content'));
            self::assertSame($description, $dom->querySelector('meta[name="twitter:description"]')?->getAttribute('content'));
            self::assertStringNotContainsString('localhost', $dom->querySelector('head')->innerHTML, $path.': head metadata must never reference localhost');
            foreach ($dom->querySelectorAll('a[href]') as $link) {
                self::assertStringNotContainsString('localhost', $link->getAttribute('href') ?? '', $path.': links must never target localhost');
            }
            self::assertStringNotContainsString('noindex', $dom->querySelector('head')->innerHTML);
            self::assertStringNotContainsString('&amp;#', $html);
            $descriptions[$path] = $description;

            // Every <img> must carry a non-empty descriptive alt attribute.
            foreach ($dom->querySelectorAll('img') as $img) {
                self::assertNotSame('', trim($img->getAttribute('alt') ?? ''), $path.': every <img> needs a non-empty alt');
            }

            // Single minified hashed CSS + ES module hashed JS
            $stylesheets = $dom->querySelectorAll('head link[rel="stylesheet"]');
            self::assertCount(1, $stylesheets, $path);
            self::assertMatchesRegularExpression('#^/uxor/website-assets/site\.[0-9a-f]{8}\.css$#', $stylesheets[0]->getAttribute('href') ?? '', $path);
            $externalScripts = $dom->querySelectorAll('head script[src]');
            self::assertCount(1, $externalScripts, $path);
            self::assertSame('module', $externalScripts[0]->getAttribute('type'), $path.': site.js must load as an ES module');
            self::assertMatchesRegularExpression('#^/uxor/website-assets/site\.[0-9a-f]{8}\.js$#', $externalScripts[0]->getAttribute('src') ?? '', $path);
            self::assertStringNotContainsString('copy-btn', $html, $path.': progressive copy buttons stay out of static HTML');
            self::assertStringNotContainsString('recipe-filter-input', $html, $path.': progressive filters stay out of static HTML');

            // Hero WebP preload on the home page only
            $preload = $dom->querySelector('head link[rel="preload"][as="image"]');
            if ('' === $path) {
                self::assertNotNull($preload);
                self::assertMatchesRegularExpression('#^/uxor/website-assets/hero\.[0-9a-f]{8}\.webp$#', $preload->getAttribute('href') ?? '');
                self::assertSame('high', $preload->getAttribute('fetchpriority'));
                self::assertNotNull($dom->querySelector('head link[rel="alternate"][type="application/json"][href="/uxor/recipes.json"]'));
            } else {
                self::assertNull($preload, $path);
            }
        }
        self::assertLessThanOrEqual(165, mb_strlen($descriptions['']), 'Home meta description fits search snippet length');
        foreach (self::guides() as $slug => $guide) {
            self::assertLessThanOrEqual(160, mb_strlen($descriptions[$slug.'/']), $slug.': guide meta description fits 160-char snippet length');
        }
        self::assertSame(array_unique($descriptions), $descriptions);
        self::assertSame('Compare "debug" output for <draft> & release builds.', $descriptions['nested-detail/']);
        self::assertStringStartsWith('A server-driven table: search, filters', $descriptions['r/data-table/']);
    }

    public function testRepositoryGuidesJsonMetadataEnforcesUniqueConciseDescriptionsAndValidAudiences(): void
    {
        $registry = json_decode((string) file_get_contents(dirname(__DIR__).'/resources/guides.json'), true, flags: \JSON_THROW_ON_ERROR);
        self::assertIsArray($registry);
        $descriptions = [];
        foreach (['install', 'docs', 'application-testing', 'changelog', 'contributing', 'ci', 'testing', 'agent-assurance'] as $slug) {
            self::assertArrayHasKey($slug, $registry, "guides.json registers $slug");
        }
        foreach ($registry as $slug => $guide) {
            $audience = $guide['audience'] ?? 'consumer';
            self::assertContains($audience, ['consumer', 'contributor'], $slug.': valid audience');
            self::assertIsString($guide['description']);
            self::assertNotSame('', trim($guide['description']), $slug.': non-empty description');
            self::assertLessThanOrEqual(160, mb_strlen($guide['description']), $slug.': description <= 160 chars');
            $descriptions[$slug] = $guide['description'];
        }
        self::assertSame(array_unique($descriptions), $descriptions, 'every registered guide carries a unique meta description');
        foreach (['contributing', 'ci', 'testing', 'agent-assurance'] as $slug) {
            self::assertSame('Contributing', $registry[$slug]['section'], $slug);
            self::assertSame('contributor', $registry[$slug]['audience'] ?? null, $slug);
        }
    }

    public function testEachPublicPageEmitsValidSchemaOrgJsonLd(): void
    {
        $homeGraph = $this->jsonLd(self::page('index.html'));
        $homeTypes = array_column($homeGraph, '@type');
        self::assertSame(['WebSite', 'SoftwareSourceCode', 'ItemList'], $homeTypes);
        self::assertSame(self::RELEASE, $homeGraph[1]['softwareVersion']);
        self::assertSame(self::LASTMOD, $homeGraph[1]['dateModified']);
        self::assertNotEmpty($homeGraph[2]['itemListElement']);

        $guideGraph = $this->jsonLd(self::page('nested-start/index.html'));
        self::assertSame(['TechArticle', 'BreadcrumbList'], array_column($guideGraph, '@type'));
        self::assertSame(self::SITE.'/nested-start.md', $guideGraph[0]['encoding']['contentUrl']);
        self::assertSame(self::LASTMOD, $guideGraph[0]['dateModified']);
        self::assertSame(['@type' => 'Audience', 'audienceType' => 'consumer'], $guideGraph[0]['audience']);
        self::assertCount(3, $guideGraph[1]['itemListElement']);

        foreach (['contributing', 'ci', 'testing', 'agent-assurance'] as $slug) {
            $contributorGraph = $this->jsonLd(self::page($slug.'/index.html'));
            self::assertSame(['TechArticle', 'BreadcrumbList'], array_column($contributorGraph, '@type'), $slug);
            self::assertSame(self::SITE.'/'.$slug.'.md', $contributorGraph[0]['encoding']['contentUrl'], $slug);
            self::assertSame(self::LASTMOD, $contributorGraph[0]['dateModified'], $slug);
            self::assertSame(['@type' => 'Audience', 'audienceType' => 'contributor'], $contributorGraph[0]['audience'], $slug);
            self::assertCount(3, $contributorGraph[1]['itemListElement'], $slug);
        }

        $recipeGraph = $this->jsonLd(self::page('r/data-table/index.html'));
        self::assertSame(['SoftwareSourceCode', 'TechArticle', 'BreadcrumbList'], array_column($recipeGraph, '@type'));
        self::assertContains('PHP', $recipeGraph[0]['programmingLanguage']);
        self::assertContains('Twig', $recipeGraph[0]['programmingLanguage']);
        self::assertSame(self::SITE.'/r/data-table.md', $recipeGraph[1]['encoding']['contentUrl']);
        self::assertCount(4, $recipeGraph[2]['itemListElement']);

        $autocompleteGraph = $this->jsonLd(self::page('r/autocomplete/index.html'));
        self::assertContains('CSS', $autocompleteGraph[0]['programmingLanguage']);
        self::assertContains('JavaScript', $autocompleteGraph[0]['programmingLanguage']);

        $oauthBtnGraph = $this->jsonLd(self::page('r/oauth-provider-button/index.html'));
        self::assertNotContains('JavaScript', $oauthBtnGraph[0]['programmingLanguage']);

        $notFound = \Dom\HTMLDocument::createFromString(self::page('404.html'), LIBXML_NOERROR);
        self::assertSame('noindex', $notFound->querySelector('meta[name="robots"]')?->getAttribute('content'));
        self::assertNull($notFound->querySelector('script[type="application/ld+json"]'));
    }

    public function testTheSitemapListsThePublicPagesAtTheirCanonicalUrlsWithLastmod(): void
    {
        $xml = simplexml_load_string(self::page('sitemap.xml'));
        self::assertNotFalse($xml);
        $locations = [];
        foreach ($xml->children('http://www.sitemaps.org/schemas/sitemap/0.9') as $url) {
            $locations[] = (string) $url->loc;
            self::assertSame(self::LASTMOD, (string) $url->lastmod);
        }
        $expected = [self::SITE.'/'];
        foreach (array_keys(self::guides()) as $slug) {
            $expected[] = self::SITE.'/'.$slug.'/';
        }
        foreach (array_keys(self::kit()->getRecipes()) as $name) {
            $expected[] = self::SITE.'/r/'.$name.'/';
        }
        self::assertEqualsCanonicalizing($expected, $locations, 'Only the website index, guides and recipe pages are indexed.');
    }

    public function testRobotsTxtAllowsPublicPagesDisallowsPreviewsAndLinksSitemap(): void
    {
        $robots = self::page('robots.txt');
        self::assertStringContainsString("User-agent: *\nAllow: /\nDisallow: /uxor/preview/\n", $robots);
        self::assertStringContainsString('Sitemap: '.self::SITE."/sitemap.xml\n", $robots);
    }

    public function testTheSitesLlmsTxtAndFullCorpusCoverEveryGuideAndRecipe(): void
    {
        $llms = self::page('llms.txt');
        $full = self::page('llms-full.txt');
        self::assertStringStartsWith("# UXor\n", $llms);
        self::assertStringContainsString('('.self::SITE.'/llms-full.txt)', $llms);
        self::assertStringContainsString('('.self::SITE.'/recipes.json)', $llms);
        self::assertStringContainsString('## Optional companion packages', $llms);
        self::assertStringContainsString('## Terminology and boundaries', $llms);
        self::assertStringContainsString('(https://minspec.github.io/uxor-companion/llms.txt)', $llms);
        self::assertStringContainsString('(https://minspec.github.io/symple/llms.txt)', $llms);
        self::assertStringStartsWith("# UXor — Full Documentation\n", $full);
        foreach (self::guides() as $slug => $guide) {
            self::assertSame(1, substr_count($llms, '('.self::SITE.'/'.$slug.'.md)'), $slug.': linked once in llms.txt');
            self::assertStringStartsWith('# ', self::page($slug.'.md'), $slug.': portable markdown published');
            if ('contributor' === ($guide['audience'] ?? 'consumer')) {
                self::assertStringNotContainsString('('.self::SITE.'/'.$slug.'/)', $full, $slug.': contributor guide excluded from consumer llms-full.txt');
            } else {
                self::assertStringContainsString('('.self::SITE.'/'.$slug.'/)', $full, $slug.': consumer guide included in llms-full.txt');
            }
        }
        foreach (array_keys(self::kit()->getRecipes()) as $name) {
            self::assertStringNotContainsString('/'.$name.'/README.md)', $llms);
            self::assertStringContainsString('('.self::SITE.'/r/'.$name.'.md)', $llms);
            self::assertStringStartsWith('# ', self::page('r/'.$name.'.md'));
            self::assertStringContainsString('Recipe: '.$name.' |', $full);
        }
    }

    public function testLlmsFullRebasesRelativeMarkdownLinksToAbsoluteCanonicalUrls(): void
    {
        $full = self::page('llms-full.txt');

        // Cross-recipe links (authored for /r/<recipe>.md) rebase to /r/<target>.md at the public site URL.
        self::assertStringContainsString('('.self::SITE.'/r/spinner.md)', $full);
        self::assertStringContainsString('('.self::SITE.'/r/layouts.md#back-and-forms)', $full);
        self::assertStringNotContainsString('](spinner.md)', $full);
        self::assertStringNotContainsString('](layouts.md#back-and-forms)', $full);

        // Guide links (authored for /<guide>.md) rebase to the public site URL with fragments preserved.
        self::assertStringContainsString('('.self::SITE.'/nested-detail.md#local-tools)', $full);
        self::assertStringContainsString('('.self::SITE.'/install.md)', $full);
        self::assertStringNotContainsString('](nested-detail.md#local-tools)', $full);
        self::assertStringNotContainsString('](install.md)', $full);

        // Standalone Markdown exports keep their location-relative links untouched.
        self::assertStringContainsString('](spinner.md)', self::page('r/button.md'));
        self::assertStringContainsString('](nested-detail.md#local-tools)', self::page('nested-start.md'));

        // No relative Markdown link remains outside fenced code blocks anywhere in the concatenated corpus.
        $fence = null;
        $relativeLinks = [];
        foreach (explode("\n", $full) as $line) {
            if (preg_match('/^\h*(`{3,}|~{3,})/', $line, $marker)) {
                if (null === $fence) {
                    $fence = $marker[1];
                } elseif (str_starts_with(ltrim($line), $fence)) {
                    $fence = null;
                }
            } elseif (null === $fence && preg_match_all('/\]\(([^)\s#]+)(#[^)\s]*)?\)/', $line, $matches, \PREG_SET_ORDER)) {
                foreach ($matches as $match) {
                    if (!preg_match('#^(?:[a-z][a-z0-9+.-]*:|/)#i', $match[1])) {
                        $relativeLinks[] = $match[0];
                    }
                }
            }
        }
        self::assertSame([], $relativeLinks, 'Every Markdown link outside code fences in llms-full.txt must be absolute.');
    }

    public function testTheCatalogAndStructuredDataIncludeKitAndRecipeRequirements(): void
    {
        $catalog = json_decode(self::page('recipes.json'), true, flags: \JSON_THROW_ON_ERROR);
        $byName = array_column($catalog['recipes'], null, 'name');
        $framework = 'symfony/framework-bundle:^8.2';
        self::assertSame([$framework], $byName['theme']['dependencies']['composer']);
        $signup = $byName['signup']['dependencies']['composer'];
        self::assertContains($framework, $signup);
        self::assertContains('symfony/validator:^8.2', $signup);
        // Signup gets Form through the form theme. Only the install command needs the full set.
        self::assertNotContains('symfony/form:^8.2', $signup);
        self::assertStringContainsString('symfony/form:^8.2', self::page('r/signup.md'));
        $themeGraph = $this->jsonLd(self::recipeHtml('theme'));
        self::assertSame([$framework], $themeGraph[0]['softwareRequirements']);
    }

    public function testRecipesJsonCatalogDescribesEveryGuideAndRecipe(): void
    {
        $catalog = json_decode(self::page('recipes.json'), true, flags: \JSON_THROW_ON_ERROR);
        self::assertSame('UXor', $catalog['name']);
        self::assertSame(self::RELEASE, $catalog['version']);
        self::assertSame(self::LASTMOD, $catalog['lastmod']);
        self::assertSame(self::SITE.'/', $catalog['entryPoints']['home']);
        self::assertSame(self::SITE.'/install/', $catalog['entryPoints']['install']);
        self::assertSame(self::SITE.'/llms.txt', $catalog['entryPoints']['llms']);
        self::assertSame(self::SITE.'/llms.txt', $catalog['llms']);
        self::assertSame(self::SITE.'/llms-full.txt', $catalog['llmsFull']);
        self::assertCount(\count(self::guides()), $catalog['guides']);
        self::assertCount(\count(self::kit()->getRecipes()), $catalog['recipes']);

        $guidesBySlug = array_column($catalog['guides'], null, 'slug');
        self::assertSame('consumer', $guidesBySlug['install']['audience']);
        foreach (['contributing', 'ci', 'testing', 'agent-assurance'] as $slug) {
            self::assertArrayHasKey($slug, $guidesBySlug);
            self::assertSame('contributor', $guidesBySlug[$slug]['audience']);
            self::assertSame('Contributing', $guidesBySlug[$slug]['section']);
            self::assertSame(self::SITE.'/'.$slug.'/', $guidesBySlug[$slug]['url']);
            self::assertSame(self::SITE.'/'.$slug.'.md', $guidesBySlug[$slug]['markdownUrl']);
        }

        $byName = array_column($catalog['recipes'], null, 'name');
        self::assertArrayHasKey('button', $byName);
        self::assertSame(self::SITE.'/r/button/', $byName['button']['url']);
        self::assertSame(self::SITE.'/r/button.md', $byName['button']['markdownUrl']);
        self::assertSame('php bin/console ux:install button --kit=https://github.com/minspec/uxor:0.4.0', $byName['button']['installCommand']);
        self::assertGreaterThan(0, $byName['button']['examples']);
        self::assertSame('Button', $byName['button']['twigComponents'][0]['name']);
        self::assertNotEmpty($byName['button']['twigComponents'][0]['props']);
        self::assertContains('templates/components/Button.html.twig', $byName['button']['files']);
        self::assertContains('attributes', $byName['button']['transitiveDependencies']);
        self::assertContains('danger-zone', $byName['confirm-dialog']['usedInBlocks']);
        self::assertSame(['uxor-confirm-dialog'], $byName['confirm-dialog']['controllers']);
        self::assertContains('interactive', $byName['confirm-dialog']['capabilities']);
        self::assertSame('block', $byName['resource-index']['type']);
        self::assertSame('ResourceIndex', $byName['resource-index']['twigComponents'][0]['name']);
        self::assertContains('form', $byName['form-page']['capabilities']);
        self::assertContains('php-classes', $byName['attributes']['capabilities']);
        self::assertContains('stylesheets', $byName['theme']['capabilities']);
        self::assertContains('icons', $byName['copy-button']['capabilities']);
        self::assertContains('turbo', $byName['connected-accounts']['capabilities']);
        self::assertContains('danger-zone', $byName['dialog']['usedInBlocks'], 'transitive block consumers are recorded in usedInBlocks');
        self::assertContains('team-members', $byName['dialog']['usedInBlocks']);

        // Props with generated/expression defaults (e.g. random()) are optional, never required.
        $passwordProps = array_column($byName['password-input']['twigComponents'][0]['props'], null, 'name');
        self::assertFalse($passwordProps['id']['required'], 'PasswordInput.id has a generated default and must not be marked required');
        self::assertTrue($passwordProps['id']['defaultGenerated'] ?? false);

        $accordionByComp = array_column($byName['accordion']['twigComponents'], null, 'name');
        $accordionProps = array_column($accordionByComp['Accordion']['props'], null, 'name');
        self::assertFalse($accordionProps['idPrefix']['required'], 'Accordion.idPrefix has a generated default and must not be marked required');
        self::assertTrue($accordionProps['idPrefix']['defaultGenerated'] ?? false);

        $tooltipProps = array_column($byName['tooltip']['twigComponents'][0]['props'], null, 'name');
        self::assertTrue($tooltipProps['content']['required'], 'Tooltip.content has no default and remains required');
        self::assertFalse($tooltipProps['id']['required'], 'Tooltip.id has a generated default and must not be marked required');

        // App-bound Live Component base templates stay out of directly callable twigComponents.
        self::assertSame([], $byName['data-table-live']['twigComponents'], 'DataTableLive is bound by a consuming app #[AsLiveComponent] class, not called directly');
        self::assertCount(1, $byName['data-table-live']['appTemplates']);
        self::assertSame('templates/components/DataTableLive.html.twig', $byName['data-table-live']['appTemplates'][0]['template']);
        self::assertSame('live-component-base', $byName['data-table-live']['appTemplates'][0]['kind']);
        self::assertSame('App\\UXor\\DataTableLive\\AbstractLiveDataTable', $byName['data-table-live']['appTemplates'][0]['baseClass']);

        // Concrete Live components (such as MarkdownEditor) remain callable in twigComponents.
        self::assertSame('MarkdownEditor', $byName['markdown-editor']['twigComponents'][0]['name']);
        self::assertSame([], $byName['markdown-editor']['appTemplates']);

        foreach ($catalog['recipes'] as $entry) {
            self::assertIsArray($entry['files']);
            if ('duplicate-snippets' !== $entry['name']) {
                self::assertNotEmpty($entry['files'], \sprintf('recipe "%s" must list its copied files', $entry['name']));
            }
            self::assertIsArray($entry['twigComponents']);
            self::assertIsArray($entry['appTemplates']);
            self::assertIsArray($entry['capabilities']);
            self::assertIsArray($entry['transitiveDependencies']);
            self::assertIsArray($entry['usedInBlocks']);
            foreach ($entry['twigComponents'] as $component) {
                self::assertNotSame('', $component['name']);
                self::assertStringEndsWith('.html.twig', $component['template']);
                self::assertIsArray($component['props']);
                self::assertIsArray($component['blocks']);
            }
        }

        $companionsByPackage = array_column($catalog['companions'], null, 'package');
        self::assertArrayHasKey('minspec/uxor-companion', $companionsByPackage);
        self::assertArrayHasKey('minspec/symple', $companionsByPackage);
        self::assertSame('https://minspec.github.io/uxor-companion/', $companionsByPackage['minspec/uxor-companion']['docsUrl']);
        self::assertSame('https://minspec.github.io/uxor-companion/llms.txt', $companionsByPackage['minspec/uxor-companion']['llmsUrl']);
        self::assertSame('https://minspec.github.io/symple/', $companionsByPackage['minspec/symple']['docsUrl']);
        self::assertSame('https://minspec.github.io/symple/llms.txt', $companionsByPackage['minspec/symple']['llmsUrl']);

        self::assertArrayHasKey('ontology', $catalog);
        $boundariesById = array_column($catalog['ontology']['boundaries'], null, 'id');
        self::assertArrayHasKey('test-host-vs-demo-app', $boundariesById);
        $termsById = array_column($catalog['ontology']['terms'], null, 'id');
        self::assertArrayHasKey('kit', $termsById);
        self::assertArrayHasKey('website', $termsById);
        self::assertArrayNotHasKey('test-host', $termsById, 'Internal-only terms stay out of the public website export.');
    }

    public function testThePublicUrlIsTheRepositorysGitHubPagesSite(): void
    {
        self::assertSame(self::SITE, Website::pagesUrl('https://github.com/minspec/uxor', '/uxor'));
        self::assertSame('https://minspec.github.io', Website::pagesUrl('https://github.com/MinSpec/uxor', ''));
        $this->expectException(\InvalidArgumentException::class);
        Website::pagesUrl('https://gitlab.com/minspec/uxor', '/uxor');
    }

    public function testInvalidGuideAudienceIsRejected(): void
    {
        $tmp = sys_get_temp_dir().'/uxor-bad-audience-'.bin2hex(random_bytes(8));
        mkdir($tmp.'/website/resources', 0o777, true);
        try {
            copy(self::source().'/manifest.json', $tmp.'/manifest.json');
            file_put_contents($tmp.'/website/resources/guides.json', json_encode([
                'bad' => [
                    'section' => 'Contributing',
                    'audience' => 'internal',
                    'file' => 'CONTRIBUTING.md',
                    'title' => 'Bad',
                    'description' => 'Invalid audience value.',
                ],
            ], \JSON_THROW_ON_ERROR));
            $this->expectException(\InvalidArgumentException::class);
            $this->expectExceptionMessage('Invalid public guide entry: bad');
            new Website($tmp, '/uxor', self::SITE);
        } finally {
            (new \Symfony\Component\Filesystem\Filesystem())->remove($tmp);
        }
    }

    /** @return list<array<string, mixed>> */
    private function jsonLd(string $html): array
    {
        $dom = \Dom\HTMLDocument::createFromString($html, LIBXML_NOERROR);
        $node = $dom->querySelector('head script[type="application/ld+json"]');
        self::assertNotNull($node);
        $decoded = json_decode($node->textContent, true, flags: \JSON_THROW_ON_ERROR);
        self::assertSame('https://schema.org', $decoded['@context']);

        return $decoded['@graph'];
    }
}
