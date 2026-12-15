<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Expression\ArrayExpression;
use Twig\Node\Expression\ConstantExpression;

/**
 * Builds candidate static `strtr()` replacement maps for `|replace(from)` feeding `|raw`.
 *
 * @phpstan-import-type Assumption from TwigAstContractAnalyzer
 * @phpstan-import-type RawExpansion from TwigAstContractAnalyzer
 * @phpstan-type CandidateReplaceMap array{map: array<string, string>, assumptions: list<Assumption>}
 */
final class RawReplaceMapBuilder
{
    /**
     * @param array{array: ArrayExpression, versions: array<string, int>} $arrayInfo
     * @param RawExpansion $out
     * @return list<CandidateReplaceMap>|null
     */
    public static function build(array $arrayInfo, RawExpansionContext $ctx, array &$out): ?array
    {
        /** @var list<CandidateReplaceMap> $candidateMaps */
        $candidateMaps = [['map' => [], 'assumptions' => []]];
        $mapStatic = true;
        $itemCtx = $ctx->withVersions($arrayInfo['versions']);

        foreach (AstArrayHelper::keyValuePairs($arrayInfo['array']) as $pair) {
            $keyNode = AstNodeHelper::unwrapAutoEscape($pair['key']);
            $valExp = RawExpressionExpander::expand($pair['value'], $itemCtx);
            $out['overflow'] = $out['overflow'] || $valExp['overflow'];
            $out['unverifiableReasons'] = RawExpansionCombiner::mergeUniqueStrings($out['unverifiableReasons'], $valExp['unverifiableReasons']);

            $rawKey = $keyNode instanceof ConstantExpression ? $keyNode->getAttribute('value') : null;
            if (!\is_string($rawKey) && !\is_int($rawKey)) {
                $mapStatic = false;
                $out['unverifiableReasons'] = RawExpansionCombiner::mergeUniqueStrings($out['unverifiableReasons'], ['unverifiable dynamic key in "|replace" filter feeding |raw output']);
                $out = RawExpansionCombiner::merge($out, $valExp);
                continue;
            }
            $valTexts = self::extractStaticValues($valExp);
            if (null === $valTexts) {
                $mapStatic = false;
                $out['unverifiableReasons'] = RawExpansionCombiner::mergeUniqueStrings($out['unverifiableReasons'], ['unverifiable dynamic replacement value in "|replace" filter feeding |raw output']);
                $out = RawExpansionCombiner::merge($out, $valExp);
                continue;
            }
            if ($mapStatic) {
                $candidateMaps = self::crossExtend($candidateMaps, (string) $rawKey, $valTexts, $out['overflow']);
            }
        }

        return $mapStatic ? $candidateMaps : null;
    }

    /**
     * @param RawExpansion $exp
     * @return list<array{text: string, assumptions: list<Assumption>}>|null
     */
    public static function extractStaticValues(array $exp): ?array
    {
        if ([] === $exp['branches']) {
            return null;
        }
        $out = [];
        foreach ($exp['branches'] as $branch) {
            $text = HtmlTagPartHelper::extractStaticText($branch['parts']);
            if (null === $text) {
                return null;
            }
            $out[] = ['text' => $text, 'assumptions' => $branch['assumptions']];
        }

        return $out;
    }

    /**
     * @param list<CandidateReplaceMap> $existing
     * @param list<array{text: string, assumptions: list<Assumption>}> $valTexts
     * @return list<CandidateReplaceMap>
     */
    private static function crossExtend(array $existing, string $keyStr, array $valTexts, bool &$overflow): array
    {
        $next = [];
        foreach ($existing as $item) {
            foreach ($valTexts as $val) {
                if (\count($next) >= RawExpansionFactory::MAX_RAW_BRANCHES) {
                    $overflow = true;

                    return $next;
                }
                $updatedMap = $item['map'];
                $updatedMap[$keyStr] = $val['text'];
                $next[] = ['map' => $updatedMap, 'assumptions' => array_merge($item['assumptions'], $val['assumptions'])];
            }
        }

        return $next;
    }
}
