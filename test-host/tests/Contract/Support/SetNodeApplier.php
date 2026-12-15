<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Node;
use Twig\Node\Nodes;
use Twig\Node\SetNode;

/**
 * Applies a Twig `{% set %}` statement to an SSA VersionMap and AuditRun binding table.
 *
 * @phpstan-import-type VersionMap from TwigAstContractAnalyzer
 */
final class SetNodeApplier
{
    /** @param VersionMap $versions */
    public static function apply(SetNode $stmt, array &$versions, AuditRun $run): void
    {
        $assignedNames = AssignmentScanner::setNodeAssignedNames($stmt);
        if ((bool) $stmt->getAttribute('capture')) {
            foreach ($assignedNames as $varName) {
                $run->assignOpaque($varName, $versions);
            }

            return;
        }
        $rhsVersions = $versions;
        $values = self::extractValues($stmt->getNode('values'));
        foreach ($values as $valueNode) {
            AssignmentScanner::invalidateInlineAssignments($valueNode, $versions, $run);
        }
        foreach ($assignedNames as $idx => $varName) {
            if (isset($values[$idx])) {
                $run->assignExpression($varName, $values[$idx], $rhsVersions, $versions);
            } else {
                $run->assignOpaque($varName, $versions);
            }
        }
    }

    /** @return list<Node> */
    public static function extractValues(Node $rawValues): array
    {
        if (Nodes::class !== $rawValues::class) {
            return [$rawValues];
        }
        $values = [];
        foreach ($rawValues as $valueNode) {
            $values[] = $valueNode;
        }

        return $values;
    }
}
