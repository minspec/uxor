<?php

declare(strict_types=1);

namespace UXor\Website;

use Symfony\Component\Filesystem\Path;

/**
 * Loads static documentation website metadata (homepage description, Quick Start commands,
 * and server-only preview notices) from `config/website/site.json`.
 *
 * @phpstan-type SiteMetadata array{
 *     homeDescription: string,
 *     quickStartAgentCommands: list<string>,
 *     serverOnly: array<string, string>,
 * }
 */
final class SiteConfig
{
    /** @return SiteMetadata */
    public static function fromSource(string $sourceRoot): array
    {
        $path = Path::join($sourceRoot, 'config/website/site.json');
        if (!is_file($path)) {
            throw new \RuntimeException('Missing required config/website/site.json.');
        }

        $raw = json_decode((string) file_get_contents($path), true, flags: \JSON_THROW_ON_ERROR);
        if (!\is_array($raw)) {
            throw new \RuntimeException('config/website/site.json must contain a JSON object.');
        }

        $homeDescription = \is_string($raw['homeDescription'] ?? null) ? trim($raw['homeDescription']) : '';
        if ('' === $homeDescription) {
            throw new \RuntimeException('config/website/site.json requires a non-empty homeDescription.');
        }

        $quickStart = $raw['quickStart'] ?? null;
        $rawCommands = \is_array($quickStart) ? ($quickStart['agentCommands'] ?? null) : null;
        if (!\is_array($rawCommands) || [] === $rawCommands) {
            throw new \RuntimeException('config/website/site.json requires a non-empty quickStart.agentCommands array.');
        }
        $quickStartAgentCommands = [];
        foreach ($rawCommands as $line) {
            if (!\is_string($line) || '' === trim($line)) {
                throw new \RuntimeException('config/website/site.json quickStart.agentCommands entries must be non-empty strings.');
            }
            $quickStartAgentCommands[] = trim($line);
        }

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
            'quickStartAgentCommands' => $quickStartAgentCommands,
            'serverOnly' => $serverOnly,
        ];
    }
}
