<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use PHPUnit\Framework\Assert;

/**
 * Recursively collects installable `.twig` files from a manifest `copy-files` directory source.
 */
final class ManifestDirectoryScanner
{
    /**
     * @param array<string, string> $templates
     */
    public static function scan(string $sourceAbs, string $recipeDir, string $recipeName, string $destRel, array &$templates): void
    {
        $iterator = new \RecursiveIteratorIterator(
            new \RecursiveCallbackFilterIterator(
                new \RecursiveDirectoryIterator($sourceAbs, \FilesystemIterator::SKIP_DOTS),
                static fn (mixed $file): bool => $file instanceof \SplFileInfo && !str_starts_with($file->getFilename(), '.'),
            ),
        );
        foreach ($iterator as $file) {
            if (!$file instanceof \SplFileInfo || !$file->isFile()) {
                continue;
            }
            $absPath = str_replace('\\', '/', $file->getPathname());
            $subRel = ltrim(substr($absPath, \strlen($sourceAbs)), '/');
            $installedDest = '' === $destRel ? $subRel : $destRel.'/'.$subRel;
            if (str_starts_with($installedDest, 'templates/') && str_ends_with(strtolower($installedDest), '.twig')) {
                self::recordFile($absPath, $recipeDir, $recipeName, $templates);
            }
        }
    }

    /**
     * @param array<string, string> $templates
     */
    public static function recordFile(string $absPath, string $recipeDir, string $recipeName, array &$templates): void
    {
        $relPath = $recipeName.'/'.ltrim(substr($absPath, \strlen($recipeDir)), '/');
        $content = file_get_contents($absPath);
        Assert::assertIsString($content);
        $templates[$relPath] = $content;
    }
}
