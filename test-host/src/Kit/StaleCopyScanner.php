<?php

declare(strict_types=1);

namespace App\Kit;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/**
 * Detects leftover files or symlinks under `test-host/` that could shadow directly loaded recipe sources.
 */
#[Exclude]
final class StaleCopyScanner
{
    /** @var list<string> Directories that the retired copy-sync script used to populate under test-host/. */
    private const array LEGACY_COPIED_DIRS = [
        'templates/form',
        'templates/layouts',
        'src/UXor',
        'assets/lib',
    ];

    /** @var list<string> Files that the retired copy-sync script used to write under test-host/. */
    private const array LEGACY_COPIED_FILES = [
        'config/uxor_oauth.example.yaml',
    ];

    /** @var array<string, list<string>> Exact native test-host files allowed under shared directories. */
    private const array NATIVE_SHARED_FILES = [
        'templates/components' => ['.gitkeep'],
        'assets/controllers' => ['csrf_protection_controller.js', 'dropzone_echo_controller.js'],
        'assets/styles' => ['toolkit-fixtures.css', 'xor.css'],
        'assets/images' => ['xor/logo.jpg'],
    ];

    /** @return list<string> */
    public static function scanProject(string $resolvedProject): array
    {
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
            self::scanSharedDirectory($resolvedProject, $relDir, $allowedFiles, $staleCopies);
        }

        return $staleCopies;
    }

    /** @param list<string> $staleCopies */
    public static function assertNone(array $staleCopies): void
    {
        if ([] === $staleCopies) {
            return;
        }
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

    /**
     * @param list<string> $allowedFiles
     * @param list<string> $staleCopies
     */
    private static function scanSharedDirectory(string $resolvedProject, string $relDir, array $allowedFiles, array &$staleCopies): void
    {
        $absDir = $resolvedProject.'/'.$relDir;
        if (is_link($absDir)) {
            $staleCopies[] = $relDir.'/';

            return;
        }
        if (!is_dir($absDir)) {
            return;
        }
        foreach (ProjectTreeScanner::listFilesAndSymlinks($absDir) as $relFile => $isLink) {
            if ($isLink || !\in_array($relFile, $allowedFiles, true)) {
                $staleCopies[] = $relDir.'/'.$relFile;
            }
        }
    }
}
