<?php

declare(strict_types=1);

namespace App\Kit;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/**
 * Discovers the kit's recipe template, asset, and Stimulus controller directories directly from each recipe's
 * `manifest.json` `copy-files` table so the test host reads recipes in place instead of copying files into
 * `test-host/`.
 */
#[Exclude]
final class RecipePaths
{
    /**
     * @return array{
     *     manifestFiles: list<string>,
     *     twigPaths: array<string, null>,
     *     assetPaths: array<string, string>,
     *     controllerPaths: list<string>,
     * }
     */
    public static function discover(string $kitDir, string $projectDir, bool $escapeParameters = false): array
    {
        $resolvedKit = realpath($kitDir);
        if (false === $resolvedKit || !is_file($resolvedKit.'/manifest.json')) {
            throw new \LogicException(\sprintf('No kit manifest found at "%s/manifest.json".', $kitDir));
        }

        $resolvedProject = realpath($projectDir);
        if (false === $resolvedProject || !is_dir($resolvedProject)) {
            throw new \LogicException(\sprintf('Test host directory "%s" does not exist.', $projectDir));
        }

        $manifests = glob($resolvedKit.'/*/manifest.json') ?: [];
        sort($manifests, \SORT_STRING);

        $result = new RecipeDiscoveryResult($resolvedProject, $escapeParameters, StaleCopyScanner::scanProject($resolvedProject));
        foreach ($manifests as $manifestPath) {
            RecipeManifestMapper::map($manifestPath, $resolvedProject, $result);
        }
        StaleCopyScanner::assertNone($result->staleCopies);

        return [
            'manifestFiles' => $manifests,
            'twigPaths' => $result->twigPaths,
            'assetPaths' => $result->assetPaths,
            'controllerPaths' => $result->controllerPaths,
        ];
    }
}
