<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\ForNode;

/**
 * Walks a Twig `{% for %}` loop, shadowing loop targets, invalidating loop-carried mutations, and merging exit state.
 *
 * @phpstan-import-type VersionMap from TwigAstContractAnalyzer
 */
final class TwigForNodeWalker
{
    public static function walk(ForNode $forNode, BranchState $branch, AuditRun $run): void
    {
        if ($forNode->hasNode('seq')) {
            $seqBranch = $branch->fork();
            $seqBranch->formStack = [];
            TwigExpressionModeScanner::scan($forNode->getNode('seq'), $seqBranch, $run);
            AssignmentScanner::invalidateInlineAssignments($forNode->getNode('seq'), $branch->versions, $run);
        }

        $entryVersions = $branch->versions;
        $entryFormStack = $branch->formStack;
        $loopScoped = ForLoopAssignmentScanner::loopScopedNames($forNode);

        $bodyBranch = self::walkBody($forNode, $branch, $loopScoped, $run);
        $exitVersionMaps = [self::restoreLoopScoped($bodyBranch->versions, $entryVersions, $loopScoped)];
        $exitFormStacks = [$bodyBranch->formStack];

        if ($forNode->hasNode('else')) {
            $elseBranch = $branch->fork();
            foreach (array_keys($loopScoped) as $scopedName) {
                $run->assignOpaque($scopedName, $elseBranch->versions);
            }
            TwigAstWalker::walkSequence(AstArrayHelper::flattenSequence($forNode->getNode('else')), $elseBranch, $run);
            $exitVersionMaps[] = self::restoreLoopScoped($elseBranch->versions, $entryVersions, $loopScoped);
            $exitFormStacks[] = $elseBranch->formStack;
        } else {
            $exitVersionMaps[] = $entryVersions;
            $exitFormStacks[] = $entryFormStack;
        }

        $branch->versions = VersionMerger::mergeBranchVersions($entryVersions, $exitVersionMaps, $run);
        $branch->formStack = FormStackMerger::merge($entryFormStack, $exitFormStacks);
    }

    /** @param array<string, true> $loopScoped */
    private static function walkBody(ForNode $forNode, BranchState $branch, array $loopScoped, AuditRun $run): BranchState
    {
        $bodyNode = $forNode->getNode('body');
        $bodyBranch = $branch->fork();
        foreach (array_keys($loopScoped) as $scopedName) {
            $run->assignOpaque($scopedName, $bodyBranch->versions);
        }
        foreach (AssignmentScanner::collectAssignedVariableNames($bodyNode) as $assignedName) {
            if (!isset($loopScoped[$assignedName])) {
                $run->assignOpaque($assignedName, $bodyBranch->versions);
            }
        }
        TwigAstWalker::walkSequence(AstArrayHelper::flattenSequence($bodyNode), $bodyBranch, $run);

        return $bodyBranch;
    }

    /**
     * @param VersionMap $versions
     * @param VersionMap $entryVersions
     * @param array<string, true> $loopScoped
     * @return VersionMap
     */
    private static function restoreLoopScoped(array $versions, array $entryVersions, array $loopScoped): array
    {
        foreach (array_keys($loopScoped) as $scopedName) {
            if (isset($entryVersions[$scopedName])) {
                $versions[$scopedName] = $entryVersions[$scopedName];
            } else {
                unset($versions[$scopedName]);
            }
        }

        return $versions;
    }
}
