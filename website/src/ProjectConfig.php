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
    /** @return ProjectMetadata */
    public static function fromSource(string $sourceRoot): array
    {
        $path = Path::join($sourceRoot, 'config/project/project.json');
        if (!is_file($path)) {
            throw new \RuntimeException('Missing required config/project/project.json.');
        }

        $raw = json_decode((string) file_get_contents($path), true, flags: \JSON_THROW_ON_ERROR);
        if (!\is_array($raw)) {
            throw new \RuntimeException('config/project/project.json must contain a JSON object.');
        }

        $org = \is_string($raw['org'] ?? null) ? trim($raw['org']) : '';
        $repo = \is_string($raw['repo'] ?? null) ? trim($raw['repo']) : '';
        $docsUrl = \is_string($raw['docsUrl'] ?? null) ? rtrim(trim($raw['docsUrl']), '/').'/' : '';
        if ('' === $org || '' === $repo || '/' === $docsUrl) {
            throw new \RuntimeException('config/project/project.json requires non-empty org, repo, and docsUrl.');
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

        $demoSiteUrl = $repos['uxor-demo-app']['docsUrl'] ?? '';
        if ('' === $demoSiteUrl) {
            throw new \RuntimeException('config/project/project.json requires repos.uxor-demo-app.docsUrl.');
        }

        return [
            'org' => $org,
            'repo' => $repo,
            'docsUrl' => $docsUrl,
            'demoSiteUrl' => $demoSiteUrl,
            'repos' => $repos,
        ];
    }
}
