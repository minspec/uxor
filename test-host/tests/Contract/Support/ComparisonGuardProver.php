<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Twig\Node\Expression\Binary\EqualBinary;
use Twig\Node\Expression\Binary\NotEqualBinary;
use Twig\Node\Expression\Binary\NotSameAsBinary;
use Twig\Node\Expression\Binary\SameAsBinary;
use Twig\Node\Expression\Test\NullTest;
use Twig\Node\Expression\Test\SameasTest;
use Twig\Node\Expression\TestExpression;
use Twig\Node\Node;

/**
 * Evaluates Twig null/empty tests and strict/loose equality comparisons for NonNullGuardProver.
 */
final class ComparisonGuardProver
{
    public static function proves(Node $expr, bool $assumedTruthy, GuardQuery $query): ?bool
    {
        if ($expr instanceof NullTest || ($expr instanceof TestExpression && 'empty' === (string) $expr->getAttribute('name'))) {
            return !$assumedTruthy && $query->target->matches($expr->getNode('node'), $query->exprVersions, $query->versionBindings);
        }
        if ($expr instanceof SameasTest) {
            return self::provesSameasTest($expr, $assumedTruthy, $query);
        }
        if ($expr instanceof SameAsBinary || $expr instanceof NotSameAsBinary) {
            $identical = ($expr instanceof SameAsBinary) === $assumedTruthy;

            return EqualityGuardProver::strictIdentity($expr->getNode('left'), $expr->getNode('right'), $identical, $query);
        }
        if ($expr instanceof EqualBinary || $expr instanceof NotEqualBinary) {
            $equal = ($expr instanceof EqualBinary) === $assumedTruthy;

            return EqualityGuardProver::looseEquality($expr->getNode('left'), $expr->getNode('right'), $equal, $query);
        }

        return null;
    }

    private static function provesSameasTest(SameasTest $expr, bool $assumedTruthy, GuardQuery $query): bool
    {
        foreach ($expr->getNode('arguments') as $candidate) {
            return EqualityGuardProver::strictIdentity($expr->getNode('node'), $candidate, $assumedTruthy, $query);
        }

        return false;
    }
}
