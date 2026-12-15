<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Twig\Node\Expression\BlockReferenceExpression;
use Twig\Node\Expression\ConstantExpression;
use Twig\Node\Expression\FunctionExpression;
use Twig\Node\Node;

/**
 * Collects local block names invoked via `block('literal_name')` without a template argument.
 */
final class LocalBlockCallFinder
{
    /** @return list<string> */
    public static function collectNames(Node $node): array
    {
        /** @var array<string, true> $names */
        $names = [];
        self::gather($node, $names);

        return array_keys($names);
    }

    /** @param array<string, true> $names */
    private static function gather(Node $node, array &$names): void
    {
        $blockName = self::extractLocalBlockName($node);
        if (null !== $blockName) {
            $names[$blockName] = true;
        }
        foreach ($node as $child) {
            self::gather($child, $names);
        }
    }

    private static function extractLocalBlockName(Node $node): ?string
    {
        if ($node instanceof BlockReferenceExpression) {
            if ($node->hasNode('template') || !$node->hasNode('name')) {
                return null;
            }
            $nameArg = $node->getNode('name');
            $value = $nameArg instanceof ConstantExpression ? $nameArg->getAttribute('value') : null;

            return \is_string($value) ? $value : null;
        }
        if ($node instanceof FunctionExpression && 'block' === (string) $node->getAttribute('name')) {
            $args = $node->getNode('arguments');
            if ($args->hasNode('1') || $args->hasNode('template')) {
                return null;
            }
            $nameArg = AstNodeHelper::namedOrPositionalArg($args, '0', 'name');
            $value = $nameArg instanceof ConstantExpression ? $nameArg->getAttribute('value') : null;

            return \is_string($value) ? $value : null;
        }

        return null;
    }
}
