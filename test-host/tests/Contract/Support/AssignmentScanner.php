<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\BlockNode;
use Twig\Node\Expression\NameExpression;
use Twig\Node\Expression\Variable\AssignContextVariable;
use Twig\Node\ForNode;
use Twig\Node\ModuleNode;
use Twig\Node\Node;
use Twig\Node\SetNode;
use Twig\Node\WithNode;

/**
 * Collects variable names mutated within a Twig subtree that escape into its enclosing scope.
 *
 * @phpstan-import-type VersionMap from TwigAstContractAnalyzer
 */
final class AssignmentScanner
{
    /** @return list<string> */
    public static function setNodeAssignedNames(SetNode $setNode): array
    {
        $names = [];
        foreach ($setNode->getNode('names') as $nameNode) {
            $name = self::assignedVariableName($nameNode);
            if (null !== $name) {
                $names[] = $name;
            }
        }

        return $names;
    }

    public static function assignedVariableName(Node $node): ?string
    {
        return ($node instanceof AssignContextVariable || $node instanceof NameExpression)
            ? (string) $node->getAttribute('name')
            : null;
    }

    /** @param VersionMap $versions */
    public static function invalidateInlineAssignments(Node $node, array &$versions, AuditRun $run): void
    {
        foreach (self::collectAssignedVariableNames($node) as $varName) {
            $run->assignOpaque($varName, $versions);
        }
    }

    /** @return list<string> */
    public static function collectAssignedVariableNames(Node $node): array
    {
        /** @var array<string, true> $names */
        $names = [];
        self::gather($node, $names);

        return array_keys($names);
    }

    /** @param array<string, true> $names */
    public static function gather(Node $node, array &$names): void
    {
        if ($node instanceof WithNode || $node instanceof BlockNode || $node instanceof ModuleNode) {
            return;
        }
        if ($node instanceof ForNode) {
            ForLoopAssignmentScanner::gather($node, $names);

            return;
        }
        if ($node instanceof AssignContextVariable) {
            $names[(string) $node->getAttribute('name')] = true;

            return;
        }
        if ($node instanceof SetNode) {
            self::gatherSetNode($node, $names);

            return;
        }
        foreach ($node as $child) {
            self::gather($child, $names);
        }
    }

    /** @param array<string, true> $names */
    private static function gatherSetNode(SetNode $node, array &$names): void
    {
        foreach (self::setNodeAssignedNames($node) as $assignedName) {
            $names[$assignedName] = true;
        }
        self::gather($node->getNode('values'), $names);
    }
}
