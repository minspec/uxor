<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Expression\FilterExpression;
use Twig\Node\Expression\Unary\SpreadUnary;

/**
 * Expands `|format(...)` filter expressions feeding `|raw` output.
 *
 * @phpstan-import-type RawExpansion from TwigAstContractAnalyzer
 * @phpstan-import-type RawBranch from TwigAstContractAnalyzer
 */
final class RawFormatFilterExpander
{
    /** @return RawExpansion */
    public static function expand(FilterExpression $expr, RawExpansionContext $ctx): array
    {
        $fmtExp = RawExpressionExpander::expand($expr->getNode('node'), $ctx);
        $reasons = $fmtExp['unverifiableReasons'];
        $overflow = $fmtExp['overflow'];
        $hasInvalidArgs = false;
        /** @var list<RawExpansion> $argExps */
        $argExps = [];

        foreach ($expr->getNode('arguments') as $argKey => $argNode) {
            if (\is_string($argKey) || $argNode instanceof SpreadUnary) {
                $hasInvalidArgs = true;
                $reasons = RawExpansionCombiner::mergeUniqueStrings($reasons, ['unverifiable "|format" filter arguments feeding |raw output']);
                continue;
            }
            $argExp = RawExpressionExpander::expand($argNode, $ctx);
            $overflow = $overflow || $argExp['overflow'];
            $reasons = RawExpansionCombiner::mergeUniqueStrings($reasons, $argExp['unverifiableReasons']);
            $argExps[] = $argExp;
        }

        /** @var RawExpansion $out */
        $out = ['branches' => [], 'overflow' => $overflow, 'unverifiableReasons' => $reasons];
        if ($hasInvalidArgs) {
            return self::mergeAllArgs($out, $argExps);
        }
        foreach ($fmtExp['branches'] as $fmtBranch) {
            $out = self::expandFormatBranch($out, $fmtBranch, $argExps);
        }

        return $out;
    }

    /**
     * @param RawExpansion $out
     * @param RawBranch $fmtBranch
     * @param list<RawExpansion> $argExps
     * @return RawExpansion
     */
    private static function expandFormatBranch(array $out, array $fmtBranch, array $argExps): array
    {
        $fmtText = HtmlTagPartHelper::extractStaticText($fmtBranch['parts']);
        if (null === $fmtText) {
            $out['unverifiableReasons'] = RawExpansionCombiner::mergeUniqueStrings($out['unverifiableReasons'], ['unverifiable dynamic format string in "|format" filter feeding |raw output']);

            return self::mergeAllArgs($out, $argExps);
        }
        $parsed = RawFormatSpecifierParser::parse($fmtText);
        if (null === $parsed || $parsed['argCount'] !== \count($argExps)) {
            $out['unverifiableReasons'] = RawExpansionCombiner::mergeUniqueStrings($out['unverifiableReasons'], ['unverifiable specifier or argument count in "|format" filter feeding |raw output']);

            return self::mergeAllArgs($out, $argExps);
        }
        $branchAcc = RawExpansionFactory::singleBranch([], $fmtBranch['assumptions']);
        foreach ($parsed['segments'] as $segment) {
            $piece = 'text' === $segment['kind'] ? RawExpansionFactory::text($segment['text'], []) : $argExps[$segment['index']];
            $branchAcc = RawExpansionCombiner::combine($branchAcc, $piece);
        }

        return RawExpansionCombiner::merge($out, $branchAcc);
    }

    /**
     * @param RawExpansion $out
     * @param list<RawExpansion> $argExps
     * @return RawExpansion
     */
    private static function mergeAllArgs(array $out, array $argExps): array
    {
        foreach ($argExps as $argExp) {
            $out = RawExpansionCombiner::merge($out, $argExp);
        }

        return $out;
    }
}
