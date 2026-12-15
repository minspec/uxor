<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Node;

/**
 * Determines whether a Twig expression or SSA version key statically evaluates to null.
 *
 * @phpstan-import-type VersionMap from TwigAstContractAnalyzer
 * @phpstan-import-type VersionBindings from TwigAstContractAnalyzer
 */
final class NullExpressionProver
{
    /**
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param array<string, true> $visitedKeys
     */
    public static function isNullExpression(Node $expr, array $versions, array $versionBindings, array $visitedKeys = []): bool
    {
        $expr = AstNodeHelper::unwrapAutoEscape($expr);
        if (AstConstantClassifier::isNullConstant($expr)) {
            return true;
        }
        $varName = AstNodeHelper::variableName($expr);

        return null !== $varName
            && self::isVersionKeyNullConstant(BindingTracker::varKey($varName, $versions), $versionBindings, $visitedKeys);
    }

    /**
     * @param VersionBindings $versionBindings
     * @param array<string, true> $visitedKeys
     */
    public static function isVersionKeyNullConstant(string $key, array $versionBindings, array $visitedKeys = []): bool
    {
        if (!isset($versionBindings[$key]) || isset($visitedKeys[$key])) {
            return false;
        }
        $visitedKeys[$key] = true;
        $binding = $versionBindings[$key];
        if ('expr' === $binding['kind']) {
            return self::isNullExpression($binding['expr'], $binding['versions'], $versionBindings, $visitedKeys);
        }

        return 'phi' === $binding['kind'] && [] !== $binding['keys'] && array_all(
            $binding['keys'],
            static fn (string $branchKey): bool => self::isVersionKeyNullConstant($branchKey, $versionBindings, $visitedKeys),
        );
    }
}
