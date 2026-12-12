<?php

declare(strict_types=1);

namespace UXor\Website;

use Symfony\Component\Filesystem\Path;

/**
 * Loads declarative companion-package metadata from `config/project/companions.json` so the website homepage,
 * ecosystem footer, and `recipes.json` stay in sync with `INSTALL.md` and `SECURITY.md`.
 *
 * @phpstan-type CompanionLink array{label: string, url: string}
 * @phpstan-type Companion array{
 *     packageName: string,
 *     title: string,
 *     repo: string,
 *     composerType: string,
 *     role: string,
 *     boundaries: list<string>,
 *     docsUrl: string,
 *     llmsUrl: string,
 *     llmsFullUrl: string,
 *     sourceUrl: string,
 *     packagistUrl: string,
 *     securityUrl: string,
 *     links: list<CompanionLink>,
 * }
 */
final class Companions
{
    /** @return list<Companion> */
    public static function fromSource(string $sourceRoot): array
    {
        $path = Path::join($sourceRoot, 'config/project/companions.json');
        if (!is_file($path)) {
            return [];
        }

        $raw = json_decode((string) file_get_contents($path), true, flags: \JSON_THROW_ON_ERROR);
        if (!\is_array($raw)) {
            throw new \RuntimeException('config/project/companions.json must contain a JSON array.');
        }

        $companions = [];
        foreach ($raw as $entry) {
            if (!\is_array($entry) || !\is_string($entry['packageName'] ?? null) || !\is_string($entry['repo'] ?? null)) {
                continue;
            }
            $packageName = $entry['packageName'];
            $repo = $entry['repo'];
            $docsRaw = \is_string($entry['docsUrl'] ?? null) ? $entry['docsUrl'] : '';
            $docsUrl = '' !== $docsRaw ? rtrim($docsRaw, '/').'/' : '';
            $links = [];
            if ('' !== $docsUrl && \is_array($entry['docsLinks'] ?? null)) {
                foreach ($entry['docsLinks'] as $link) {
                    if (\is_array($link) && \is_string($link['label'] ?? null) && \is_string($link['path'] ?? null)) {
                        $links[] = [
                            'label' => $link['label'],
                            'url' => $docsUrl.ltrim($link['path'], '/'),
                        ];
                    }
                }
            }
            $boundaries = [];
            if (\is_array($entry['boundaries'] ?? null)) {
                foreach ($entry['boundaries'] as $item) {
                    if (\is_string($item) && '' !== trim($item)) {
                        $boundaries[] = $item;
                    }
                }
            }

            $companions[] = [
                'packageName' => $packageName,
                'title' => \is_string($entry['title'] ?? null) ? $entry['title'] : $packageName,
                'repo' => $repo,
                'composerType' => \is_string($entry['composerType'] ?? null) ? $entry['composerType'] : 'library',
                'role' => \is_string($entry['role'] ?? null) ? $entry['role'] : '',
                'boundaries' => $boundaries,
                'docsUrl' => $docsUrl,
                'llmsUrl' => '' !== $docsUrl ? $docsUrl.'llms.txt' : '',
                'llmsFullUrl' => '' !== $docsUrl ? $docsUrl.'llms-full.txt' : '',
                'sourceUrl' => 'https://github.com/'.$repo,
                'packagistUrl' => 'https://packagist.org/packages/'.$packageName,
                'securityUrl' => 'https://github.com/'.$repo.'/security/advisories/new',
                'links' => $links,
            ];
        }

        return $companions;
    }
}
