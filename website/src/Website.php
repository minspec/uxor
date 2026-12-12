<?php

declare(strict_types=1);

namespace UXor\Website;

use Symfony\Component\Filesystem\Filesystem;
use Symfony\Component\Filesystem\Path;
use Symfony\Component\Routing\Generator\UrlGenerator;
use Symfony\Component\Routing\RequestContext;
use Symfony\Component\Routing\Route;
use Symfony\Component\Routing\RouteCollection;
use Symfony\UX\Toolkit\Component\ComponentDocParser;
use Symfony\UX\Toolkit\Component\PropsDeclarationParser;
use Symfony\UX\Toolkit\Dependency\ImportmapPackageDependency;
use Symfony\UX\Toolkit\Dependency\PhpPackageDependency;
use Symfony\UX\Toolkit\Dependency\RecipeDependency;
use Symfony\UX\Toolkit\Recipe\Recipe;
use Symfony\UX\Toolkit\Recipe\RecipeType;
use Twig\Environment;
use Twig\Loader\FilesystemLoader;
use Twig\TwigFunction;
use Twig\TwigTest;
use UXor\Kit\KitReader;

final class Website
{
    /** Concise home meta description kept within standard search snippet length (~160 chars). */
    private const HOME_DESCRIPTION = 'Symfony UX Toolkit of Twig components, layouts, Tailwind CSS v4 themes and Stimulus controllers owned directly by your Symfony application.';

    private const SERVER_ONLY = [
        'oauth' => 'provider sign-in, callbacks and account connections require Symfony and configured provider applications; the static examples show the presentation only',
        'social-login' => 'provider sign-in requires the application server; the static examples show the login and registration cards',
        'connected-accounts' => 'connecting and disconnecting accounts requires authenticated server requests; the static examples use disabled actions',
        'danger-zone' => 'submitting the destructive POST form requires the application server; the confirmation dialog opens and closes interactively',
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
    private readonly string $demoSiteUrl;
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
        $projectConfig = ProjectConfig::fromSource($sourceRoot);
        $this->demoSiteUrl = $projectConfig['demoSiteUrl'];
        $this->companions = Companions::fromSource($sourceRoot);
        $this->ontology = Ontology::fromSource($sourceRoot);
        $ecosystem = [
            ...array_map(
                static fn (array $companion): array => [
                    'title' => \sprintf('%s (%s)', $companion['title'], $companion['packageName']),
                    'url' => '' !== $companion['docsUrl'] ? $companion['docsUrl'] : $companion['sourceUrl'],
                ],
                $this->companions,
            ),
            ['title' => 'UXor Demo App', 'url' => $this->demoSiteUrl],
        ];
        $this->ref = $release ?? $branch;
        $this->twig->addGlobal('kit', $this->kit->getKit());
        $this->twig->addGlobal('repository', $this->kit->getManifest()->homepage);
        $this->twig->addGlobal('demo_site', $this->demoSiteUrl);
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
                    $guide['audience'],
                ),
            ] + $this->guides->render($slug, $this->ref) + $guide);
            $markdown = $this->guides->markdown($slug, $this->ref);
            $guideMarkdown[$slug] = $markdown;
            $files->dumpFile($output.'/'.$slug.'.md', $markdown);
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

    private function assetPath(string $logicalName): string
    {
        $emitted = $this->assetMap[$logicalName] ?? $logicalName;

        return $this->basePath.'/website-assets/'.$emitted;
    }

    private function robotsTxt(string $site): string
    {
        $previewPrefix = $this->basePath.'/preview/';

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

        // A branch can build against the last release's frozen index while its website already serves new guides or recipes.
        $additionalRecipes = [];
        foreach ($this->kit->getRecipes() as $recipe) {
            $target = '('.$site.'/r/'.$recipe->name.'.md)';
            if (!str_contains($text, ']'.$target)) {
                $description = InlineMarkdownExtension::plain($recipe->getDescription() ?: $recipe->manifest->name);
                $additionalRecipes[] = '- ['.$recipe->name.']'.$target.': '.$description;
            }
        }
        if ([] !== $additionalRecipes) {
            $text = rtrim($text)."\n\n## More recipes on this site\n\n".implode("\n", $additionalRecipes)."\n";
        }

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

        $exports = "\n\n## Machine-readable exports\n\n"
            ."- [Full documentation corpus]({$site}/llms-full.txt): All consumer guides and recipe documentation concatenated into a single Markdown file.\n"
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
            if (GuideDocs::AUDIENCE_CONTRIBUTOR === $guide['audience']) {
                continue;
            }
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
                'audience' => $guide['audience'],
                'title' => $guide['title'],
                'description' => $guide['description'],
                'url' => $site.'/'.$slug.'/',
                'markdownUrl' => $site.'/'.$slug.'.md',
            ];
        }

        $docParser = new ComponentDocParser();
        $propsParser = new PropsDeclarationParser();
        $directRecipeDeps = [];
        foreach ($recipeDependencies as $name => $deps) {
            $directRecipeDeps[$name] = array_map(static fn (RecipeDependency $dep): string => $dep->name, $deps['recipes']);
        }
        $transitiveByRecipe = [];
        foreach (array_keys($directRecipeDeps) as $name) {
            $visited = [];
            $queue = $directRecipeDeps[$name];
            while ([] !== $queue) {
                $depName = array_shift($queue);
                if ($depName === $name || isset($visited[$depName])) {
                    continue;
                }
                $visited[$depName] = true;
                foreach ($directRecipeDeps[$depName] ?? [] as $next) {
                    if (!isset($visited[$next])) {
                        $queue[] = $next;
                    }
                }
            }
            $list = array_keys($visited);
            sort($list);
            $transitiveByRecipe[$name] = $list;
        }
        $usedInBlocks = [];
        foreach ($categories as $category) {
            foreach ($category['recipes'] as $recipe) {
                if (RecipeType::Block !== $recipe->manifest->type) {
                    continue;
                }
                foreach ($transitiveByRecipe[$recipe->name] ?? [] as $depName) {
                    $usedInBlocks[$depName][$recipe->name] = true;
                }
            }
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
                $composerDeps = array_map(static fn (PhpPackageDependency $dep): string => (string) $dep, $deps['composer']);
                $importmapDeps = array_map(static fn (ImportmapPackageDependency $dep): string => (string) $dep, $deps['importmap']);
                $transitive = $transitiveByRecipe[$recipe->name] ?? [];
                $meta = $this->recipeMetadata($recipe, $docParser, $propsParser, $composerDeps, $transitive);
                $blocksUsing = array_keys($usedInBlocks[$recipe->name] ?? []);
                sort($blocksUsing);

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
                    'twigComponents' => $meta['twigComponents'],
                    'appTemplates' => $meta['appTemplates'],
                    'files' => $meta['files'],
                    'controllers' => $meta['controllers'],
                    'capabilities' => $meta['capabilities'],
                    'dependencies' => [
                        'recipes' => $directRecipeDeps[$recipe->name] ?? [],
                        'composer' => $composerDeps,
                        'importmap' => $importmapDeps,
                    ],
                    'transitiveDependencies' => $transitive,
                    'usedInBlocks' => $blocksUsing,
                ];
            }
        }

        $allGuides = $this->guides->all();
        $entryPoints = array_filter([
            'home' => $site.'/',
            'install' => isset($allGuides['install']) ? $site.'/install/' : null,
            'docs' => isset($allGuides['docs']) ? $site.'/docs/' : null,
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
            'demoSite' => $this->demoSiteUrl,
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

    /**
     * @param list<string> $composerDeps
     * @param list<string> $transitiveDeps
     *
     * @return array{
     *     twigComponents: list<array{name: string, template: string, props: list<array<string, mixed>>, blocks: list<array{name: string, description: string}>}>,
     *     appTemplates: list<array{template: string, kind: string, baseClass: ?string, blocks: list<array{name: string, description: string}>}>,
     *     files: list<string>,
     *     controllers: list<string>,
     *     capabilities: list<string>,
     * }
     */
    private function recipeMetadata(Recipe $recipe, ComponentDocParser $docParser, PropsDeclarationParser $propsParser, array $composerDeps, array $transitiveDeps): array
    {
        $files = [];
        $controllers = [];
        $twigComponents = [];
        $appTemplates = [];
        $capabilities = [];
        $isLiveRecipe = false;
        foreach ($composerDeps as $pkg) {
            if (str_starts_with($pkg, 'symfony/ux-live-component')) {
                $isLiveRecipe = true;
                $capabilities['live'] = true;
            }
        }

        // First pass: inspect copied PHP classes for concrete #[AsLiveComponent] bindings and abstract base classes.
        $concreteLiveTemplates = [];
        $abstractBaseClass = null;
        foreach ($recipe->getFiles() as $file) {
            $dest = str_replace('\\', '/', $file->destinationRelativePathName);
            if (!str_starts_with($dest, 'src/') || !str_ends_with($dest, '.php')) {
                continue;
            }
            $phpSource = (string) file_get_contents(Path::join($recipe->absolutePath, $file->sourceRelativePathName));
            $code = '';
            foreach (token_get_all($phpSource) as $token) {
                if (\is_array($token) && (\T_COMMENT === $token[0] || \T_DOC_COMMENT === $token[0])) {
                    continue;
                }
                $code .= \is_array($token) ? $token[1] : $token;
            }
            $ns = preg_match('/^\s*namespace\s+([^;]+);/m', $code, $nsMatch) ? trim($nsMatch[1]) : '';
            if (preg_match('/#\[AsLiveComponent\b([^\]]*)\]/s', $code, $attrMatch)) {
                if (preg_match('/template\s*:\s*[\'"]([^\'"]+)[\'"]/', $attrMatch[1], $tplMatch)) {
                    $concreteLiveTemplates['templates/'.ltrim($tplMatch[1], '/')] = true;
                } elseif (preg_match('/\bclass\s+([A-Za-z_]\w*)/', $code, $clsMatch)) {
                    $concreteLiveTemplates['templates/components/'.$clsMatch[1].'.html.twig'] = true;
                }
            } elseif (preg_match('/\babstract\s+class\s+([A-Za-z_]\w*)/', $code, $absMatch)) {
                $abstractBaseClass = '' !== $ns ? $ns.'\\'.$absMatch[1] : $absMatch[1];
            }
        }

        foreach ($recipe->getFiles() as $file) {
            $dest = str_replace('\\', '/', $file->destinationRelativePathName);
            $files[] = $dest;

            if (preg_match('#(?:^|/)controllers/([a-z0-9_]+)_controller\.js$#', $dest, $match)) {
                $controllers[] = str_replace('_', '-', $match[1]);
                $capabilities['interactive'] = true;
            }
            if (str_ends_with($dest, '.css')) {
                $capabilities['stylesheets'] = true;
            }
            if (str_starts_with($dest, 'src/') && str_ends_with($dest, '.php')) {
                $capabilities['php-classes'] = true;
            }

            if (preg_match('#(?:^|/)templates/components/(.+)\.html\.twig$#', $dest, $match)) {
                $componentName = str_replace('/', ':', $match[1]);
                $source = (string) file_get_contents(Path::join($recipe->absolutePath, $file->sourceRelativePathName));
                if (str_contains($source, 'ux:icon')) {
                    $capabilities['icons'] = true;
                }
                if (str_contains($source, 'data-turbo') || str_contains($source, 'turbo-frame')) {
                    $capabilities['turbo'] = true;
                }
                if (str_contains($source, 'form_theme') || str_contains($source, 'FormView')) {
                    $capabilities['form'] = true;
                }

                $doc = $docParser->parse($source);
                $declaration = $propsParser->parse($source);
                $hasDefaultByName = [];
                if (null !== $declaration) {
                    foreach ($declaration->props as $declared) {
                        $hasDefaultByName[$declared->name] = $declared->hasDefault;
                    }
                }

                $blocks = [];
                foreach ($doc->blocks as $block) {
                    $blocks[] = [
                        'name' => $block->name,
                        'description' => $block->description,
                    ];
                }

                // A Live recipe shipping an abstract base class and a component template with no {% props %} and no
                // concrete #[AsLiveComponent] class provides an app-bound base template, not a directly callable tag.
                if ($isLiveRecipe && null === $declaration && !isset($concreteLiveTemplates[$dest]) && null !== $abstractBaseClass) {
                    $appTemplates[] = [
                        'template' => $dest,
                        'kind' => 'live-component-base',
                        'baseClass' => $abstractBaseClass,
                        'blocks' => $blocks,
                    ];
                    continue;
                }

                $props = [];
                foreach ($doc->props as $prop) {
                    $hasDefault = $hasDefaultByName[$prop->name] ?? (null !== $prop->default);
                    $entry = [
                        'name' => $prop->name,
                        'type' => $prop->type,
                        'description' => $prop->description,
                        'required' => !$hasDefault,
                    ];
                    if (null !== $prop->default) {
                        $entry['default'] = $prop->default;
                    } elseif ($hasDefault) {
                        $entry['defaultGenerated'] = true;
                    }
                    $props[] = $entry;
                }
                $twigComponents[] = [
                    'name' => $componentName,
                    'template' => $dest,
                    'props' => $props,
                    'blocks' => $blocks,
                ];
            }
        }

        if (\in_array('form-theme', $transitiveDeps, true) || 'form-theme' === $recipe->name) {
            $capabilities['form'] = true;
        }
        if (\in_array('turbo', $transitiveDeps, true) || 'turbo' === $recipe->name) {
            $capabilities['turbo'] = true;
        }

        sort($files);
        $controllers = array_values(array_unique($controllers));
        sort($controllers);
        $capabilityList = array_keys($capabilities);
        sort($capabilityList);

        return [
            'twigComponents' => $twigComponents,
            'appTemplates' => $appTemplates,
            'files' => $files,
            'controllers' => $controllers,
            'capabilities' => $capabilityList,
        ];
    }
}
