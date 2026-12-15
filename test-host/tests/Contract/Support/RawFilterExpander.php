<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Expression\FilterExpression;

/**
 * Dispatches Twig filters feeding `|raw` output, failing closed on unverifiable filters.
 *
 * @phpstan-import-type RawExpansion from TwigAstContractAnalyzer
 */
final class RawFilterExpander
{
    private const PASSTHROUGH_FILTERS = ['raw', 'trim', 'lower', 'upper', 'nl2br', 'spaceless'];

    /** @return RawExpansion */
    public static function expand(FilterExpression $expr, RawExpansionContext $ctx): array
    {
        $name = AstNodeHelper::filterName($expr);
        if ('e' === $name || 'escape' === $name) {
            return RawExpansionFactory::expr(AstNodeHelper::unwrapAutoEscape($expr->getNode('node')), $ctx->versions, $ctx->assumptions);
        }
        if ('uxor_safe_url' === $name) {
            return RawExpansionFactory::expr($expr, $ctx->versions, $ctx->assumptions);
        }
        if ('default' === $name) {
            return self::expandDefault($expr, $ctx);
        }
        if (\in_array($name, self::PASSTHROUGH_FILTERS, true)) {
            return RawExpressionExpander::expand($expr->getNode('node'), $ctx);
        }

        return match ($name) {
            'join' => RawJoinFilterExpander::expand($expr, $ctx),
            'format' => RawFormatFilterExpander::expand($expr, $ctx),
            'replace' => RawReplaceFilterExpander::expand($expr, $ctx),
            default => RawExpansionFactory::unverifiable(\sprintf('unverifiable filter "|%s" feeding |raw output', '' !== $name ? $name : 'unknown')),
        };
    }

    /** @return RawExpansion */
    private static function expandDefault(FilterExpression $expr, RawExpansionContext $ctx): array
    {
        $out = RawExpressionExpander::expand($expr->getNode('node'), $ctx);
        $args = $expr->getNode('arguments');
        $defaultNode = $args->hasNode('0') ? $args->getNode('0') : ($args->hasNode('default') ? $args->getNode('default') : null);

        return null === $defaultNode
            ? $out
            : RawExpansionCombiner::merge($out, RawExpressionExpander::expand($defaultNode, $ctx));
    }
}
