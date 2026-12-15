<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Expression\ArrayExpression;
use Twig\Node\Expression\FilterExpression;

/**
 * Expands `|join(glue, and)` filter expressions feeding `|raw` output.
 *
 * @phpstan-import-type RawExpansion from TwigAstContractAnalyzer
 */
final class RawJoinFilterExpander
{
    /** @return RawExpansion */
    public static function expand(FilterExpression $expr, RawExpansionContext $ctx): array
    {
        $arrays = StaticArrayResolver::resolve($expr->getNode('node'), $ctx->versions, $ctx->versionBindings, $ctx->visitedKeys);
        if ([] === $arrays) {
            return RawExpansionFactory::unverifiable('unverifiable "|join" filter target feeding |raw output');
        }
        [$glueExp, $andExp, $reasons] = RawJoinSeparatorExpander::expand($expr->getNode('arguments'), $ctx);
        /** @var RawExpansion $result */
        $result = ['branches' => [], 'overflow' => $glueExp['overflow'] || (null !== $andExp && $andExp['overflow']), 'unverifiableReasons' => $reasons];
        foreach ($arrays as $arrayInfo) {
            $result = RawExpansionCombiner::merge($result, self::joinArray($arrayInfo, $glueExp, $andExp, $ctx));
        }

        return $result;
    }

    /**
     * @param array{array: ArrayExpression, versions: array<string, int>} $arrayInfo
     * @param RawExpansion $glueExp
     * @param RawExpansion|null $andExp
     * @return RawExpansion
     */
    private static function joinArray(array $arrayInfo, array $glueExp, ?array $andExp, RawExpansionContext $ctx): array
    {
        $pairs = AstArrayHelper::keyValuePairs($arrayInfo['array']);
        $lastIdx = \count($pairs) - 1;
        $acc = RawExpansionFactory::singleBranch([], $ctx->assumptions);
        $itemCtx = $ctx->withVersions($arrayInfo['versions']);
        foreach ($pairs as $idx => $pair) {
            if ($idx > 0) {
                $acc = RawExpansionCombiner::combine($acc, ($idx === $lastIdx && null !== $andExp) ? $andExp : $glueExp);
            }
            $acc = RawExpansionCombiner::combine($acc, RawExpressionExpander::expand($pair['value'], $itemCtx));
        }

        return $acc;
    }
}
