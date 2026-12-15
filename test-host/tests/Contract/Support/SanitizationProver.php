<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Expression\Binary\ElvisBinary;
use Twig\Node\Expression\Binary\NullCoalesceBinary;
use Twig\Node\Expression\ConditionalExpression;
use Twig\Node\Expression\FilterExpression;
use Twig\Node\Expression\Ternary\ConditionalTernary;
use Twig\Node\Node;

/**
 * Verifies whether a Twig expression is sanitized by `|uxor_safe_url('same_origin', null)` across all non-null paths.
 *
 * @phpstan-import-type VersionMap from TwigAstContractAnalyzer
 * @phpstan-import-type VersionBindings from TwigAstContractAnalyzer
 */
final class SanitizationProver
{
    /**
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param array<string, true> $visitedKeys
     */
    public static function isSameOriginSanitized(Node $expr, array $versions, array $versionBindings, array $visitedKeys = []): bool
    {
        $expr = AstNodeHelper::unwrapAutoEscape($expr);
        if ($expr instanceof FilterExpression && 'uxor_safe_url' === AstNodeHelper::filterName($expr)) {
            return SafeUrlArgumentsChecker::hasSameOriginNullArguments($expr->getNode('arguments'));
        }
        $branches = self::extractTwoWayBranches($expr);
        if (null !== $branches) {
            return self::pairIsSafeOrNull($branches[0], $branches[1], $versions, $versionBindings, $visitedKeys);
        }
        $varName = AstNodeHelper::variableName($expr);

        return null !== $varName
            && SanitizationBindingProver::isVersionKeySafe(BindingTracker::varKey($varName, $versions), $versionBindings, $visitedKeys);
    }

    /** @return array{Node, Node}|null */
    private static function extractTwoWayBranches(Node $expr): ?array
    {
        if ($expr instanceof ConditionalTernary || $expr instanceof ElvisBinary || $expr instanceof NullCoalesceBinary) {
            return [$expr->getNode('left'), $expr->getNode('right')];
        }
        if ($expr instanceof ConditionalExpression) {
            return [$expr->hasNode('expr2') ? $expr->getNode('expr2') : $expr->getNode('expr1'), $expr->getNode('expr3')];
        }

        return null;
    }

    /**
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param array<string, true> $visitedKeys
     */
    private static function pairIsSafeOrNull(Node $left, Node $right, array $versions, array $versionBindings, array $visitedKeys): bool
    {
        $leftSafe = self::isSameOriginSanitized($left, $versions, $versionBindings, $visitedKeys);
        $rightSafe = self::isSameOriginSanitized($right, $versions, $versionBindings, $visitedKeys);
        $leftNull = NullExpressionProver::isNullExpression($left, $versions, $versionBindings, $visitedKeys);
        $rightNull = NullExpressionProver::isNullExpression($right, $versions, $versionBindings, $visitedKeys);

        return ($leftSafe || $rightSafe) && ($leftSafe || $leftNull) && ($rightSafe || $rightNull);
    }
}
