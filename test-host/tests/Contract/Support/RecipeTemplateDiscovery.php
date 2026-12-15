<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use PHPUnit\Framework\Assert;

/**
 * Discovers installable and physical recipe `.twig` templates across a kit root.
 */
final class RecipeTemplateDiscovery
{
    /**
     * @return array<string, string> Map of kit-relative source path -> template source
     */
    public static function fromManifests(string $root): array
    {
        $normalizedRoot = rtrim(str_replace('\\', '/', $root), '/');
        $manifests = glob($normalizedRoot.'/*/manifest.json');
        Assert::assertIsArray($manifests);
        sort($manifests);

        /** @var array<string, string> $templates */
        $templates = [];
        foreach ($manifests as $manifestPath) {
            ManifestCopyFilesScanner::scanManifest($manifestPath, $templates);
        }
        ksort($templates);

        return $templates;
    }

    /**
     * @return array<string, string> Map of kit-relative path -> template source for physical recipe templates
     */
    public static function physicalTemplates(string $root): array
    {
        $normalizedRoot = rtrim(str_replace('\\', '/', $root), '/');
        $manifests = glob($normalizedRoot.'/*/manifest.json');
        Assert::assertIsArray($manifests);
        sort($manifests);

        /** @var array<string, string> $templates */
        $templates = [];
        foreach ($manifests as $manifestPath) {
            self::scanPhysicalDir(\dirname($manifestPath).'/templates', $normalizedRoot, $templates);
        }
        ksort($templates);

        return $templates;
    }

    public static function removeDirectory(string $dir): void
    {
        if (!is_dir($dir)) {
            return;
        }
        $iterator = new \RecursiveIteratorIterator(
            new \RecursiveDirectoryIterator($dir, \FilesystemIterator::SKIP_DOTS),
            \RecursiveIteratorIterator::CHILD_FIRST,
        );
        foreach ($iterator as $entry) {
            if ($entry instanceof \SplFileInfo) {
                $entry->isDir() ? rmdir($entry->getPathname()) : unlink($entry->getPathname());
            }
        }
        rmdir($dir);
    }

    /**
     * @param array<string, string> $templates
     */
    private static function scanPhysicalDir(string $templatesDir, string $normalizedRoot, array &$templates): void
    {
        if (!is_dir($templatesDir)) {
            return;
        }
        $iterator = new \RecursiveIteratorIterator(
            new \RecursiveCallbackFilterIterator(
                new \RecursiveDirectoryIterator($templatesDir, \FilesystemIterator::SKIP_DOTS),
                static fn (mixed $file): bool => $file instanceof \SplFileInfo && !str_starts_with($file->getFilename(), '.'),
            ),
        );
        foreach ($iterator as $file) {
            if (!$file instanceof \SplFileInfo || !$file->isFile() || !str_ends_with(strtolower($file->getFilename()), '.twig')) {
                continue;
            }
            $absPath = str_replace('\\', '/', $file->getPathname());
            $relPath = ltrim(substr($absPath, \strlen($normalizedRoot)), '/');
            $content = file_get_contents($absPath);
            Assert::assertIsString($content);
            $templates[$relPath] = $content;
        }
    }
}
