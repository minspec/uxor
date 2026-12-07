<?php

declare(strict_types=1);

namespace UXor\Website;

use Symfony\Component\Filesystem\Filesystem;
use Symfony\Component\Filesystem\Path;
use Symfony\Component\Routing\Generator\UrlGenerator;
use Symfony\Component\Routing\RequestContext;
use Symfony\Component\Routing\Route;
use Symfony\Component\Routing\RouteCollection;
use Symfony\UX\Toolkit\Dependency\ImportmapPackageDependency;
use Symfony\UX\Toolkit\Dependency\PhpPackageDependency;
use Symfony\UX\Toolkit\Dependency\RecipeDependency;
use Symfony\UX\Toolkit\Recipe\Recipe;
use Twig\Environment;
use Twig\Loader\FilesystemLoader;
use Twig\TwigFunction;
use Twig\TwigTest;
use UXor\Kit\KitReader;

final class Website
{
    /** The demo app: a separate application built with UXor, with its own site. */
    private const DEMO_SITE = 'https://xormania.github.io/uxor-demo-app/';

    /** Fallback ecosystem links when a minimal test fixture has no `tools/companions.json`. */
    private const DEFAULT_ECOSYSTEM = [
        ['title' => 'UXor Companion (xormania/uxor)', 'url' => 'https://xormania.github.io/uxor-companion/'],
        ['title' => 'php-xor (xormania/php-xor)', 'url' => 'https://xormania.github.io/php-xor/'],
        ['title' => 'UXor Demo App', 'url' => self::DEMO_SITE],
    ];

    /**
     * Former companion guide URLs preserved after the Composer packages moved to independent repositories.
     * Each entry emits a noindex HTML redirect at /<slug>/ and a short Markdown handoff at /<slug>.md
     * when the current release's guides.json no longer defines that slug.
     */
    private const LEGACY_COMPANION_GUIDES = [
        'composer' => [
            'heading' => 'Composer companion (moved)',
            'target_title' => 'UXor Companion (xormania/uxor)',
            'target_url' => 'https://xormania.github.io/uxor-companion/',
            'repo_url' => 'https://github.com/xormania/uxor-companion',
            'summary' => 'The optional `xormania/uxor` Composer companion package now lives in its own repository (`xormania/uxor-companion`) with its own documentation site and release schedule.',
            'extra_links' => [
                ['UXor Companion — Install & overview', 'https://xormania.github.io/uxor-companion/install/'],
                ['UXor Companion — CLI & operations', 'https://xormania.github.io/uxor-companion/docs/'],
                ['UXor Companion — llms.txt', 'https://xormania.github.io/uxor-companion/llms.txt'],
                ['php-xor (xormania/php-xor) developer tooling', 'https://xormania.github.io/php-xor/'],
            ],
        ],
        'agent-onboarding' => [
            'heading' => 'Agent onboarding (moved)',
            'target_title' => 'UXor Companion — Agent onboarding',
            'target_url' => 'https://xormania.github.io/uxor-companion/',
            'repo_url' => 'https://github.com/xormania/uxor-companion',
            'summary' => 'Agent skills, Mate tools, and companion onboarding moved to the independent `xormania/uxor` companion package (`xormania/uxor-companion`).',
            'extra_links' => [
                ['UXor Companion — Coding agent guide', 'https://xormania.github.io/uxor-companion/instructions/'],
                ['UXor Companion — llms.txt', 'https://xormania.github.io/uxor-companion/llms.txt'],
                ['php-xor — Agent onboarding', 'https://xormania.github.io/php-xor/onboarding/'],
                ['Kit LLMs index', '{site}/llms.txt'],
                ['Kit FOR-AGENTS.md', '{repository}/blob/{ref}/FOR-AGENTS.md'],
            ],
        ],
        'configuration' => [
            'heading' => 'Companion configuration (moved)',
            'target_title' => 'php-xor (xormania/php-xor) — Configuration',
            'target_url' => 'https://xormania.github.io/php-xor/',
            'repo_url' => 'https://github.com/xormania/php-xor',
            'summary' => 'Mago, Serena, and browser-diagnostics configuration moved to the independent `xormania/php-xor` Composer plugin (`xormania/php-xor`).',
            'extra_links' => [
                ['php-xor — Configuration reference', 'https://xormania.github.io/php-xor/configuration/'],
                ['php-xor — llms.txt', 'https://xormania.github.io/php-xor/llms.txt'],
                ['UXor Companion (xormania/uxor)', 'https://xormania.github.io/uxor-companion/'],
            ],
        ],
        'advanced' => [
            'heading' => 'Advanced companion tooling (moved)',
            'target_title' => 'php-xor (xormania/php-xor) — Advanced tooling',
            'target_url' => 'https://xormania.github.io/php-xor/',
            'repo_url' => 'https://github.com/xormania/php-xor',
            'summary' => 'Advanced static-analysis and headless browser diagnostics moved to the independent `xormania/php-xor` package, while kit usage and updates stay in the UXor documentation.',
            'extra_links' => [
                ['php-xor — CLI & operations', 'https://xormania.github.io/php-xor/docs/'],
                ['php-xor — llms.txt', 'https://xormania.github.io/php-xor/llms.txt'],
                ['UXor Companion (xormania/uxor)', 'https://xormania.github.io/uxor-companion/'],
                ['Use and update UXor recipes', '{site}/docs/'],
            ],
        ],
    ];

    /** Concise home meta description kept within standard search snippet length (~160 chars). */
    private const HOME_DESCRIPTION = 'Symfony UX Toolkit of Twig components, layouts, Tailwind CSS v4 themes and Stimulus controllers owned directly by your Symfony application.';

    private const SERVER_ONLY = [
        'oauth' => 'provider sign-in, callbacks and account connections require Symfony and configured provider applications; the static examples show the presentation only',
        'social-login' => 'provider sign-in requires the application server; the static examples show the login and registration cards',
        'connected-accounts' => 'connecting and disconnecting accounts requires authenticated server requests; the static examples use disabled actions',
        'data-table' => 'the search, the sort links and the pages ask the server for the rows, so they do not change them',
        'data-table-live' => 'the table is a Live Component: its search, sorting, pages and selection run on the server, so they do nothing',
        'markdown-editor' => 'the Preview tab is rendered on the server by a Live Component, so it stays empty; the Write tab and its toolbar work',
    ];

    private readonly KitReader $kit;
    private readonly RecipeDocs $docs;
    private readonly GuideDocs $guides;
    private readonly Environment $twig;
    private readonly string $ref;
    private readonly string $basePath;
    private readonly ?string $lastmod;
    /** @var list<array<string, mixed>> */
    private readonly array $companions;
    /** @var array{boundaries: list<array{id: string, title: string, rule: string}>, terms: list<array<string, mixed>>} */
    private readonly array $ontology;

    /** @var array<string, string> */
    private array $assetMap = [];

    public function __construct(
        private readonly string $sourceRoot,
        string $basePath,
        private readonly string $siteUrl,
        private readonly ?string $release = null,
        private readonly string $branch = 'main',
        private readonly ?string $commit = null,
        ?string $latestRelease = null,
        ?string $lastmod = null,
    ) {
        if ('' !== $basePath && !preg_match('#^(?:/[a-zA-Z0-9_-][a-zA-Z0-9._-]*)+$#D', $basePath)) {
            throw new \InvalidArgumentException('Use a base path such as /uxor, or omit it for the root.');
        }
        if (!filter_var($siteUrl, FILTER_VALIDATE_URL) || !in_array(parse_url($siteUrl, PHP_URL_SCHEME), ['http', 'https'], true)
            || null !== parse_url($siteUrl, PHP_URL_QUERY) || null !== parse_url($siteUrl, PHP_URL_FRAGMENT)) {
            throw new \InvalidArgumentException('The public site URL must be an absolute HTTP(S) URL without a query or fragment.');
        }
        if (null !== $lastmod && !preg_match('/^\d{4}-\d{2}-\d{2}$/D', $lastmod)) {
            throw new \InvalidArgumentException('The lastmod date must use YYYY-MM-DD format.');
        }
        $this->basePath = $basePath;
        $this->lastmod = $lastmod;
        $this->kit = new KitReader($sourceRoot);
        $routes = new RouteCollection();
        foreach ([
            'app_index' => '/', 'app_recipe' => '/r/{recipe}/', 'app_recipe_markdown' => '/r/{recipe}.md',
            'app_guide' => '/{name}/', 'app_guide_markdown' => '/{name}.md', 'app_preview' => '/preview/{recipe}/{example}',
        ] as $name => $pattern) {
            $routes->add($name, new Route($pattern));
        }
        $urls = new UrlGenerator($routes, new RequestContext($basePath));
        $loader = new FilesystemLoader(__DIR__.'/../templates/pages');
        $loader->addPath(__DIR__.'/../templates/toolkit', 'UXToolkit');
        $this->twig = new Environment($loader, ['strict_variables' => true, 'autoescape' => 'name']);
        $this->twig->addExtension(new InlineMarkdownExtension());
        $this->twig->addFunction(new TwigFunction('path', $urls->generate(...)));
        $this->twig->addFunction(new TwigFunction('asset', $this->assetPath(...)));
        $this->twig->addTest(new TwigTest('utf8', static fn (string $value): bool => mb_check_encoding($value, 'UTF-8')));
        $this->docs = new RecipeDocs($this->kit, $this->twig, $urls);
        $this->guides = new GuideDocs($sourceRoot, $this->docs, $urls);
        $this->companions = Companions::fromSource($sourceRoot);
        $this->ontology = Ontology::fromSource($sourceRoot);
        $ecosystem = [] !== $this->companions
            ? [
                ...array_map(
                    static fn (array $companion): array => [
                        'title' => \sprintf('%s (%s)', $companion['title'], $companion['packageName']),
                        'url' => '' !== $companion['docsUrl'] ? $companion['docsUrl'] : $companion['sourceUrl'],
                    ],
                    $this->companions,
                ),
                ['title' => 'UXor Demo App', 'url' => self::DEMO_SITE],
            ]
            : self::DEFAULT_ECOSYSTEM;
        $this->ref = $release ?? $branch;
        $this->twig->addGlobal('kit', $this->kit->getKit());
        $this->twig->addGlobal('repository', $this->kit->getManifest()->homepage);
        $this->twig->addGlobal('demo_site', self::DEMO_SITE);
        $this->twig->addGlobal('ecosystem', $ecosystem);
        $this->twig->addGlobal('companions', $this->companions);
        $this->twig->addGlobal('guides', $this->guides->all());
        $this->twig->addGlobal('guide_sections', $this->guides->sections());
        $this->twig->addGlobal('ref', $this->ref);
        $this->twig->addGlobal('release', $release);
        $this->twig->addGlobal('latest_release', $latestRelease);
        $this->twig->addGlobal('branch', $branch);
        $this->twig->addGlobal('commit', $commit);
        $this->twig->addGlobal('base_path', $basePath);
        $this->twig->addGlobal('site_url', rtrim($siteUrl, '/'));
        $this->twig->addGlobal('home_description', self::HOME_DESCRIPTION);
    }

    public static function pagesUrl(string $repository, string $basePath): string
    {
        if (!preg_match('#^https://github\.com/([a-zA-Z0-9-]+)/#', $repository, $owner)) {
            throw new \InvalidArgumentException('Pass --site-url for a kit hosted outside GitHub.');
        }

        return 'https://'.strtolower($owner[1]).'.github.io'.$basePath;
    }

    public function build(string $output): void
    {
        $files = new Filesystem();
        $site = rtrim($this->siteUrl, '/');
        $repository = $this->kit->getManifest()->homepage;
        $siteName = $this->kit->getManifest()->name;

        // Publish minified, content-hashed assets first so HTML pages reference the exact emitted paths.
        $this->assetMap = WebsiteAssets::publish(__DIR__.'/../assets', $output.'/website-assets');
        $ogImage = $site.'/website-assets/'.($this->assetMap['og-image.jpg'] ?? 'og-image.jpg');
        $this->twig->addGlobal('og_image', $ogImage);

        $pages = [];
        $savePage = function (string $path, string $template, array $data) use ($output, $files, &$pages, $site): void {
            $canonical = $site.$path;
            $files->dumpFile($output.$path.'index.html', $this->twig->render($template, $data + ['canonical' => $canonical]));
            $pages[] = $canonical;
        };

        $recipes = $this->kit->getRecipes();
        $categories = RecipeCategories::fromSource($this->sourceRoot, $recipes);
        $counts = array_map(fn (Recipe $recipe): int => count($this->kit->getPreviewExamples($recipe)), $recipes);

        $categoryByRecipe = [];
        foreach ($categories as $category) {
            foreach ($category['recipes'] as $item) {
                $categoryByRecipe[$item->name] = ['id' => $category['id'], 'title' => $category['title']];
            }
        }

        $savePage('/', 'index.html.twig', [
            'recipe_categories' => $categories,
            'recipes' => $recipes,
            'example_counts' => $counts,
            'json_ld' => StructuredData::home(
                $siteName,
                self::HOME_DESCRIPTION,
                $site,
                $repository,
                $ogImage,
                $this->release,
                $this->lastmod,
                $categories,
            ),
        ]);

        $guideMarkdown = [];
        $allGuides = $this->guides->all();
        foreach ($allGuides as $slug => $guide) {
            $canonical = $site.'/'.$slug.'/';
            $markdownUrl = $site.'/'.$slug.'.md';
            $savePage('/'.$slug.'/', 'guide.html.twig', [
                'name' => $slug,
                'json_ld' => StructuredData::guide(
                    $siteName,
                    $guide['title'],
                    $guide['description'],
                    $canonical,
                    $markdownUrl,
                    $site,
                    $ogImage,
                    $this->lastmod,
                ),
            ] + $this->guides->render($slug, $this->ref) + $guide);
            $markdown = $this->guides->markdown($slug, $this->ref);
            $guideMarkdown[$slug] = $markdown;
            $files->dumpFile($output.'/'.$slug.'.md', $markdown);
        }

        // Keep legacy /guide/ and /guide.md URLs returning HTTP 200 when /docs/ is the canonical guide route.
        if (isset($allGuides['docs']) && !isset($allGuides['guide'])) {
            $files->dumpFile($output.'/guide/index.html', $this->twig->render('redirect.html.twig', [
                'page_title' => $allGuides['docs']['title'].' · '.$siteName,
                'target_title' => $allGuides['docs']['title'],
                'target_canonical' => $site.'/docs/',
                'target_path' => $this->basePath.'/docs/',
            ]));
            $files->dumpFile($output.'/guide.md', $guideMarkdown['docs']);
        }

        // Preserve former companion-guide HTML and Markdown URLs as redirects/handoffs when split out of guides.json.
        foreach (self::LEGACY_COMPANION_GUIDES as $slug => $handoff) {
            if (isset($allGuides[$slug])) {
                continue;
            }
            $files->dumpFile($output.'/'.$slug.'/index.html', $this->twig->render('redirect.html.twig', [
                'page_title' => $handoff['target_title'].' · '.$siteName,
                'target_title' => $handoff['target_title'],
                'target_canonical' => $handoff['target_url'],
                'target_path' => $handoff['target_url'],
            ]));
            $files->dumpFile($output.'/'.$slug.'.md', $this->legacyCompanionMarkdown($handoff, $site, $repository));
        }

        $recipeMarkdown = [];
        $recipeDependencies = [];
        $sourceRef = $this->commit ?? $this->ref;
        foreach ($recipes as $recipe) {
            $canonical = $site.'/r/'.$recipe->name.'/';
            $markdownUrl = $site.'/r/'.$recipe->name.'.md';
            $sourceUrl = $repository.'/tree/'.$sourceRef.'/'.$recipe->name;
            $dependencies = $this->dependencies($recipe);
            $recipeDependencies[$recipe->name] = $dependencies;
            $plainDescription = InlineMarkdownExtension::plain($recipe->getDescription() ?: $recipe->manifest->name);
            $category = $categoryByRecipe[$recipe->name] ?? null;

            $savePage('/r/'.$recipe->name.'/', 'recipe.html.twig', [
                'recipe' => $recipe,
                'doc' => $this->docs->page($recipe, $this->ref),
                'recipe_categories' => $categories,
                'recipe_category' => $category,
                'dependencies' => $dependencies,
                'server_notice' => self::SERVER_ONLY[$recipe->name] ?? null,
                'json_ld' => StructuredData::recipe(
                    $siteName,
                    $recipe,
                    $plainDescription,
                    $canonical,
                    $markdownUrl,
                    $sourceUrl,
                    $site,
                    $ogImage,
                    $category,
                    $dependencies,
                    $this->release,
                    $this->lastmod,
                ),
            ]);
            $markdown = $this->docs->markdown($recipe, $this->ref);
            $recipeMarkdown[$recipe->name] = $markdown;
            $files->dumpFile($output.'/r/'.$recipe->name.'.md', $markdown);
        }

        $xml = '<?xml version="1.0" encoding="UTF-8"?>'."\n".'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'."\n";
        $lastmodTag = null !== $this->lastmod ? '<lastmod>'.$this->lastmod.'</lastmod>' : '';
        foreach ($pages as $canonical) {
            $xml .= '  <url><loc>'.htmlspecialchars($canonical, \ENT_XML1).'</loc>'.$lastmodTag.'</url>'."\n";
        }
        $files->dumpFile($output.'/sitemap.xml', $xml."</urlset>\n");
        $files->dumpFile($output.'/robots.txt', $this->robotsTxt($site));
        $files->dumpFile($output.'/llms.txt', $this->llms($site));
        $files->dumpFile($output.'/llms-full.txt', $this->llmsFull($site, $categories, $guideMarkdown, $recipeMarkdown));
        $files->dumpFile($output.'/recipes.json', $this->catalogJson($site, $categories, $counts, $recipeDependencies, $sourceRef));
        $files->dumpFile($output.'/404.html', $this->twig->render('404.html.twig', ['canonical' => null, 'json_ld' => null]));
    }

    /**
     * @param array{heading: string, target_title: string, target_url: string, repo_url: string, summary: string, extra_links: list<array{0: string, 1: string}>} $handoff
     */
    private function legacyCompanionMarkdown(array $handoff, string $site, string $repository): string
    {
        $replace = ['{site}' => $site, '{repository}' => $repository, '{ref}' => $this->ref];
        $lines = [
            '# '.$handoff['heading'],
            '',
            $handoff['summary'],
            '',
            '- Documentation: ['.$handoff['target_title'].']('.$handoff['target_url'].')',
            '- Repository: <'.$handoff['repo_url'].'>',
            '- Compatibility, execution boundaries, and security handoff: [Optional companion packages]('.$site.'/install/#optional-companion-packages)',
        ];
        foreach ($handoff['extra_links'] as [$label, $templateUrl]) {
            $lines[] = '- ['.$label.']('.strtr($templateUrl, $replace).')';
        }

        return implode("\n", $lines)."\n";
    }

    private function assetPath(string $logicalName): string
    {
        $emitted = $this->assetMap[$logicalName] ?? $logicalName;

        return $this->basePath.'/website-assets/'.$emitted;
    }

    private function robotsTxt(string $site): string
    {
        $previewPrefix = ('' !== $this->basePath ? $this->basePath : '').'/preview/';

        return "User-agent: *\nAllow: /\nDisallow: {$previewPrefix}\n\nSitemap: {$site}/sitemap.xml\n";
    }

    /** @return array{recipes: list<RecipeDependency>, composer: list<PhpPackageDependency>, importmap: list<ImportmapPackageDependency>} */
    private function dependencies(Recipe $recipe): array
    {
        $dependencies = ['recipes' => [], 'composer' => [], 'importmap' => []];
        foreach ($recipe->manifest->dependencies as $dependency) {
            $group = match (true) {
                $dependency instanceof RecipeDependency => 'recipes',
                $dependency instanceof PhpPackageDependency => 'composer',
                $dependency instanceof ImportmapPackageDependency => 'importmap',
                default => null,
            };
            if (null !== $group) {
                $dependencies[$group][] = $dependency;
            }
        }

        return $dependencies;
    }

    private function llms(string $site): string
    {
        $text = (string) preg_replace_callback(
            '#\]\('.preg_quote(str_replace('https://github.com/', 'https://raw.githubusercontent.com/', $this->kit->getManifest()->homepage), '#').'/[^/)]+/([^)\s]+)\)#',
            function (array $match) use ($site): string {
                [$path, $fragment] = array_pad(explode('#', $match[1], 2), 2, null);
                $suffix = null !== $fragment ? '#'.$fragment : '';
                if (null !== $recipe = $this->docs->readmeRecipe($path)) {
                    return ']('.$site.'/r/'.$recipe.'.md'.$suffix.')';
                }

                $slug = $this->guides->slugForFile($path);
                return null !== $slug ? ']('.$site.'/'.$slug.'.md'.$suffix.')' : $match[0];
            },
            (new Filesystem())->readFile(Path::join($this->sourceRoot, 'llms.txt')),
        );

        // A branch can build against the last release's frozen index while its website already serves new guides.
        $additional = [];
        foreach ($this->guides->all() as $slug => $guide) {
            $target = '('.$site.'/'.$slug.'.md)';
            if (!str_contains($text, ']'.$target)) {
                $additional[] = '- ['.$guide['title'].']'.$target.': '.$guide['description'];
            }
        }
        if ([] !== $additional) {
            $text = rtrim($text)."\n\n## More guides on this site\n\n".implode("\n", $additional)."\n";
        }

        if ([] !== $this->companions && !str_contains($text, '## Optional companion packages')) {
            $companionLines = [
                '## Optional companion packages',
                '',
                "Independent `require-dev` Composer packages with their own repositories, release schedules, and security boundaries (see [Optional companion packages]({$site}/install.md#optional-companion-packages)):",
                '',
            ];
            foreach ($this->companions as $companion) {
                $parts = [];
                if ('' !== $companion['docsUrl']) {
                    $parts[] = "[Docs]({$companion['docsUrl']})";
                    $parts[] = "[llms.txt]({$companion['llmsUrl']})";
                    $parts[] = "[llms-full.txt]({$companion['llmsFullUrl']})";
                }
                $parts[] = "[GitHub]({$companion['sourceUrl']})";
                $parts[] = "[Packagist]({$companion['packagistUrl']})";
                $companionLines[] = "- **{$companion['title']}** (`{$companion['packageName']}`, Composer `{$companion['composerType']}`): {$companion['role']} ".implode(' · ', $parts);
            }
            $text = rtrim($text)."\n\n".implode("\n", $companionLines)."\n";
        }

        if (([] !== $this->ontology['boundaries'] || [] !== $this->ontology['terms']) && !str_contains($text, '## Terminology and boundaries')) {
            $ontologyLines = [
                '## Terminology and boundaries',
                '',
                'Canonical project boundaries and terms:',
                '',
            ];
            foreach ($this->ontology['boundaries'] as $boundary) {
                $ontologyLines[] = "- **{$boundary['title']}:** {$boundary['rule']}";
            }
            if ([] !== $this->ontology['terms']) {
                $ontologyLines[] = '';
                foreach ($this->ontology['terms'] as $term) {
                    $scope = true === $term['inKitArchive'] ? 'ships in kit archive' : 'outside kit archive';
                    $ontologyLines[] = "- **{$term['term']}** (`{$term['id']}`, {$scope}): {$term['definition']}";
                }
            }
            $text = rtrim($text)."\n\n".implode("\n", $ontologyLines)."\n";
        }

        $exports = "\n\n## Machine-readable exports\n\n"
            ."- [Full documentation corpus]({$site}/llms-full.txt): All public guides and recipe documentation concatenated into a single Markdown file.\n"
            ."- [Recipe catalog JSON]({$site}/recipes.json): Structured catalog of guides, recipe categories, dependencies, URLs and install commands.\n"
            ."- [Sitemap]({$site}/sitemap.xml): Canonical HTML URLs of the site.\n";

        return rtrim($text).$exports;
    }

    /**
     * @param list<array{id: string, title: string, recipes: list<Recipe>}> $categories
     * @param array<string, string>                                         $guideMarkdown
     * @param array<string, string>                                         $recipeMarkdown
     */
    private function llmsFull(string $site, array $categories, array $guideMarkdown, array $recipeMarkdown): string
    {
        $manifest = $this->kit->getManifest();
        $parts = [
            "# {$manifest->name} — Full Documentation\n\n"
            ."> ".self::HOME_DESCRIPTION."\n\n"
            ."- Website: {$site}/\n"
            ."- Index: {$site}/llms.txt\n"
            ."- Catalog JSON: {$site}/recipes.json\n"
            ."- Repository: {$manifest->homepage}\n"
            ."- Ref: {$this->ref}\n",
        ];

        // Standalone Markdown files use links relative to `/` (guides) or `/r/` (recipes); rebase them to canonical
        // absolute URLs so links remain valid when concatenated into `/llms-full.txt` or read offline.
        $rebase = static fn (string $markdown, string $dir): string => DocMarkup::resolveMarkdownLinks(
            $markdown,
            $dir,
            static fn (string $path): string => $site.'/'.$path,
        );

        foreach ($this->guides->all() as $slug => $guide) {
            $parts[] = "<!-- Guide: {$guide['title']} ({$site}/{$slug}/) -->\n\n".trim($rebase($guideMarkdown[$slug], ''))."\n";
        }

        foreach ($categories as $category) {
            foreach ($category['recipes'] as $recipe) {
                $parts[] = "<!-- Recipe: {$recipe->name} | Category: {$category['title']} ({$site}/r/{$recipe->name}/) -->\n\n".trim($rebase($recipeMarkdown[$recipe->name], 'r'))."\n";
            }
        }

        return implode("\n---\n\n", $parts);
    }

    /**
     * @param list<array{id: string, title: string, recipes: list<Recipe>}>                                                                          $categories
     * @param array<string, int>                                                                                                                     $counts
     * @param array<string, array{recipes: list<RecipeDependency>, composer: list<PhpPackageDependency>, importmap: list<ImportmapPackageDependency>}> $recipeDependencies
     */
    private function catalogJson(string $site, array $categories, array $counts, array $recipeDependencies, string $sourceRef): string
    {
        $manifest = $this->kit->getManifest();
        $guides = [];
        foreach ($this->guides->all() as $slug => $guide) {
            $guides[] = [
                'slug' => $slug,
                'section' => $guide['section'],
                'title' => $guide['title'],
                'description' => $guide['description'],
                'url' => $site.'/'.$slug.'/',
                'markdownUrl' => $site.'/'.$slug.'.md',
            ];
        }

        $categoryList = [];
        $recipeList = [];
        foreach ($categories as $category) {
            $categoryList[] = [
                'id' => $category['id'],
                'title' => $category['title'],
                'recipes' => array_map(static fn (Recipe $recipe): string => $recipe->name, $category['recipes']),
            ];
            foreach ($category['recipes'] as $recipe) {
                $deps = $recipeDependencies[$recipe->name] ?? ['recipes' => [], 'composer' => [], 'importmap' => []];
                $recipeList[] = [
                    'name' => $recipe->name,
                    'title' => $recipe->manifest->name,
                    'type' => $recipe->manifest->type->value,
                    'category' => $category['title'],
                    'description' => InlineMarkdownExtension::plain($recipe->getDescription() ?: $recipe->manifest->name),
                    'url' => $site.'/r/'.$recipe->name.'/',
                    'markdownUrl' => $site.'/r/'.$recipe->name.'.md',
                    'sourceUrl' => $manifest->homepage.'/tree/'.$sourceRef.'/'.$recipe->name,
                    'installCommand' => \sprintf('php bin/console ux:install %s --kit=%s:%s', $recipe->name, $manifest->homepage, $this->ref),
                    'examples' => $counts[$recipe->name] ?? 0,
                    'dependencies' => [
                        'recipes' => array_map(static fn (RecipeDependency $dep): string => $dep->name, $deps['recipes']),
                        'composer' => array_map(static fn (PhpPackageDependency $dep): string => (string) $dep, $deps['composer']),
                        'importmap' => array_map(static fn (ImportmapPackageDependency $dep): string => (string) $dep, $deps['importmap']),
                    ],
                ];
            }
        }

        $allGuides = $this->guides->all();
        $entryPoints = array_filter([
            'home' => $site.'/',
            'install' => isset($allGuides['install']) ? $site.'/install/' : null,
            'docs' => isset($allGuides['docs']) ? $site.'/docs/' : (isset($allGuides['guide']) ? $site.'/guide/' : null),
            'changelog' => isset($allGuides['changelog']) ? $site.'/changelog/' : null,
            'llms' => $site.'/llms.txt',
        ], static fn (?string $v): bool => null !== $v);

        $companionCatalog = array_map(
            static fn (array $companion): array => array_filter([
                'package' => $companion['packageName'],
                'title' => $companion['title'],
                'composerType' => $companion['composerType'],
                'description' => $companion['role'],
                'docsUrl' => '' !== $companion['docsUrl'] ? $companion['docsUrl'] : null,
                'llmsUrl' => '' !== $companion['llmsUrl'] ? $companion['llmsUrl'] : null,
                'llmsFullUrl' => '' !== $companion['llmsFullUrl'] ? $companion['llmsFullUrl'] : null,
                'repositoryUrl' => $companion['sourceUrl'],
                'packagistUrl' => $companion['packagistUrl'],
                'securityUrl' => $companion['securityUrl'],
                'guides' => $companion['links'],
            ], static fn (mixed $v): bool => null !== $v && [] !== $v),
            $this->companions,
        );

        $payload = array_filter([
            'name' => $manifest->name,
            'description' => self::HOME_DESCRIPTION,
            'version' => $this->release,
            'ref' => $this->ref,
            'lastmod' => $this->lastmod,
            'siteUrl' => $site.'/',
            'entryPoints' => $entryPoints,
            'repository' => $manifest->homepage,
            'demoSite' => self::DEMO_SITE,
            'llms' => $site.'/llms.txt',
            'llmsFull' => $site.'/llms-full.txt',
            'sitemap' => $site.'/sitemap.xml',
            'companions' => [] !== $companionCatalog ? $companionCatalog : null,
            'ontology' => ([] !== $this->ontology['boundaries'] || [] !== $this->ontology['terms']) ? $this->ontology : null,
            'guides' => $guides,
            'categories' => $categoryList,
            'recipes' => $recipeList,
        ], static fn (mixed $v): bool => null !== $v);

        return json_encode($payload, \JSON_PRETTY_PRINT | \JSON_UNESCAPED_SLASHES | \JSON_UNESCAPED_UNICODE | \JSON_THROW_ON_ERROR)."\n";
    }
}
