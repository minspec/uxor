<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Twig\Node\Expression\Filter\EscapeFilter;
use Twig\Node\Expression\FilterExpression;
use Twig\Node\Expression\FunctionExpression;

/**
 * Records Twig function calls and non-autoescape filter usages into a DependencyAccumulator.
 */
final class DependencyExprRecorder
{
    public static function recordFunction(FunctionExpression $node, DependencyAccumulator $acc): void
    {
        $fnName = (string) $node->getAttribute('name');
        $acc->functions[$fnName] = true;
        $args = $node->getNode('arguments');
        if ('include' === $fnName && $args->hasNode('0')) {
            $ignoreMissing = AstLiteralHelper::isIncludeFunctionIgnoreMissing($args);
            foreach (AstLiteralHelper::extractStringLiterals($args->getNode('0')) as $lit) {
                $acc->addInclude($lit, $ignoreMissing);
            }
        }
    }

    public static function recordFilter(FilterExpression $node, DependencyAccumulator $acc): void
    {
        $isAutoEscape = $node instanceof EscapeFilter
            && $node->hasAttribute('template_escaper')
            && (bool) $node->getAttribute('template_escaper');
        if (!$isAutoEscape) {
            $filterName = AstNodeHelper::filterName($node);
            if ('' !== $filterName) {
                $acc->filters[$filterName] = true;
            }
        }
    }
}
