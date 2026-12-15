<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Merges and concatenates RawExpansion branch lists while enforcing MAX_RAW_BRANCHES overflow tracking.
 *
 * @phpstan-import-type RawBranch from TwigAstContractAnalyzer
 * @phpstan-import-type RawExpansion from TwigAstContractAnalyzer
 */
final class RawExpansionCombiner
{
    /**
     * @param RawExpansion $left
     * @param RawExpansion $right
     * @return RawExpansion
     */
    public static function merge(array $left, array $right): array
    {
        $reasons = self::mergeUniqueStrings($left['unverifiableReasons'], $right['unverifiableReasons']);
        $overflow = $left['overflow'] || $right['overflow'];
        $branches = $left['branches'];

        foreach ($right['branches'] as $branch) {
            if (\count($branches) >= RawExpansionFactory::MAX_RAW_BRANCHES) {
                $overflow = true;
                break;
            }
            $branches[] = $branch;
        }

        return ['branches' => $branches, 'overflow' => $overflow, 'unverifiableReasons' => $reasons];
    }

    /**
     * @param RawExpansion $left
     * @param RawExpansion $right
     * @return RawExpansion
     */
    public static function combine(array $left, array $right): array
    {
        $reasons = self::mergeUniqueStrings($left['unverifiableReasons'], $right['unverifiableReasons']);
        $overflow = $left['overflow'] || $right['overflow'];
        if ([] === $left['branches']) {
            return ['branches' => $right['branches'], 'overflow' => $overflow, 'unverifiableReasons' => $reasons];
        }
        if ([] === $right['branches']) {
            return ['branches' => $left['branches'], 'overflow' => $overflow, 'unverifiableReasons' => $reasons];
        }
        /** @var list<RawBranch> $out */
        $out = [];
        foreach ($left['branches'] as $l) {
            foreach ($right['branches'] as $r) {
                if (\count($out) >= RawExpansionFactory::MAX_RAW_BRANCHES) {
                    $overflow = true;
                    break 2;
                }
                $out[] = [
                    'parts' => array_merge($l['parts'], $r['parts']),
                    'assumptions' => array_merge($l['assumptions'], $r['assumptions']),
                ];
            }
        }

        return ['branches' => $out, 'overflow' => $overflow, 'unverifiableReasons' => $reasons];
    }

    /**
     * @param list<string> $left
     * @param list<string> $right
     * @return list<string>
     */
    public static function mergeUniqueStrings(array $left, array $right): array
    {
        return [] === $right ? $left : array_values(array_unique([...$left, ...$right]));
    }
}
