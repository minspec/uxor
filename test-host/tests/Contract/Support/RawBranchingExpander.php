<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Expression\Binary\ElvisBinary;
use Twig\Node\Expression\Binary\NullCoalesceBinary;
use Twig\Node\Expression\ConditionalExpression;
use Twig\Node\Expression\Ternary\ConditionalTernary;

/**
 * Expands branching conditional, Elvis, and null-coalesce expressions feeding `|raw` output.
 *
 * @phpstan-import-type RawExpansion from TwigAstContractAnalyzer
 */
final class RawBranchingExpander
{
    /** @return RawExpansion */
    public static function expand(
        ConditionalTernary|ConditionalExpression|ElvisBinary|NullCoalesceBinary $expr,
        RawExpansionContext $ctx,
    ): array {
        if ($expr instanceof NullCoalesceBinary) {
            return RawExpansionCombiner::merge(
                RawExpressionExpander::expand($expr->getNode('left'), $ctx),
                RawExpressionExpander::expand($expr->getNode('right'), $ctx),
            );
        }
        if ($expr instanceof ElvisBinary) {
            $leftNode = $expr->getNode('left');

            return RawExpansionCombiner::merge(
                RawExpressionExpander::expand($leftNode, $ctx->withAssumption($leftNode, true)),
                RawExpressionExpander::expand($expr->getNode('right'), $ctx->withAssumption($leftNode, false)),
            );
        }
        [$testKey, $trueKey, $falseKey] = $expr instanceof ConditionalTernary ? ['test', 'left', 'right'] : ['expr1', 'expr2', 'expr3'];
        $test = $expr->getNode($testKey);
        $trueCtx = $ctx->withAssumption($test, true);
        $falseCtx = $ctx->withAssumption($test, false);
        $left = RawExpressionExpander::expand($expr->hasNode($trueKey) ? $expr->getNode($trueKey) : $test, $trueCtx);
        $right = $expr->hasNode($falseKey)
            ? RawExpressionExpander::expand($expr->getNode($falseKey), $falseCtx)
            : RawExpansionFactory::singleBranch([], $falseCtx->assumptions);

        return RawExpansionCombiner::merge($left, $right);
    }
}
