<?php

declare(strict_types=1);

namespace UXor\Website;

use Symfony\UX\Toolkit\Dependency\ImportmapPackageDependency;
use Symfony\UX\Toolkit\Dependency\PhpPackageDependency;
use Symfony\UX\Toolkit\Dependency\RecipeDependency;
use Symfony\UX\Toolkit\Recipe\Recipe;

/**
 * Generates Schema.org JSON-LD graphs for the static documentation site (SEO and Answer Engine Optimization).
 */
final class StructuredData
{
    private const MIT_LICENSE = 'https://opensource.org/licenses/MIT';

    /**
     * @param list<array{id: string, title: string, recipes: list<Recipe>}> $categories
     */
    public static function home(
        string $name,
        string $description,
        string $siteUrl,
        string $repository,
        string $ogImage,
        ?string $version,
        ?string $lastmod,
        array $categories,
    ): string {
        $base = rtrim($siteUrl, '/');
        $siteId = $base.'/#website';
        $softwareId = $base.'/#software';

        $items = [];
        $position = 1;
        foreach ($categories as $category) {
            $items[] = [
                '@type' => 'ListItem',
                'position' => $position++,
                'name' => $category['title'],
                'url' => $base.'/#'.$category['id'],
            ];
        }

        $software = array_filter([
            '@type' => 'SoftwareSourceCode',
            '@id' => $softwareId,
            'name' => $name,
            'description' => $description,
            'url' => $base.'/',
            'codeRepository' => $repository,
            'license' => self::MIT_LICENSE,
            'programmingLanguage' => ['PHP', 'Twig', 'CSS', 'JavaScript'],
            'runtimePlatform' => 'Symfony UX',
            'softwareVersion' => $version,
            'dateModified' => $lastmod,
            'image' => $ogImage,
            'keywords' => 'Symfony UX, Symfony UX Toolkit, Twig components, Tailwind CSS v4, Stimulus, Turbo, Live Components',
        ], static fn (mixed $v): bool => null !== $v);

        return self::encode([
            '@context' => 'https://schema.org',
            '@graph' => [
                [
                    '@type' => 'WebSite',
                    '@id' => $siteId,
                    'name' => $name,
                    'url' => $base.'/',
                    'description' => $description,
                    'inLanguage' => 'en',
                    'about' => ['@id' => $softwareId],
                ],
                $software,
                [
                    '@type' => 'ItemList',
                    'name' => $name.' recipe categories',
                    'itemListElement' => $items,
                ],
            ],
        ]);
    }

    public static function guide(
        string $siteName,
        string $title,
        string $description,
        string $canonical,
        string $markdownUrl,
        string $siteUrl,
        string $ogImage,
        ?string $lastmod,
        string $audience = GuideDocs::AUDIENCE_CONSUMER,
    ): string {
        $base = rtrim($siteUrl, '/');
        $article = array_filter([
            '@type' => 'TechArticle',
            'headline' => $title,
            'description' => $description,
            'url' => $canonical,
            'inLanguage' => 'en',
            'image' => $ogImage,
            'dateModified' => $lastmod,
            'audience' => [
                '@type' => 'Audience',
                'audienceType' => $audience,
            ],
            'isPartOf' => ['@id' => $base.'/#website'],
            'mainEntityOfPage' => ['@type' => 'WebPage', '@id' => $canonical],
            'encoding' => [
                '@type' => 'MediaObject',
                'encodingFormat' => 'text/markdown',
                'contentUrl' => $markdownUrl,
            ],
        ], static fn (mixed $v): bool => null !== $v);

        return self::encode([
            '@context' => 'https://schema.org',
            '@graph' => [
                $article,
                self::breadcrumbs([
                    [$siteName, $base.'/'],
                    ['Guides', $base.'/#guides'],
                    [$title, $canonical],
                ]),
            ],
        ]);
    }

    /**
     * @param array{id: string, title: string}|null $category
     * @param array{recipes: list<RecipeDependency>, composer: list<PhpPackageDependency>, importmap: list<ImportmapPackageDependency>} $dependencies
     */
    public static function recipe(
        string $siteName,
        Recipe $recipe,
        string $description,
        string $canonical,
        string $markdownUrl,
        string $sourceUrl,
        string $siteUrl,
        string $ogImage,
        ?array $category,
        array $dependencies,
        ?string $version,
        ?string $lastmod,
    ): string {
        $base = rtrim($siteUrl, '/');
        $codeId = $canonical.'#source';

        $languages = self::detectLanguages($recipe);
        $requirements = [];
        foreach ($dependencies['composer'] as $dep) {
            $requirements[] = (string) $dep;
        }
        foreach ($dependencies['importmap'] as $dep) {
            $requirements[] = (string) $dep;
        }
        foreach ($dependencies['recipes'] as $dep) {
            $requirements[] = $siteName.' recipe: '.$dep->name;
        }

        $source = array_filter([
            '@type' => 'SoftwareSourceCode',
            '@id' => $codeId,
            'name' => $recipe->manifest->name.' ('.$siteName.')',
            'description' => $description,
            'url' => $canonical,
            'codeRepository' => $sourceUrl,
            'license' => self::MIT_LICENSE,
            'programmingLanguage' => $languages,
            'runtimePlatform' => 'Symfony UX',
            'softwareVersion' => $version,
            'softwareRequirements' => [] !== $requirements ? $requirements : null,
            'dateModified' => $lastmod,
            'isPartOf' => ['@id' => $base.'/#software'],
        ], static fn (mixed $v): bool => null !== $v);

        $article = array_filter([
            '@type' => 'TechArticle',
            'headline' => $recipe->manifest->name.' — Symfony UX '.ucfirst($recipe->manifest->type->value),
            'description' => $description,
            'url' => $canonical,
            'inLanguage' => 'en',
            'image' => $ogImage,
            'dateModified' => $lastmod,
            'about' => ['@id' => $codeId],
            'isPartOf' => ['@id' => $base.'/#website'],
            'mainEntityOfPage' => ['@type' => 'WebPage', '@id' => $canonical],
            'encoding' => [
                '@type' => 'MediaObject',
                'encodingFormat' => 'text/markdown',
                'contentUrl' => $markdownUrl,
            ],
        ], static fn (mixed $v): bool => null !== $v);

        $crumbs = [
            [$siteName, $base.'/'],
            ['Recipes', $base.'/#recipes'],
        ];
        if (null !== $category) {
            $crumbs[] = [$category['title'], $base.'/#'.$category['id']];
        }
        $crumbs[] = [$recipe->manifest->name, $canonical];

        return self::encode([
            '@context' => 'https://schema.org',
            '@graph' => [
                $source,
                $article,
                self::breadcrumbs($crumbs),
            ],
        ]);
    }

    /** @return list<string> */
    private static function detectLanguages(Recipe $recipe): array
    {
        $languages = [];
        foreach (array_keys($recipe->manifest->copyFiles) as $sourcePath) {
            $normalized = trim((string) $sourcePath, '/');
            $fullPath = $recipe->absolutePath.'/'.$normalized;
            $files = is_dir($fullPath)
                ? new \RecursiveIteratorIterator(new \RecursiveDirectoryIterator($fullPath, \FilesystemIterator::SKIP_DOTS))
                : (is_file($fullPath) ? [new \SplFileInfo($fullPath)] : []);
            foreach ($files as $file) {
                if (!$file instanceof \SplFileInfo || !$file->isFile()) {
                    continue;
                }
                match (strtolower($file->getExtension())) {
                    'twig' => ($languages['Twig'] = $languages['HTML'] = true),
                    'php' => ($languages['PHP'] = true),
                    'js', 'mjs' => ($languages['JavaScript'] = true),
                    'css' => ($languages['CSS'] = true),
                    default => null,
                };
            }
        }
        if ([] === $languages) {
            $languages['Twig'] = true;
        }

        return array_keys($languages);
    }

    /** @param list<array{0: string, 1: string}> $items */
    private static function breadcrumbs(array $items): array
    {
        $elements = [];
        foreach ($items as $index => [$name, $url]) {
            $elements[] = [
                '@type' => 'ListItem',
                'position' => $index + 1,
                'name' => $name,
                'item' => $url,
            ];
        }

        return [
            '@type' => 'BreadcrumbList',
            'itemListElement' => $elements,
        ];
    }

    /** @param array<string, mixed> $data */
    private static function encode(array $data): string
    {
        return json_encode(
            $data,
            \JSON_UNESCAPED_SLASHES | \JSON_UNESCAPED_UNICODE | \JSON_HEX_TAG | \JSON_HEX_AMP | \JSON_THROW_ON_ERROR,
        );
    }
}
