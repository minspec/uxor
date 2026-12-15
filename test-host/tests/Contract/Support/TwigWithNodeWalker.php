<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Twig\Node\WithNode;

/**
 * Walks a Twig `{% with %}` block in an isolated variable scope while preserving enclosing form nesting.
 */
final class TwigWithNodeWalker
{
    public static function walk(WithNode $withNode, BranchState $branch, AuditRun $run): void
    {
        if (!$withNode->hasNode('body')) {
            return;
        }
        $outerVersions = $branch->versions;
        if ($withNode->hasNode('variables')) {
            $varsBranch = $branch->fork();
            $varsBranch->versions = $outerVersions;
            $varsBranch->formStack = [];
            TwigExpressionModeScanner::scan($withNode->getNode('variables'), $varsBranch, $run);
            AssignmentScanner::invalidateInlineAssignments($withNode->getNode('variables'), $branch->versions, $run);
        }

        $resolved = WithScopeResolver::resolve($withNode, $outerVersions, $branch->assumptions, $run);
        $innerBranch = $branch->fork();
        $innerBranch->versions = $resolved['versions'];
        $innerBranch->assumptions = $resolved['assumptions'];
        TwigAstWalker::walkSequence(AstArrayHelper::flattenSequence($withNode->getNode('body')), $innerBranch, $run);
        $branch->formStack = $innerBranch->formStack;
    }
}
