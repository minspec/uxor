<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Expression\ArrayExpression;
use Twig\Node\Expression\GetAttrExpression;

/**
 * Expands static array lookup maps (`map[key]`) feeding `|raw` output.
 *
 * @phpstan-import-type RawExpansion from TwigAstContractAnalyzer
 */
final class RawLookupExpander
{
    /** @return RawExpansion|null */
    public static function expandGetAttr(GetAttrExpression $expr, RawExpansionContext $ctx): ?array
    {
        $container = AstNodeHelper::unwrapAutoEscape($expr->getNode('node'));
        if ($container instanceof ArrayExpression && AstArrayHelper::containsSpread($container)) {
            return RawExpansionFactory::unverifiable('unverifiable spread lookup map feeding |raw output');
        }
        $arrays = StaticArrayResolver::resolve($container, $ctx->versions, $ctx->versionBindings, $ctx->visitedKeys);
        if ([] === $arrays) {
            return null;
        }
        /** @var RawExpansion $acc */
        $acc = ['branches' => [], 'overflow' => false, 'unverifiableReasons' => []];
        foreach ($arrays as $arrayInfo) {
            $itemCtx = $ctx->withVersions($arrayInfo['versions']);
            foreach (AstArrayHelper::keyValuePairs($arrayInfo['array']) as $pair) {
                $acc = RawExpansionCombiner::merge($acc, RawExpressionExpander::expand($pair['value'], $itemCtx));
            }
        }

        return $acc;
    }
}
