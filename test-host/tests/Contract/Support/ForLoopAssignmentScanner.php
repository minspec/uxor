<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Twig\Node\ForNode;

/**
 * Collects variable mutations escaping a Twig `{% for %}` loop while filtering loop-scoped targets.
 */
final class ForLoopAssignmentScanner
{
    /** @param array<string, true> $names */
    public static function gather(ForNode $node, array &$names): void
    {
        if ($node->hasNode('seq')) {
            AssignmentScanner::gather($node->getNode('seq'), $names);
        }
        $scoped = self::loopScopedNames($node);
        /** @var array<string, true> $innerNames */
        $innerNames = [];
        AssignmentScanner::gather($node->getNode('body'), $innerNames);
        if ($node->hasNode('else')) {
            AssignmentScanner::gather($node->getNode('else'), $innerNames);
        }
        foreach (array_keys($innerNames) as $innerName) {
            if (!isset($scoped[$innerName])) {
                $names[$innerName] = true;
            }
        }
    }

    /** @return array<string, true> */
    public static function loopScopedNames(ForNode $node): array
    {
        $scoped = ['loop' => true];
        foreach (['key_target', 'value_target'] as $targetKey) {
            $target = $node->hasNode($targetKey) ? AssignmentScanner::assignedVariableName($node->getNode($targetKey)) : null;
            if (null !== $target) {
                $scoped[$target] = true;
            }
        }

        return $scoped;
    }
}
