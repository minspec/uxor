<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use PHPUnit\Framework\Assert;

/**
 * Validates and normalizes relative `copy-files` paths declared in recipe manifests.
 */
final class ManifestPathNormalizer
{
    public static function normalize(string $rawPath, string $manifestPath): string
    {
        $normalized = str_replace('\\', '/', $rawPath);
        Assert::assertNotSame('', $normalized, \sprintf('%s contains an empty copy-files path.', $manifestPath));
        Assert::assertFalse(str_contains($normalized, "\0"), \sprintf('%s contains a NUL byte in copy-files path.', $manifestPath));
        Assert::assertFalse(str_starts_with($normalized, '/'), \sprintf('%s copy-files path "%s" must be relative.', $manifestPath, $rawPath));
        Assert::assertSame(0, preg_match('/^[a-zA-Z]:\//', $normalized), \sprintf('%s copy-files path "%s" must be relative.', $manifestPath, $rawPath));

        $trimmed = trim($normalized, '/');
        if ('' === $trimmed || '.' === $trimmed) {
            return '';
        }

        $segments = [];
        foreach (explode('/', $trimmed) as $segment) {
            if ('' === $segment || '.' === $segment) {
                continue;
            }
            Assert::assertNotSame('..', $segment, \sprintf('%s copy-files path "%s" must not escape the directory.', $manifestPath, $rawPath));
            $segments[] = $segment;
        }

        return implode('/', $segments);
    }
}
