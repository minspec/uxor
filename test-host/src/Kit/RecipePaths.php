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
     * @return array{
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
            if (is_dir($resolvedProject.'/'.$relDir)) {
                $staleCopies[] = $relDir.'/';
            }
        }
        foreach (self::LEGACY_COPIED_FILES as $relFile) {
            if (is_file($resolvedProject.'/'.$relFile)) {
                $staleCopies[] = $relFile;
            }
        }
        $componentsDir = $resolvedProject.'/templates/components';
        if (is_dir($componentsDir)) {
            foreach (self::listNonDotFiles($componentsDir) as $relFile) {
                $staleCopies[] = 'templates/components/'.$relFile;
            }
        }

        $format = static fn (string $path): string => $escapeParameters ? str_replace('%', '%%', $path) : $path;

        foreach ($manifests as $manifestPath) {
            $recipeDir = \dirname($manifestPath);
            $recipe = basename($recipeDir);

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
                $sourceDir = $recipeDir.'/'.$sourceTrimmed;
                if (!is_dir($sourceDir)) {
                    throw new \LogicException(\sprintf('Recipe "%s": copy-files source "%s" is not a directory.', $recipe, $source));
                }

                foreach (self::listNonDotFiles($sourceDir) as $relFile) {
                    $destRel = $destinationTrimmed.'/'.$relFile;
                    if (is_file($resolvedProject.'/'.$destRel)) {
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

    /**
     * @return list<string>
     */
    private static function listNonDotFiles(string $dir): array
    {
        $files = [];
        $iterator = new \RecursiveIteratorIterator(
            new \RecursiveCallbackFilterIterator(
                new \RecursiveDirectoryIterator($dir, \FilesystemIterator::SKIP_DOTS),
                static fn (\SplFileInfo $file): bool => !str_starts_with($file->getFilename(), '.'),
            ),
        );
        /** @var \SplFileInfo $file */
        foreach ($iterator as $file) {
            if ($file->isFile()) {
                $files[] = str_replace('\\', '/', substr($file->getPathname(), \strlen($dir) + 1));
            }
        }
        sort($files, \SORT_STRING);

        return $files;
    }
}
