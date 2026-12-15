<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use PHPUnit\Framework\Assert;

/**
 * Expands a recipe manifest's `copy-files` mappings into kit-relative `.twig` template sources.
 */
final class ManifestCopyFilesScanner
{
    /**
     * @param array<string, string> $templates
     */
    public static function scanManifest(string $manifestPath, array &$templates): void
    {
        $rawManifest = file_get_contents($manifestPath);
        Assert::assertIsString($rawManifest);
        $manifest = json_decode($rawManifest, true, 512, \JSON_THROW_ON_ERROR);
        Assert::assertIsArray($manifest, \sprintf('%s must decode to a JSON object.', $manifestPath));

        $copyFiles = $manifest['copy-files'] ?? [];
        Assert::assertIsArray($copyFiles, \sprintf('%s "copy-files" must be an object.', $manifestPath));

        foreach ($copyFiles as $rawSource => $rawDestination) {
            Assert::assertIsString($rawSource);
            Assert::assertIsString($rawDestination);
            self::scanMapping($manifestPath, $rawSource, $rawDestination, $templates);
        }
    }

    /**
     * @param array<string, string> $templates
     */
    private static function scanMapping(string $manifestPath, string $rawSource, string $rawDestination, array &$templates): void
    {
        $recipeDir = str_replace('\\', '/', \dirname($manifestPath));
        $recipeName = basename($recipeDir);
        $sourceRel = ManifestPathNormalizer::normalize($rawSource, $manifestPath);
        $destNormalized = str_replace('\\', '/', strtr($rawDestination, [
            '%COMPONENTS_DIR%' => 'templates/components',
            '%CONTROLLERS_DIR%' => 'assets/controllers',
        ]));
        $destRel = ManifestPathNormalizer::normalize($destNormalized, $manifestPath);
        $sourceAbs = '' === $sourceRel ? $recipeDir : $recipeDir.'/'.$sourceRel;
        Assert::assertTrue(is_dir($sourceAbs) || is_file($sourceAbs), \sprintf('%s copy-files source "%s" does not exist.', $manifestPath, $rawSource));

        if (is_dir($sourceAbs)) {
            ManifestDirectoryScanner::scan($sourceAbs, $recipeDir, $recipeName, $destRel, $templates);

            return;
        }
        $installedDest = str_ends_with($destNormalized, '/')
            ? ('' === $destRel ? basename($sourceAbs) : $destRel.'/'.basename($sourceAbs))
            : $destRel;
        if (str_starts_with($installedDest, 'templates/') && (str_ends_with(strtolower($installedDest), '.twig') || str_ends_with(strtolower($sourceAbs), '.twig'))) {
            ManifestDirectoryScanner::recordFile($sourceAbs, $recipeDir, $recipeName, $templates);
        }
    }
}
