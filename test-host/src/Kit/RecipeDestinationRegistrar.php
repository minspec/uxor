<?php

declare(strict_types=1);

namespace App\Kit;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/**
 * Registers a validated recipe `copy-files` destination into Twig, AssetMapper, or Stimulus controller paths.
 */
#[Exclude]
final class RecipeDestinationRegistrar
{
    public static function register(
        string $recipe,
        string $destination,
        string $sourceDir,
        RecipeDiscoveryResult $result,
    ): void {
        $destinationTrimmed = trim($destination, '/');
        if ('templates' === $destinationTrimmed) {
            $result->twigPaths[$result->format($sourceDir)] = null;

            return;
        }
        if ('assets' === $destinationTrimmed || str_starts_with($destinationTrimmed, 'assets/')) {
            $namespace = 'assets' === $destinationTrimmed ? '' : substr($destinationTrimmed, \strlen('assets/'));
            $result->assetPaths[$result->format($sourceDir)] = $namespace;
            if ('' === $namespace && is_dir($sourceDir.'/controllers')) {
                $result->controllerPaths[] = $result->format($sourceDir.'/controllers');
            } elseif ('controllers' === $namespace) {
                $result->controllerPaths[] = $result->format($sourceDir);
            }

            return;
        }
        if (
            'src' === $destinationTrimmed
            || str_starts_with($destinationTrimmed, 'src/')
            || 'config' === $destinationTrimmed
            || str_starts_with($destinationTrimmed, 'config/')
        ) {
            return;
        }

        throw new \LogicException(\sprintf('Recipe "%s": unsupported copy-files destination "%s" for direct loading.', $recipe, $destination));
    }
}
