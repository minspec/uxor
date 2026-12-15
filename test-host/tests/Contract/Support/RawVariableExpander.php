<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Expands SSA `expr` and `phi` variable keys feeding `|raw` output when they carry HTML text or failures.
 *
 * @phpstan-import-type RawExpansion from TwigAstContractAnalyzer
 */
final class RawVariableExpander
{
    /** @return RawExpansion|null */
    public static function expandVariableKey(string $key, RawExpansionContext $ctx): ?array
    {
        if (!isset($ctx->versionBindings[$key]) || isset($ctx->visitedKeys[$key])) {
            return null;
        }
        $binding = $ctx->versionBindings[$key];
        if ('expr' === $binding['kind']) {
            $expansion = RawExpressionExpander::expand($binding['expr'], $ctx->withVisited($key, $binding['versions']));

            return self::isInteresting($expansion) ? $expansion : null;
        }

        return 'phi' === $binding['kind'] ? self::expandPhi($key, $binding['keys'], $ctx) : null;
    }

    /**
     * @param list<string> $branchKeys
     * @return RawExpansion|null
     */
    private static function expandPhi(string $key, array $branchKeys, RawExpansionContext $ctx): ?array
    {
        $nextCtx = $ctx->withVisited($key, $ctx->versions);
        /** @var RawExpansion $combined */
        $combined = ['branches' => [], 'overflow' => false, 'unverifiableReasons' => []];
        $hasInteresting = false;
        foreach ($branchKeys as $branchKey) {
            $sub = self::expandVariableKey($branchKey, $nextCtx);
            if (null === $sub) {
                $combined = RawExpansionCombiner::merge($combined, RawExpansionFactory::singleBranch([], $ctx->assumptions));
                continue;
            }
            $hasInteresting = $hasInteresting || self::isInteresting($sub);
            $combined = RawExpansionCombiner::merge($combined, $sub);
        }

        return $hasInteresting ? $combined : null;
    }

    /** @param RawExpansion $expansion */
    private static function isInteresting(array $expansion): bool
    {
        return $expansion['overflow']
            || [] !== $expansion['unverifiableReasons']
            || RawExpansionFactory::containsText($expansion);
    }
}
