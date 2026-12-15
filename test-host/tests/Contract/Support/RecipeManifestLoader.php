<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use PHPUnit\Framework\Assert;

/**
 * Loads recipe manifest dependency declarations, template ownership maps, and reviewed sink allowlists.
 */
final class RecipeManifestLoader
{
    /**
     * @return array<string, array{composer: list<string>, recipe: list<string>}>
     */
    public static function loadDeclaredDependencies(string $root): array
    {
        $manifests = glob($root.'/*/manifest.json');
        Assert::assertIsArray($manifests);
        sort($manifests);

        /** @var array<string, array{composer: list<string>, recipe: list<string>}> $declared */
        $declared = [];
        foreach ($manifests as $manifestPath) {
            $recipeName = basename(\dirname($manifestPath));
            $raw = file_get_contents($manifestPath);
            Assert::assertIsString($raw);
            $decoded = json_decode($raw, true, 512, \JSON_THROW_ON_ERROR);
            Assert::assertIsArray($decoded);
            $deps = $decoded['dependencies'] ?? [];
            Assert::assertIsArray($deps);
            $rawComposer = $deps['composer'] ?? [];
            Assert::assertIsArray($rawComposer);
            $rawRecipe = $deps['recipe'] ?? [];
            Assert::assertIsArray($rawRecipe);

            $declared[$recipeName] = [
                'composer' => array_values(array_filter($rawComposer, 'is_string')),
                'recipe' => array_values(array_filter($rawRecipe, 'is_string')),
            ];
        }

        return $declared;
    }

    /**
     * @param array<string, string> $templates
     * @return array{componentOwners: array<string, string>, templateOwners: array<string, string>}
     */
    public static function buildOwnershipMaps(array $templates): array
    {
        /** @var array<string, string> $componentOwners */
        $componentOwners = [];
        /** @var array<string, string> $templateOwners */
        $templateOwners = [];

        foreach (array_keys($templates) as $relPath) {
            $slash = strpos($relPath, '/templates/');
            Assert::assertNotFalse($slash, \sprintf('Expected recipe template under /templates/: %s', $relPath));
            $recipeName = substr($relPath, 0, $slash);
            $logicalPath = substr($relPath, $slash + \strlen('/templates/'));
            $templateOwners[$logicalPath] = $recipeName;
            if (str_starts_with($logicalPath, 'components/') && str_ends_with($logicalPath, '.html.twig')) {
                $compName = str_replace('/', ':', substr($logicalPath, \strlen('components/'), -\strlen('.html.twig')));
                $componentOwners[$compName] = $recipeName;
            }
        }

        return ['componentOwners' => $componentOwners, 'templateOwners' => $templateOwners];
    }

    /**
     * @return array<string, int>
     */
    public static function loadExpectedRawCounts(string $repoRoot): array
    {
        $rawJson = file_get_contents($repoRoot.'/config/security/sinks.json');
        Assert::assertIsString($rawJson);
        /** @var list<array{path: string, rule: string, contains: string, count: int, reason: string}> $allowlist */
        $allowlist = json_decode($rawJson, true, 512, \JSON_THROW_ON_ERROR);

        /** @var array<string, int> $expected */
        $expected = [];
        foreach ($allowlist as $entry) {
            if ('twig-raw' !== $entry['rule']) {
                continue;
            }
            $slash = strpos($entry['path'], '/');
            if (false !== $slash && is_file($repoRoot.'/'.substr($entry['path'], 0, $slash).'/manifest.json')) {
                $expected[$entry['path']] = ($expected[$entry['path']] ?? 0) + $entry['count'];
            }
        }
        ksort($expected);

        return $expected;
    }
}
