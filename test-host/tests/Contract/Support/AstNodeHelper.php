<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Twig\Node\Expression\Filter\EscapeFilter;
use Twig\Node\Expression\FilterExpression;
use Twig\Node\Expression\NameExpression;
use Twig\Node\Expression\Variable\ContextVariable;
use Twig\Node\Node;

/**
 * Unwraps autoescape filters and extracts filter and variable names from Twig AST nodes.
 */
final class AstNodeHelper
{
    public static function unwrapAutoEscape(Node $expr): Node
    {
        while ($expr instanceof EscapeFilter) {
            $expr = $expr->getNode('node');
        }

        return $expr;
    }

    public static function filterName(FilterExpression $node): string
    {
        if ($node->hasAttribute('name')) {
            return (string) $node->getAttribute('name');
        }
        if ($node->hasNode('filter') && $node->getNode('filter')->hasAttribute('value')) {
            return (string) $node->getNode('filter')->getAttribute('value');
        }

        return '';
    }

    public static function variableName(Node $node): ?string
    {
        $node = self::unwrapAutoEscape($node);
        if ($node instanceof ContextVariable || $node instanceof NameExpression) {
            return (string) $node->getAttribute('name');
        }

        return null;
    }

    public static function namedOrPositionalArg(Node $args, string $pos, string $name): ?Node
    {
        if ($args->hasNode($pos)) {
            return $args->getNode($pos);
        }

        return $args->hasNode($name) ? $args->getNode($name) : null;
    }
}
