<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Expression\Binary\ConcatBinary;
use Twig\Node\Expression\Binary\ElvisBinary;
use Twig\Node\Expression\Binary\NullCoalesceBinary;
use Twig\Node\Expression\ConditionalExpression;
use Twig\Node\Expression\ConstantExpression;
use Twig\Node\Expression\Filter\DefaultFilter;
use Twig\Node\Expression\Filter\EscapeFilter;
use Twig\Node\Expression\FilterExpression;
use Twig\Node\Expression\GetAttrExpression;
use Twig\Node\Expression\Ternary\ConditionalTernary;
use Twig\Node\Node;

/**
 * Expands Twig expressions feeding `|raw` into candidate HTML/expression branch streams.
 *
 * @phpstan-import-type RawExpansion from TwigAstContractAnalyzer
 */
final class RawExpressionExpander
{
    /** @return RawExpansion */
    public static function expand(Node $expr, RawExpansionContext $ctx): array
    {
        if ($expr instanceof ConstantExpression) {
            $val = $expr->getAttribute('value');

            return \is_string($val)
                ? RawExpansionFactory::text($val, $ctx->assumptions)
                : RawExpansionFactory::singleBranch([], $ctx->assumptions);
        }
        if ($expr instanceof EscapeFilter) {
            return RawExpansionFactory::expr(AstNodeHelper::unwrapAutoEscape($expr), $ctx->versions, $ctx->assumptions);
        }
        if ($expr instanceof ConcatBinary) {
            return RawExpansionCombiner::combine(self::expand($expr->getNode('left'), $ctx), self::expand($expr->getNode('right'), $ctx));
        }
        if ($expr instanceof ConditionalTernary || $expr instanceof ConditionalExpression || $expr instanceof ElvisBinary || $expr instanceof NullCoalesceBinary) {
            return RawBranchingExpander::expand($expr, $ctx);
        }
        if ($expr instanceof DefaultFilter) {
            return self::expand($expr->getNode('node'), $ctx);
        }
        if ($expr instanceof FilterExpression) {
            return RawFilterExpander::expand($expr, $ctx);
        }

        return self::expandFallback($expr, $ctx);
    }

    /** @return RawExpansion */
    private static function expandFallback(Node $expr, RawExpansionContext $ctx): array
    {
        if ($expr instanceof GetAttrExpression) {
            $expanded = RawLookupExpander::expandGetAttr($expr, $ctx);
            if (null !== $expanded) {
                return $expanded;
            }
        }
        $varName = AstNodeHelper::variableName($expr);
        if (null !== $varName) {
            $expanded = RawVariableExpander::expandVariableKey(BindingTracker::varKey($varName, $ctx->versions), $ctx);
            if (null !== $expanded) {
                return $expanded;
            }
        }

        return RawExpansionFactory::expr($expr, $ctx->versions, $ctx->assumptions);
    }
}
