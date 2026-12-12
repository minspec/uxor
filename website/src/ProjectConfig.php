<?php

declare(strict_types=1);

namespace UXor\Website;

use Symfony\Component\Filesystem\Path;

/**
 * Loads shared repository identity and cross-repo URL contracts from `config/project/project.json`
 * so the documentation website avoids hardcoded sibling URLs.
 *
 * @phpstan-type RepoContract array{repo: string, docsUrl: string, packageName?: string}
 * @phpstan-type ProjectMetadata array{
 *     org: string,
 *     repo: string,
 *     docsUrl: string,
 *     demoSiteUrl: string,
 *     repos: array<string, RepoContract>,
 * }
 */
final class ProjectConfig
{
    private const DEFAULT_DEMO_SITE = 'https://minspec.github.io/uxor-demo-app/';

    /** @return ProjectMetadata */
    public static function fromSource(string $sourceRoot): array
    {
        $path = Path::join($sourceRoot, 'config/project/project.json');
        if (!is_file($path)) {
            return [
                'org' => 'minspec',
                'repo' => 'minspec/uxor',
                'docsUrl' => 'https://minspec.github.io/uxor/',
                'demoSiteUrl' => self::DEFAULT_DEMO_SITE,
                'repos' => [],
            ];
        }

        $raw = json_decode((string) file_get_contents($path), true, flags: \JSON_THROW_ON_ERROR);
        if (!\is_array($raw)) {
            throw new \RuntimeException('config/project/project.json must contain a JSON object.');
        }

        $repos = [];
        if (\is_array($raw['repos'] ?? null)) {
            foreach ($raw['repos'] as $key => $entry) {
                if (
                    !\is_string($key)
                    || !\is_array($entry)
                    || !\is_string($entry['repo'] ?? null)
                    || !\is_string($entry['docsUrl'] ?? null)
                ) {
                    continue;
                }
                $item = [
                    'repo' => $entry['repo'],
                    'docsUrl' => rtrim($entry['docsUrl'], '/').'/',
                ];
                if (\is_string($entry['packageName'] ?? null) && '' !== trim($entry['packageName'])) {
                    $item['packageName'] = trim($entry['packageName']);
                }
                $repos[$key] = $item;
            }
        }

        $demoSiteUrl = $repos['uxor-demo-app']['docsUrl'] ?? self::DEFAULT_DEMO_SITE;

        return [
            'org' => \is_string($raw['org'] ?? null) && '' !== trim($raw['org']) ? trim($raw['org']) : 'minspec',
            'repo' => \is_string($raw['repo'] ?? null) && '' !== trim($raw['repo']) ? trim($raw['repo']) : 'minspec/uxor',
            'docsUrl' => \is_string($raw['docsUrl'] ?? null) && '' !== trim($raw['docsUrl']) ? rtrim(trim($raw['docsUrl']), '/').'/' : 'https://minspec.github.io/uxor/',
            'demoSiteUrl' => $demoSiteUrl,
            'repos' => $repos,
        ];
    }
}
