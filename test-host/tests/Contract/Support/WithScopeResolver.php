<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Expression\ArrayExpression;
use Twig\Node\Expression\ConstantExpression;
use Twig\Node\Expression\Unary\SpreadUnary;
use Twig\Node\Node;
use Twig\Node\WithNode;

/**
 * Resolves static `{% with { ... } [only] %}` variable mappings into inner versions and assumptions.
 *
 * @phpstan-import-type VersionMap from TwigAstContractAnalyzer
 * @phpstan-import-type Assumption from TwigAstContractAnalyzer
 */
final class WithScopeResolver
{
    /**
     * @param VersionMap $outerVersions
     * @param list<Assumption> $outerAssumptions
     * @return array{versions: VersionMap, assumptions: list<Assumption>}
     */
    public static function resolve(WithNode $stmt, array $outerVersions, array $outerAssumptions, AuditRun $run): array
    {
        $only = (bool) $stmt->getAttribute('only');
        $innerVersions = $only ? [] : $outerVersions;
        $innerAssumptions = $only ? [] : $outerAssumptions;
        if (!$stmt->hasNode('variables')) {
            return ['versions' => $innerVersions, 'assumptions' => $innerAssumptions];
        }
        $entries = self::extractStaticEntries($stmt->getNode('variables'));
        if (null === $entries) {
            return ['versions' => [], 'assumptions' => []];
        }
        foreach ($entries as $entry) {
            $run->assignExpression($entry['name'], $entry['value'], $outerVersions, $innerVersions);
        }

        return ['versions' => $innerVersions, 'assumptions' => $innerAssumptions];
    }

    /** @return list<array{name: string, value: Node}>|null */
    private static function extractStaticEntries(Node $varsNode): ?array
    {
        if (!$varsNode instanceof ArrayExpression) {
            return null;
        }
        $entries = [];
        foreach (AstArrayHelper::keyValuePairs($varsNode) as $pair) {
            $keyValue = $pair['key'] instanceof ConstantExpression ? $pair['key']->getAttribute('value') : null;
            if ($pair['value'] instanceof SpreadUnary || !\is_string($keyValue)) {
                return null;
            }
            $entries[] = ['name' => $keyValue, 'value' => $pair['value']];
        }

        return $entries;
    }
}
