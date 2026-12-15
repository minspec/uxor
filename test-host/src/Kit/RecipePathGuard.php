<?php

declare(strict_types=1);

namespace App\Kit;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/**
 * Validates recipe manifest `copy-files` relative paths and source directory segments against traversal and symlinks.
 */
#[Exclude]
final class RecipePathGuard
{
    public static function assertSafeRelativePath(string $recipe, string $path): void
    {
        if (
            '' === $path
            || '/' === $path[0]
            || 1 === preg_match('#^[a-zA-Z]:[\\\\/]#', $path)
            || \in_array('..', preg_split('#[\\\\/]+#', $path) ?: [], true)
        ) {
            throw new \LogicException(\sprintf('Recipe "%s": copy-files path "%s" must be relative and must not contain "..".', $recipe, $path));
        }
    }

    public static function assertSafeSourceDir(string $recipe, string $source, string $recipeDir, string $sourceTrimmed): void
    {
        if ('' === $sourceTrimmed) {
            throw new \LogicException(\sprintf('Recipe "%s": copy-files source "%s" must not be empty.', $recipe, $source));
        }

        $cursor = $recipeDir;
        foreach (explode('/', str_replace('\\', '/', $sourceTrimmed)) as $segment) {
            if ('' === $segment || str_starts_with($segment, '.')) {
                throw new \LogicException(\sprintf('Recipe "%s": copy-files source "%s" must not contain hidden or empty path segments.', $recipe, $source));
            }
            $cursor .= '/'.$segment;
            if (is_link($cursor)) {
                throw new \LogicException(\sprintf('Recipe "%s": copy-files source "%s" must not traverse a symlink.', $recipe, $source));
            }
        }

        if (!is_dir($cursor)) {
            throw new \LogicException(\sprintf('Recipe "%s": copy-files source "%s" is not a directory.', $recipe, $source));
        }
    }
}
