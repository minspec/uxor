<?php

declare(strict_types=1);

namespace App\Kit;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/**
 * Walks a mapped recipe source directory without following symlinks and rejects hidden dot-entries or symlinks.
 */
#[Exclude]
final class RecipeSourceScanner
{
    /** @var list<string> */
    private array $files = [];

    /** @var list<array{0: string, 1: string}> */
    private array $stack = [];

    private function __construct(
        private readonly string $recipe,
        private readonly string $sourceLabel,
    ) {
    }

    /** @return list<string> */
    public static function collectSourceFiles(string $recipe, string $sourceLabel, string $sourceDir): array
    {
        $scanner = new self($recipe, $sourceLabel);
        $scanner->push('', $sourceDir);

        while (null !== $frame = array_pop($scanner->stack)) {
            [$relPrefix, $dir] = $frame;
            $entries = scandir($dir);
            if (false === $entries) {
                throw new \LogicException(\sprintf('Recipe "%s": unable to scan copy-files source "%s".', $recipe, $sourceLabel));
            }
            foreach ($entries as $entry) {
                if ('.' !== $entry && '..' !== $entry) {
                    $scanner->classifyEntry('' === $relPrefix ? $entry : $relPrefix.'/'.$entry, $dir.'/'.$entry);
                }
            }
        }

        sort($scanner->files, \SORT_STRING);

        return $scanner->files;
    }

    private function push(string $relPrefix, string $dir): void
    {
        $this->stack[] = [$relPrefix, $dir];
    }

    private function classifyEntry(string $rel, string $full): void
    {
        $entry = basename($rel);
        if (str_starts_with($entry, '.')) {
            throw new \LogicException(\sprintf('Recipe "%s": hidden entry "%s/%s" is not allowed inside a mapped copy-files source directory.', $this->recipe, $this->sourceLabel, $rel));
        }
        if (is_link($full)) {
            throw new \LogicException(\sprintf('Recipe "%s": symlink "%s/%s" is not allowed inside a mapped copy-files source directory.', $this->recipe, $this->sourceLabel, $rel));
        }
        if (is_dir($full)) {
            $this->stack[] = [$rel, $full];

            return;
        }
        if (is_file($full)) {
            $this->files[] = $rel;

            return;
        }

        throw new \LogicException(\sprintf('Recipe "%s": unsupported filesystem entry "%s/%s" inside a mapped copy-files source directory.', $this->recipe, $this->sourceLabel, $rel));
    }
}
