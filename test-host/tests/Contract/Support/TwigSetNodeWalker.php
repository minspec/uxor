<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Twig\Node\CaptureNode;
use Twig\Node\SetNode;

/**
 * Walks a Twig `{% set %}` statement, evaluating RHS/capture bodies and updating SSA versions.
 */
final class TwigSetNodeWalker
{
    public static function walk(SetNode $stmt, BranchState $branch, AuditRun $run): void
    {
        $assignedNames = AssignmentScanner::setNodeAssignedNames($stmt);
        if ((bool) $stmt->getAttribute('capture')) {
            $values = $stmt->getNode('values');
            $captureBody = $values instanceof CaptureNode ? $values->getNode('body') : $values;
            $captureBranch = $branch->fork();
            $captureBranch->formStack = [];
            TwigAstWalker::walkSequence(AstArrayHelper::flattenSequence($captureBody), $captureBranch, $run);
            $branch->versions = $captureBranch->versions;
            foreach ($assignedNames as $varName) {
                $run->assignOpaque($varName, $branch->versions);
            }

            return;
        }

        $rhsVersions = $branch->versions;
        $values = SetNodeApplier::extractValues($stmt->getNode('values'));
        foreach ($values as $valueNode) {
            $valBranch = $branch->fork();
            $valBranch->versions = $rhsVersions;
            $valBranch->formStack = [];
            TwigExpressionModeScanner::scan($valueNode, $valBranch, $run);
            AssignmentScanner::invalidateInlineAssignments($valueNode, $branch->versions, $run);
        }
        foreach ($assignedNames as $idx => $varName) {
            if (isset($values[$idx])) {
                $run->assignExpression($varName, $values[$idx], $rhsVersions, $branch->versions);
            } else {
                $run->assignOpaque($varName, $branch->versions);
            }
        }
    }
}
