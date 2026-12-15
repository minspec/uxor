<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Expression\Binary\AndBinary;
use Twig\Node\Expression\Binary\OrBinary;
use Twig\Node\Expression\Test\TrueTest;
use Twig\Node\Expression\Unary\NotUnary;
use Twig\Node\Node;

/**
 * Propositional non-null guard prover over Twig boolean connectives, negations and SSA variable bindings.
 *
 * @phpstan-import-type VersionMap from TwigAstContractAnalyzer
 * @phpstan-import-type VersionBindings from TwigAstContractAnalyzer
 * @phpstan-import-type Assumption from TwigAstContractAnalyzer
 */
final class NonNullGuardProver
{
    /**
     * @param list<Assumption> $assumptions
     * @param VersionBindings $versionBindings
     */
    public static function isVariableGuarded(string $targetCanonicalKey, array $assumptions, array $versionBindings): bool
    {
        $target = new TargetIdentity($targetCanonicalKey, null);

        return array_any(
            $assumptions,
            static fn (array $a): bool => self::proves($a['expr'], $a['truthy'], new GuardQuery($a['versions'], $target, $versionBindings)),
        );
    }

    /**
     * @param VersionMap $targetVersions
     * @param list<Assumption> $assumptions
     * @param VersionBindings $versionBindings
     */
    public static function isExpressionGuarded(Node $targetExpr, array $targetVersions, array $assumptions, array $versionBindings): bool
    {
        $target = new TargetIdentity(null, TargetIdentity::expressionSignature($targetExpr, $targetVersions, $versionBindings));

        return array_any(
            $assumptions,
            static fn (array $a): bool => self::proves($a['expr'], $a['truthy'], new GuardQuery($a['versions'], $target, $versionBindings)),
        );
    }

    public static function proves(Node $expr, bool $assumedTruthy, GuardQuery $query): bool
    {
        $expr = AstNodeHelper::unwrapAutoEscape($expr);
        if ($expr instanceof TrueTest) {
            return self::proves($expr->getNode('node'), $assumedTruthy, $query);
        }
        if ($expr instanceof AndBinary || $expr instanceof OrBinary) {
            return self::provesConnective($expr, $assumedTruthy, $query);
        }
        if ($expr instanceof NotUnary) {
            return self::proves($expr->getNode('node'), !$assumedTruthy, $query);
        }
        $compared = ComparisonGuardProver::proves($expr, $assumedTruthy, $query);
        if (null !== $compared) {
            return $compared;
        }
        if ($query->target->matches($expr, $query->exprVersions, $query->versionBindings)) {
            return $assumedTruthy;
        }

        return self::provesViaBinding($expr, $assumedTruthy, $query);
    }

    private static function provesConnective(AndBinary|OrBinary $expr, bool $assumedTruthy, GuardQuery $query): bool
    {
        $left = $expr->getNode('left');
        $right = $expr->getNode('right');
        $eitherSuffices = ($expr instanceof AndBinary) === $assumedTruthy;

        return $eitherSuffices
            ? (self::proves($left, $assumedTruthy, $query) || self::proves($right, $assumedTruthy, $query))
            : (self::proves($left, $assumedTruthy, $query) && self::proves($right, $assumedTruthy, $query));
    }

    private static function provesViaBinding(Node $expr, bool $assumedTruthy, GuardQuery $query): bool
    {
        $name = AstNodeHelper::variableName($expr);
        if (null === $name) {
            return false;
        }
        $key = BindingTracker::varKey($name, $query->exprVersions);
        if (!isset($query->versionBindings[$key]) || isset($query->visitedKeys[$key])) {
            return false;
        }
        $binding = $query->versionBindings[$key];

        return 'expr' === $binding['kind']
            && self::proves($binding['expr'], $assumedTruthy, $query->withVisited($key, $binding['versions']));
    }
}
