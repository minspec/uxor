<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Resolves SSA variable/phi bindings for SanitizationProver.
 *
 * @phpstan-import-type VersionBindings from TwigAstContractAnalyzer
 */
final class SanitizationBindingProver
{
    /**
     * @param VersionBindings $versionBindings
     * @param array<string, true> $visitedKeys
     */
    public static function isVersionKeySafe(string $key, array $versionBindings, array $visitedKeys = []): bool
    {
        if (!isset($versionBindings[$key]) || isset($visitedKeys[$key])) {
            return false;
        }
        $visitedKeys[$key] = true;
        $binding = $versionBindings[$key];
        if ('expr' === $binding['kind']) {
            return SanitizationProver::isSameOriginSanitized($binding['expr'], $binding['versions'], $versionBindings, $visitedKeys);
        }

        return 'phi' === $binding['kind'] && self::phiKeysAreSafe($binding['keys'], $versionBindings, $visitedKeys);
    }

    /**
     * @param list<string> $keys
     * @param VersionBindings $versionBindings
     * @param array<string, true> $visitedKeys
     */
    private static function phiKeysAreSafe(array $keys, array $versionBindings, array $visitedKeys): bool
    {
        $hasSafe = false;
        foreach ($keys as $branchKey) {
            if (self::isVersionKeySafe($branchKey, $versionBindings, $visitedKeys)) {
                $hasSafe = true;
            } elseif (!NullExpressionProver::isVersionKeyNullConstant($branchKey, $versionBindings, $visitedKeys)) {
                return false;
            }
        }

        return $hasSafe;
    }
}
