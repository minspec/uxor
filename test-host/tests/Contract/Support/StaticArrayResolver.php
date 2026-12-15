<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Expression\ArrayExpression;
use Twig\Node\Node;

/**
 * Resolves Twig expressions and SSA bindings to static ArrayExpression definitions without spread operators.
 *
 * @phpstan-import-type VersionMap from TwigAstContractAnalyzer
 * @phpstan-import-type VersionBindings from TwigAstContractAnalyzer
 * @phpstan-type ResolvedStaticArray array{array: ArrayExpression, versions: VersionMap}
 */
final class StaticArrayResolver
{
    /**
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param array<string, true> $visitedKeys
     * @return list<ResolvedStaticArray>
     */
    public static function resolve(Node $node, array $versions, array $versionBindings, array $visitedKeys = []): array
    {
        $node = AstNodeHelper::unwrapAutoEscape($node);
        if ($node instanceof ArrayExpression) {
            return AstArrayHelper::containsSpread($node) ? [] : [['array' => $node, 'versions' => $versions]];
        }
        $varName = AstNodeHelper::variableName($node);

        return null === $varName
            ? []
            : self::resolveFromKey(BindingTracker::varKey($varName, $versions), $versionBindings, $visitedKeys);
    }

    /**
     * @param VersionBindings $versionBindings
     * @param array<string, true> $visitedKeys
     * @return list<ResolvedStaticArray>
     */
    private static function resolveFromKey(string $key, array $versionBindings, array $visitedKeys): array
    {
        if (!isset($versionBindings[$key]) || isset($visitedKeys[$key])) {
            return [];
        }
        $visitedKeys[$key] = true;
        $binding = $versionBindings[$key];
        if ('expr' === $binding['kind']) {
            return self::resolve($binding['expr'], $binding['versions'], $versionBindings, $visitedKeys);
        }
        if ('phi' !== $binding['kind'] || [] === $binding['keys']) {
            return [];
        }
        /** @var list<ResolvedStaticArray> $out */
        $out = [];
        foreach ($binding['keys'] as $branchKey) {
            $sub = self::resolveFromKey($branchKey, $versionBindings, $visitedKeys);
            if ([] === $sub) {
                return [];
            }
            array_push($out, ...$sub);
        }

        return $out;
    }
}
