<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Expands relevant conditional start-tag attribute groups into concrete combinations (capped at 16).
 *
 * @phpstan-import-type Assumption from TwigAstContractAnalyzer
 * @phpstan-import-type InlineBranch from TwigAstContractAnalyzer
 */
final class InlineBranchCombiner
{
    /**
     * @param list<Assumption> $assumptions
     * @return InlineBranch
     */
    public static function emptyBranch(array $assumptions, bool $dynamicName = false): array
    {
        return [
            'attributes' => [],
            'hasDynamicAttributeName' => $dynamicName,
            'dynamicAttributeExpressions' => [],
            'assumptions' => $assumptions,
        ];
    }

    /**
     * @param 'form'|'button'|'input' $tag
     * @param list<InlineBranch> $branches
     */
    public static function isGroupRelevant(string $tag, array $branches): bool
    {
        return array_any(
            $branches,
            static fn (array $branch): bool => 'form' === $tag
                ? (isset($branch['attributes']['method']) || isset($branch['attributes']['action']) || $branch['hasDynamicAttributeName'])
                : (isset($branch['attributes']['formmethod']) || isset($branch['attributes']['formaction'])
                    || AstPatternMatcher::expressionsMentionAttribute($branch['dynamicAttributeExpressions'], 'formmethod')
                    || AstPatternMatcher::expressionsMentionAttribute($branch['dynamicAttributeExpressions'], 'formaction')),
        );
    }

    /**
     * @param InlineBranch $base
     * @param list<list<InlineBranch>> $groups
     * @return list<InlineBranch>
     */
    public static function expandCombinations(array $base, array $groups): array
    {
        $combinations = [$base];
        foreach ($groups as $group) {
            if ([] === $group) {
                continue;
            }
            $choices = \count($combinations) * \count($group) <= 16 ? $group : [InlineBranchMerger::conservativeUnion($group)];
            $combinations = self::crossMerge($combinations, $choices);
        }

        return $combinations;
    }

    /**
     * @param list<InlineBranch> $leftList
     * @param list<InlineBranch> $rightList
     * @return list<InlineBranch>
     */
    private static function crossMerge(array $leftList, array $rightList): array
    {
        $next = [];
        foreach ($leftList as $existing) {
            foreach ($rightList as $branch) {
                $next[] = InlineBranchMerger::merge($existing, $branch);
            }
        }

        return $next;
    }
}
