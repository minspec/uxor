<?php

declare(strict_types=1);

namespace App\Kit;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/**
 * Lists regular files and symlinks under a test-host directory without following symlinks.
 */
#[Exclude]
final class ProjectTreeScanner
{
    /** @return array<string, bool> relative path => whether the entry is a symlink */
    public static function listFilesAndSymlinks(string $dir): array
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
