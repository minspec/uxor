<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Expression\FilterExpression;
use Twig\Node\Expression\Unary\SpreadUnary;

/**
 * Expands `|replace(from)` filter expressions feeding `|raw` output using exact `strtr()` evaluation.
 *
 * @phpstan-import-type RawExpansion from TwigAstContractAnalyzer
 */
final class RawReplaceFilterExpander
{
    /** @return RawExpansion */
    public static function expand(FilterExpression $expr, RawExpansionContext $ctx): array
    {
        $inputExp = RawExpressionExpander::expand($expr->getNode('node'), $ctx);
        $argsNode = $expr->getNode('arguments');
        $mapNode = $argsNode->hasNode('0') ? $argsNode->getNode('0') : ($argsNode->hasNode('from') ? $argsNode->getNode('from') : null);
        if (null === $mapNode || $mapNode instanceof SpreadUnary) {
            return self::failWithInput($inputExp, 'unverifiable "|replace" filter arguments feeding |raw output');
        }
        $arrays = StaticArrayResolver::resolve($mapNode, $ctx->versions, $ctx->versionBindings, $ctx->visitedKeys);
        if ([] === $arrays) {
            return self::failWithInput($inputExp, 'unverifiable dynamic replacement map in "|replace" filter feeding |raw output');
        }
        $staticInputs = RawReplaceMapBuilder::extractStaticValues($inputExp);
        $reasons = null === $staticInputs
            ? RawExpansionCombiner::mergeUniqueStrings($inputExp['unverifiableReasons'], ['unverifiable dynamic input in "|replace" filter feeding |raw output'])
            : $inputExp['unverifiableReasons'];
        /** @var RawExpansion $out */
        $out = ['branches' => [], 'overflow' => $inputExp['overflow'], 'unverifiableReasons' => $reasons];

        foreach ($arrays as $arrayInfo) {
            $maps = RawReplaceMapBuilder::build($arrayInfo, $ctx, $out);
            if (null === $staticInputs || null === $maps) {
                continue;
            }
            $out = self::applyMaps($out, $staticInputs, $maps);
        }

        return $out;
    }

    /**
     * @param RawExpansion $inputExp
     * @return RawExpansion
     */
    private static function failWithInput(array $inputExp, string $reason): array
    {
        return [
            'branches' => $inputExp['branches'],
            'overflow' => $inputExp['overflow'],
            'unverifiableReasons' => RawExpansionCombiner::mergeUniqueStrings($inputExp['unverifiableReasons'], [$reason]),
        ];
    }

    /**
     * @param RawExpansion $out
     * @param list<array{text: string, assumptions: list<array{expr: \Twig\Node\Node, truthy: bool, versions: array<string, int>}>}> $staticInputs
     * @param list<array{map: array<string, string>, assumptions: list<array{expr: \Twig\Node\Node, truthy: bool, versions: array<string, int>}>}> $maps
     * @return RawExpansion
     */
    private static function applyMaps(array $out, array $staticInputs, array $maps): array
    {
        foreach ($staticInputs as $inputItem) {
            foreach ($maps as $mapItem) {
                $out = RawExpansionCombiner::merge(
                    $out,
                    RawExpansionFactory::text(strtr($inputItem['text'], $mapItem['map']), array_merge($inputItem['assumptions'], $mapItem['assumptions'])),
                );
            }
        }

        return $out;
    }
}
