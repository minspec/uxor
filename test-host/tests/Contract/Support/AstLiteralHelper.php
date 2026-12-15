<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Twig\Node\Expression\ArrayExpression;
use Twig\Node\Expression\ConstantExpression;
use Twig\Node\Expression\FunctionExpression;
use Twig\Node\Node;

/**
 * Classifies literal Twig constant, path() and include() argument nodes.
 */
final class AstLiteralHelper
{
    public static function isLiteralPathCall(Node $expr): bool
    {
        $expr = AstNodeHelper::unwrapAutoEscape($expr);
        if (!$expr instanceof FunctionExpression || 'path' !== (string) $expr->getAttribute('name')) {
            return false;
        }
        foreach ($expr->getNode('arguments') as $firstArg) {
            $value = $firstArg instanceof ConstantExpression ? $firstArg->getAttribute('value') : null;

            return \is_string($value) && '' !== trim($value);
        }

        return false;
    }

    /** @return list<string> */
    public static function extractStringLiterals(Node $node): array
    {
        $node = AstNodeHelper::unwrapAutoEscape($node);
        $single = $node instanceof ConstantExpression ? $node->getAttribute('value') : null;
        if (\is_string($single)) {
            return [$single];
        }
        if (!$node instanceof ArrayExpression) {
            return [];
        }
        $out = [];
        foreach (AstArrayHelper::keyValuePairs($node) as $pair) {
            $val = $pair['value'];
            $item = $val instanceof ConstantExpression ? $val->getAttribute('value') : null;
            if (\is_string($item)) {
                $out[] = $item;
            }
        }

        return $out;
    }

    public static function isIncludeFunctionIgnoreMissing(Node $arguments): bool
    {
        $flagNode = $arguments->hasNode('ignore_missing')
            ? $arguments->getNode('ignore_missing')
            : ($arguments->hasNode('3') ? $arguments->getNode('3') : null);

        return $flagNode instanceof ConstantExpression && true === $flagNode->getAttribute('value');
    }
}
