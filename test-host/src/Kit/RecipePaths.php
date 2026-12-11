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
    /** @var list<string> Directories that the retired copy-sync script used to populate under test-host/. */
    private const LEGACY_COPIED_DIRS = [
        'templates/form',
        'templates/layouts',
        'src/UXor',
        'assets/lib',
    ];

    /** @var list<string> Files that the retired copy-sync script used to write under test-host/. */
    private const LEGACY_COPIED_FILES = [
        'config/uxor_oauth.example.yaml',
    ];

    /**
     * Exact native test-host files allowed under directories that the retired copy-sync script used to populate or
     * share with recipes. Any other regular file or any symlink under these directories is rejected as a stale copied
     * artifact.
     *
     * @var array<string, list<string>>
     */
    private const NATIVE_SHARED_FILES = [
        'templates/components' => [
            '.gitkeep',
        ],
        'assets/controllers' => [
            'csrf_protection_controller.js',
            'dropzone_echo_controller.js',
        ],
        'assets/styles' => [
            'toolkit-fixtures.css',
            'xor.css',
        ],
        'assets/images' => [
            'xor/logo.jpg',
        ],
    ];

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

        /** @var array<string, null> $twigPaths */
        $twigPaths = [];
        /** @var array<string, string> $assetPaths */
        $assetPaths = [];
        /** @var list<string> $controllerPaths */
        $controllerPaths = [$escapeParameters ? '%kernel.project_dir%/assets/controllers' : $resolvedProject.'/assets/controllers'];
        /** @var list<string> $staleCopies */
        $staleCopies = [];

        foreach (self::LEGACY_COPIED_DIRS as $relDir) {
            $absDir = $resolvedProject.'/'.$relDir;
            if (is_link($absDir) || is_dir($absDir)) {
                $staleCopies[] = $relDir.'/';
            }
        }
        foreach (self::LEGACY_COPIED_FILES as $relFile) {
            $absFile = $resolvedProject.'/'.$relFile;
            if (is_link($absFile) || is_file($absFile)) {
                $staleCopies[] = $relFile;
            }
        }
        foreach (self::NATIVE_SHARED_FILES as $relDir => $allowedFiles) {
            $absDir = $resolvedProject.'/'.$relDir;
            if (is_link($absDir)) {
                $staleCopies[] = $relDir.'/';
                continue;
            }
            if (!is_dir($absDir)) {
                continue;
            }
            foreach (self::listProjectFilesAndSymlinks($absDir) as $relFile => $isLink) {
                if ($isLink || !\in_array($relFile, $allowedFiles, true)) {
                    $staleCopies[] = $relDir.'/'.$relFile;
                }
            }
        }

        $format = static fn (string $path): string => $escapeParameters ? str_replace('%', '%%', $path) : $path;

        foreach ($manifests as $manifestPath) {
            $recipeDir = \dirname($manifestPath);
            $recipe = basename($recipeDir);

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

            foreach ($copyFiles as $source => $destination) {
                if (!\is_string($source) || !\is_string($destination)) {
                    throw new \LogicException(\sprintf('Recipe "%s": copy-files entries must map string paths.', $recipe));
                }

                self::assertSafeRelativePath($recipe, $source);
                self::assertSafeRelativePath($recipe, $destination);

                $sourceTrimmed = trim($source, '/');
                $destinationTrimmed = trim($destination, '/');
                self::assertSafeSourceDir($recipe, $source, $recipeDir, $sourceTrimmed);
                $sourceDir = $recipeDir.'/'.$sourceTrimmed;

                foreach (self::collectSourceFiles($recipe, $sourceTrimmed, $sourceDir) as $relFile) {
                    $destRel = $destinationTrimmed.'/'.$relFile;
                    $destPath = $resolvedProject.'/'.$destRel;
                    if (is_link($destPath) || is_file($destPath)) {
                        $staleCopies[] = $destRel;
                    }
                }

                if ('templates' === $destinationTrimmed) {
                    $twigPaths[$format($sourceDir)] = null;
                    continue;
                }

                if ('assets' === $destinationTrimmed || str_starts_with($destinationTrimmed, 'assets/')) {
                    $namespace = 'assets' === $destinationTrimmed ? '' : substr($destinationTrimmed, \strlen('assets/'));
                    $assetPaths[$format($sourceDir)] = $namespace;

                    if ('' === $namespace && is_dir($sourceDir.'/controllers')) {
                        $controllerPaths[] = $format($sourceDir.'/controllers');
                    } elseif ('controllers' === $namespace) {
                        $controllerPaths[] = $format($sourceDir);
                    }
                    continue;
                }

                if (
                    'src' === $destinationTrimmed
                    || str_starts_with($destinationTrimmed, 'src/')
                    || 'config' === $destinationTrimmed
                    || str_starts_with($destinationTrimmed, 'config/')
                ) {
                    continue;
                }

                throw new \LogicException(\sprintf('Recipe "%s": unsupported copy-files destination "%s" for direct loading.', $recipe, $destination));
            }
        }

        if ([] !== $staleCopies) {
            $staleCopies = array_values(array_unique($staleCopies));
            sort($staleCopies, \SORT_STRING);
            $preview = implode(', ', \array_slice($staleCopies, 0, 5));
            $more = \count($staleCopies) > 5 ? \sprintf(' (+%d more)', \count($staleCopies) - 5) : '';

            throw new \LogicException(\sprintf(
                'Stale copied recipe files found under test-host/: %s%s. Recipes are now loaded directly from the kit root; remove leftover copies from test-host/ so they cannot shadow recipe sources.',
                $preview,
                $more,
            ));
        }

        return [
            'manifestFiles' => $manifests,
            'twigPaths' => $twigPaths,
            'assetPaths' => $assetPaths,
            'controllerPaths' => $controllerPaths,
        ];
    }

    private static function assertSafeRelativePath(string $recipe, string $path): void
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

    private static function assertSafeSourceDir(string $recipe, string $source, string $recipeDir, string $sourceTrimmed): void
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

    /**
     * Walks a mapped recipe source directory without following symlinks and rejects any hidden dot-entry or symlink so
     * direct loading exposes the exact same file set that `ux:install` copies.
     *
     * @return list<string>
     */
    private static function collectSourceFiles(string $recipe, string $sourceLabel, string $sourceDir): array
    {
        $files = [];
        /** @var list<array{0: string, 1: string}> $stack */
        $stack = [['', $sourceDir]];

        while (null !== $frame = array_pop($stack)) {
            [$relPrefix, $dir] = $frame;
            $entries = scandir($dir);
            if (false === $entries) {
                throw new \LogicException(\sprintf('Recipe "%s": unable to scan copy-files source "%s".', $recipe, $sourceLabel));
            }

            foreach ($entries as $entry) {
                if ('.' === $entry || '..' === $entry) {
                    continue;
                }

                $rel = '' === $relPrefix ? $entry : $relPrefix.'/'.$entry;
                $full = $dir.'/'.$entry;

                if (str_starts_with($entry, '.')) {
                    throw new \LogicException(\sprintf(
                        'Recipe "%s": hidden entry "%s/%s" is not allowed inside a mapped copy-files source directory.',
                        $recipe,
                        $sourceLabel,
                        $rel,
                    ));
                }

                if (is_link($full)) {
                    throw new \LogicException(\sprintf(
                        'Recipe "%s": symlink "%s/%s" is not allowed inside a mapped copy-files source directory.',
                        $recipe,
                        $sourceLabel,
                        $rel,
                    ));
                }

                if (is_dir($full)) {
                    $stack[] = [$rel, $full];
                } elseif (is_file($full)) {
                    $files[] = $rel;
                } else {
                    throw new \LogicException(\sprintf(
                        'Recipe "%s": unsupported filesystem entry "%s/%s" inside a mapped copy-files source directory.',
                        $recipe,
                        $sourceLabel,
                        $rel,
                    ));
                }
            }
        }

        sort($files, \SORT_STRING);

        return $files;
    }

    /**
     * Lists regular files and symlinks under a test-host directory without following symlinks,
     * mapping relative path => whether the entry is a symlink.
     *
     * @return array<string, bool>
     */
    private static function listProjectFilesAndSymlinks(string $dir): array
    {
        /** @var array<string, bool> $results */
        $results = [];
        /** @var list<array{0: string, 1: string}> $stack */
        $stack = [['', $dir]];

        while (null !== $frame = array_pop($stack)) {
            [$relPrefix, $currentDir] = $frame;
            $entries = scandir($currentDir);
            if (false === $entries) {
                throw new \LogicException(\sprintf('Unable to scan test-host directory "%s".', $currentDir));
            }

            foreach ($entries as $entry) {
                if ('.' === $entry || '..' === $entry) {
                    continue;
                }

                $rel = '' === $relPrefix ? $entry : $relPrefix.'/'.$entry;
                $full = $currentDir.'/'.$entry;

                if (is_link($full)) {
                    $results[$rel] = true;
                } elseif (is_dir($full)) {
                    $stack[] = [$rel, $full];
                } elseif (is_file($full)) {
                    $results[$rel] = false;
                }
            }
        }

        ksort($results, \SORT_STRING);

        return $results;
    }
}
