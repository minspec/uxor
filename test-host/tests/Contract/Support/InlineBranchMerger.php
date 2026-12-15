<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Node;

/**
 * Merges individual InlineBranches and builds conservative union branches on combinatorial overflow.
 *
 * @phpstan-import-type InlineBranch from TwigAstContractAnalyzer
 * @phpstan-import-type TagPart from TwigAstContractAnalyzer
 */
final class InlineBranchMerger
{
    /**
     * @param InlineBranch $left
     * @param InlineBranch $right
     * @return InlineBranch
     */
    public static function merge(array $left, array $right): array
    {
        $attributes = $left['attributes'];
        foreach ($right['attributes'] as $name => $occurrences) {
            $attributes[$name] = [...($attributes[$name] ?? []), ...$occurrences];
        }

        return [
            'attributes' => $attributes,
            'hasDynamicAttributeName' => $left['hasDynamicAttributeName'] || $right['hasDynamicAttributeName'],
            'dynamicAttributeExpressions' => array_merge($left['dynamicAttributeExpressions'], $right['dynamicAttributeExpressions']),
            'assumptions' => array_merge($left['assumptions'], $right['assumptions']),
        ];
    }

    /**
     * @param list<InlineBranch> $group
     * @return InlineBranch
     */
    public static function conservativeUnion(array $group): array
    {
        /** @var array<array-key, list<list<TagPart>>> $unionAttrs */
        $unionAttrs = [];
        $anyDynamic = false;
        /** @var list<Node> $unionExprs */
        $unionExprs = [];
        foreach ($group as $branch) {
            $anyDynamic = $anyDynamic || $branch['hasDynamicAttributeName'];
            array_push($unionExprs, ...$branch['dynamicAttributeExpressions']);
            self::collectTrackedAttributes($branch['attributes'], $unionAttrs);
        }

        return [
            'attributes' => $unionAttrs,
            'hasDynamicAttributeName' => $anyDynamic,
            'dynamicAttributeExpressions' => $unionExprs,
            'assumptions' => [],
        ];
    }

    /**
     * @param array<array-key, list<list<TagPart>>> $source
     * @param array<array-key, list<list<TagPart>>> $target
     */
    private static function collectTrackedAttributes(array $source, array &$target): void
    {
        foreach (['method', 'formmethod', 'formaction'] as $key) {
            if (isset($source[$key])) {
                $target[$key] = [...($target[$key] ?? []), ...$source[$key]];
            }
        }
    }
}
