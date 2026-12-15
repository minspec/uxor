<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\ForNode;
use Twig\Node\IfNode;

/**
 * Collects InlineBranches from `{% if %}` and `{% for %}` statements embedded inside HTML start tags.
 *
 * @phpstan-import-type InlineBranch from TwigAstContractAnalyzer
 */
final class InlineControlFlowCollector
{
    /** @return list<InlineBranch> */
    public static function collectIf(IfNode $stmt, InlineTagContext $ctx, AuditRun $run): array
    {
        $tests = $stmt->getNode('tests');
        $testCount = \count($tests);
        $entryVersions = $ctx->versions;
        $priorFalse = $ctx->assumptions;
        /** @var list<InlineBranch> $branches */
        $branches = [];

        for ($i = 0; $i < $testCount; $i += 2) {
            $condition = $tests->getNode((string) $i);
            $body = $tests->getNode((string) ($i + 1));
            $condVersions = $entryVersions;
            $branchVersions = $entryVersions;
            AssignmentScanner::invalidateInlineAssignments($condition, $branchVersions, $run);
            $branchAssumptions = [...$priorFalse, ['expr' => $condition, 'truthy' => true, 'versions' => $condVersions]];
            array_push(
                $branches,
                ...InlineSequenceBranchCollector::collect(AstArrayHelper::flattenSequence($body), $ctx->withScope($branchVersions, $branchAssumptions), $run),
            );
            $priorFalse[] = ['expr' => $condition, 'truthy' => false, 'versions' => $condVersions];
            AssignmentScanner::invalidateInlineAssignments($condition, $entryVersions, $run);
        }
        $elseBranches = $stmt->hasNode('else')
            ? InlineSequenceBranchCollector::collect(AstArrayHelper::flattenSequence($stmt->getNode('else')), $ctx->withScope($entryVersions, $priorFalse), $run)
            : [InlineBranchCombiner::emptyBranch($priorFalse)];

        return [...$branches, ...$elseBranches];
    }

    /** @return list<InlineBranch> */
    public static function collectFor(ForNode $stmt, InlineTagContext $ctx, AuditRun $run): array
    {
        $bodyVersions = $ctx->versions;
        if ($stmt->hasNode('seq')) {
            AssignmentScanner::invalidateInlineAssignments($stmt->getNode('seq'), $bodyVersions, $run);
        }
        $run->assignOpaque('loop', $bodyVersions);
        foreach (['key_target', 'value_target'] as $targetKey) {
            $targetName = $stmt->hasNode($targetKey) ? AssignmentScanner::assignedVariableName($stmt->getNode($targetKey)) : null;
            if (null !== $targetName) {
                $run->assignOpaque($targetName, $bodyVersions);
            }
        }
        $bodyNode = $stmt->getNode('body');
        foreach (AssignmentScanner::collectAssignedVariableNames($bodyNode) as $assignedName) {
            $run->assignOpaque($assignedName, $bodyVersions);
        }
        $bodyBranches = InlineSequenceBranchCollector::collect(AstArrayHelper::flattenSequence($bodyNode), $ctx->withScope($bodyVersions, $ctx->assumptions), $run);
        $elseBranches = $stmt->hasNode('else')
            ? InlineSequenceBranchCollector::collect(AstArrayHelper::flattenSequence($stmt->getNode('else')), $ctx, $run)
            : [InlineBranchCombiner::emptyBranch($ctx->assumptions)];

        return [...$bodyBranches, ...$elseBranches];
    }
}
