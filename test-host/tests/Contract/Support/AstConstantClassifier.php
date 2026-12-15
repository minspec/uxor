<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Twig\Node\Expression\ConstantExpression;
use Twig\Node\Node;

/**
 * Classifies Twig ConstantExpression truthiness and strict/loose null equivalence.
 */
final class AstConstantClassifier
{
    /** @return array{expr: Node, expected: bool}|null */
    public static function booleanConstantComparison(Node $left, Node $right): ?array
    {
        $leftUnwrapped = AstNodeHelper::unwrapAutoEscape($left);
        $rightUnwrapped = AstNodeHelper::unwrapAutoEscape($right);

        $rightValue = $rightUnwrapped instanceof ConstantExpression ? $rightUnwrapped->getAttribute('value') : null;
        if (\is_bool($rightValue)) {
            return ['expr' => $leftUnwrapped, 'expected' => $rightValue];
        }
        $leftValue = $leftUnwrapped instanceof ConstantExpression ? $leftUnwrapped->getAttribute('value') : null;
        if (\is_bool($leftValue)) {
            return ['expr' => $rightUnwrapped, 'expected' => $leftValue];
        }

        return null;
    }

    public static function isNullConstant(Node $node): bool
    {
        $node = AstNodeHelper::unwrapAutoEscape($node);

        return $node instanceof ConstantExpression && null === $node->getAttribute('value');
    }

    public static function isStrictNonNullNonEmptyConstant(Node $node): bool
    {
        $node = AstNodeHelper::unwrapAutoEscape($node);
        if (!$node instanceof ConstantExpression) {
            return false;
        }
        $value = $node->getAttribute('value');

        return null !== $value && false !== $value && (!\is_string($value) || '' !== trim($value));
    }

    public static function isLooseFalsyNullEquivalentConstant(Node $node): bool
    {
        $node = AstNodeHelper::unwrapAutoEscape($node);
        if (!$node instanceof ConstantExpression) {
            return false;
        }
        $value = $node->getAttribute('value');

        return null === $value || '' === $value || false === $value;
    }

    public static function isLooseNonNullNonEmptyConstant(Node $node): bool
    {
        $node = AstNodeHelper::unwrapAutoEscape($node);
        if (!$node instanceof ConstantExpression) {
            return false;
        }
        $value = $node->getAttribute('value');

        return (bool) $value && (!\is_string($value) || '' !== trim($value));
    }
}
