<?php

declare(strict_types=1);

namespace App\Kit;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/**
 * Maps one recipe manifest's `copy-files` table into Twig, AssetMapper, and Stimulus controller paths.
 */
#[Exclude]
final class RecipeManifestMapper
{
    public static function map(string $manifestPath, string $resolvedProject, RecipeDiscoveryResult $result): void
    {
        $recipeDir = \dirname($manifestPath);
        $recipe = basename($recipeDir);
        $copyFiles = self::readCopyFiles($recipe, $recipeDir, $manifestPath);

        foreach ($copyFiles as $source => $destination) {
            if (!\is_string($source) || !\is_string($destination)) {
                throw new \LogicException(\sprintf('Recipe "%s": copy-files entries must map string paths.', $recipe));
            }
            self::mapEntry($recipeDir, $source, $destination, $resolvedProject, $result);
        }
    }

    /** @return array<array-key, mixed> */
    private static function readCopyFiles(string $recipe, string $recipeDir, string $manifestPath): array
    {
        if (is_link($recipeDir)) {
            throw new \LogicException(\sprintf('Recipe "%s": recipe directory must not be a symlink.', $recipe));
        }
        if (is_link($manifestPath)) {
            throw new \LogicException(\sprintf('Recipe "%s": manifest.json must not be a symlink.', $recipe));
        }
        $raw = file_get_contents($manifestPath);
        if (false === $raw) {
            throw new \LogicException(\sprintf('Recipe "%s": unable to read manifest.json.', $recipe));
        }
        /** @var array<string, mixed> $manifest */
        $manifest = json_decode($raw, true, flags: \JSON_THROW_ON_ERROR);
        $copyFiles = $manifest['copy-files'] ?? [];
        if (!\is_array($copyFiles)) {
            throw new \LogicException(\sprintf('Recipe "%s": copy-files must be an object.', $recipe));
        }

        return $copyFiles;
    }

    private static function mapEntry(
        string $recipeDir,
        string $source,
        string $destination,
        string $resolvedProject,
        RecipeDiscoveryResult $result,
    ): void {
        $recipe = basename($recipeDir);
        RecipePathGuard::assertSafeRelativePath($recipe, $source);
        RecipePathGuard::assertSafeRelativePath($recipe, $destination);

        $sourceTrimmed = trim($source, '/');
        $destinationTrimmed = trim($destination, '/');
        RecipePathGuard::assertSafeSourceDir($recipe, $source, $recipeDir, $sourceTrimmed);
        $sourceDir = $recipeDir.'/'.$sourceTrimmed;

        foreach (RecipeSourceScanner::collectSourceFiles($recipe, $sourceTrimmed, $sourceDir) as $relFile) {
            $destRel = $destinationTrimmed.'/'.$relFile;
            $destPath = $resolvedProject.'/'.$destRel;
            if (is_link($destPath) || is_file($destPath)) {
                $result->staleCopies[] = $destRel;
            }
        }

        RecipeDestinationRegistrar::register($recipe, $destination, $sourceDir, $result);
    }
}
