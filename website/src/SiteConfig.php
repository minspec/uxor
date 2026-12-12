<?php

declare(strict_types=1);

namespace UXor\Website;

use Symfony\Component\Filesystem\Path;

/**
 * Loads static documentation website metadata (homepage description and server-only preview notices)
 * from `config/website/site.json`.
 *
 * @phpstan-type SiteMetadata array{
 *     homeDescription: string,
 *     serverOnly: array<string, string>,
 * }
 */
final class SiteConfig
{
    private const DEFAULT_HOME_DESCRIPTION = 'Symfony UX Toolkit of Twig components, layouts, Tailwind CSS v4 themes and Stimulus controllers owned directly by your Symfony application.';

    /** @return SiteMetadata */
    public static function fromSource(string $sourceRoot): array
    {
        $path = Path::join($sourceRoot, 'config/website/site.json');
        if (!is_file($path)) {
            return [
                'homeDescription' => self::DEFAULT_HOME_DESCRIPTION,
                'serverOnly' => [],
            ];
        }

        $raw = json_decode((string) file_get_contents($path), true, flags: \JSON_THROW_ON_ERROR);
        if (!\is_array($raw)) {
            throw new \RuntimeException('config/website/site.json must contain a JSON object.');
        }

        $homeDescription = \is_string($raw['homeDescription'] ?? null) && '' !== trim($raw['homeDescription'])
            ? trim($raw['homeDescription'])
            : self::DEFAULT_HOME_DESCRIPTION;

        $serverOnly = [];
        if (\is_array($raw['serverOnly'] ?? null)) {
            foreach ($raw['serverOnly'] as $recipe => $notice) {
                if (\is_string($recipe) && '' !== trim($recipe) && \is_string($notice) && '' !== trim($notice)) {
                    $serverOnly[trim($recipe)] = trim($notice);
                }
            }
        }

        return [
            'homeDescription' => $homeDescription,
            'serverOnly' => $serverOnly,
        ];
    }
}
