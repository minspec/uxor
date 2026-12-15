<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Twig\Node\Node;

/**
 * Evaluates strict identity (`===`, `!==`, `is same as`) and PHP 8 loose equality (`==`, `!=`) guards.
 */
final class EqualityGuardProver
{
    public static function strictIdentity(Node $left, Node $right, bool $mustBeIdentical, GuardQuery $query): bool
    {
        $other = $query->target->otherSide($left, $right, $query->exprVersions, $query->versionBindings);
        if (null !== $other) {
            return $mustBeIdentical
                ? AstConstantClassifier::isStrictNonNullNonEmptyConstant($other)
                : AstConstantClassifier::isNullConstant($other);
        }
        if (!$mustBeIdentical) {
            return false;
        }
        $boolCheck = AstConstantClassifier::booleanConstantComparison($left, $right);

        return null !== $boolCheck && NonNullGuardProver::proves($boolCheck['expr'], $boolCheck['expected'], $query);
    }

    public static function looseEquality(Node $left, Node $right, bool $mustBeEqual, GuardQuery $query): bool
    {
        $other = $query->target->otherSide($left, $right, $query->exprVersions, $query->versionBindings);
        if (null !== $other) {
            return $mustBeEqual
                ? AstConstantClassifier::isLooseNonNullNonEmptyConstant($other)
                : AstConstantClassifier::isLooseFalsyNullEquivalentConstant($other);
        }
        $boolCheck = AstConstantClassifier::booleanConstantComparison($left, $right);
        if (null === $boolCheck) {
            return false;
        }
        $expected = $mustBeEqual ? $boolCheck['expected'] : !$boolCheck['expected'];

        return NonNullGuardProver::proves($boolCheck['expr'], $expected, $query);
    }
}
