<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\IfNode;

/**
 * Walks a Twig `{% if %}` / `{% elseif %}` / `{% else %}` chain, tracking branch assumptions and merging SSA/form state.
 *
 * @phpstan-import-type VersionMap from TwigAstContractAnalyzer
 * @phpstan-import-type FormContext from TwigAstContractAnalyzer
 */
final class TwigIfNodeWalker
{
    public static function walk(IfNode $ifNode, BranchState $branch, AuditRun $run): void
    {
        $tests = $ifNode->getNode('tests');
        $testCount = \count($tests);
        $entryVersions = $branch->versions;
        $entryFormStack = $branch->formStack;
        $priorFalse = $branch->assumptions;
        /** @var list<VersionMap> $exitVersionMaps */
        $exitVersionMaps = [];
        /** @var list<list<FormContext>> $exitFormStacks */
        $exitFormStacks = [];

        for ($i = 0; $i < $testCount; $i += 2) {
            $condition = $tests->getNode((string) $i);
            $body = $tests->getNode((string) ($i + 1));

            $condVersions = $entryVersions;
            $condBranch = $branch->fork();
            $condBranch->versions = $condVersions;
            $condBranch->assumptions = $priorFalse;
            $condBranch->formStack = [];
            TwigExpressionModeScanner::scan($condition, $condBranch, $run);

            $armBranch = $branch->fork();
            $armBranch->versions = $entryVersions;
            $armBranch->formStack = $entryFormStack;
            AssignmentScanner::invalidateInlineAssignments($condition, $armBranch->versions, $run);
            $armBranch->assumptions = [...$priorFalse, ['expr' => $condition, 'truthy' => true, 'versions' => $condVersions]];

            TwigAstWalker::walkSequence(AstArrayHelper::flattenSequence($body), $armBranch, $run);
            $exitVersionMaps[] = $armBranch->versions;
            $exitFormStacks[] = $armBranch->formStack;

            $priorFalse[] = ['expr' => $condition, 'truthy' => false, 'versions' => $condVersions];
            AssignmentScanner::invalidateInlineAssignments($condition, $entryVersions, $run);
        }

        if ($ifNode->hasNode('else')) {
            $elseBranch = $branch->fork();
            $elseBranch->versions = $entryVersions;
            $elseBranch->formStack = $entryFormStack;
            $elseBranch->assumptions = $priorFalse;
            TwigAstWalker::walkSequence(AstArrayHelper::flattenSequence($ifNode->getNode('else')), $elseBranch, $run);
            $exitVersionMaps[] = $elseBranch->versions;
            $exitFormStacks[] = $elseBranch->formStack;
        } else {
            $exitVersionMaps[] = $entryVersions;
            $exitFormStacks[] = $entryFormStack;
        }

        $branch->versions = VersionMerger::mergeBranchVersions($entryVersions, $exitVersionMaps, $run);
        $branch->formStack = FormStackMerger::merge($entryFormStack, $exitFormStacks);
    }
}
