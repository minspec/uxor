<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Twig\Node\ModuleNode;
use Twig\Node\Node;

/**
 * Walks unvisited Twig module blocks (prioritizing entry blocks before locally called helpers) and macros.
 */
final class TwigModuleBlockWalker
{
    /** @param array<string, int> $bodyVersions */
    public static function walkUnvisitedBlocks(ModuleNode $module, array $bodyVersions, BranchState $branch, AuditRun $run): void
    {
        $blocks = $module->getNode('blocks');
        $locallyCalled = self::findLocallyCalledBlocks($blocks);

        foreach ([false, true] as $includeLocallyCalled) {
            foreach ($blocks as $blockName => $blockBody) {
                $key = (string) $blockName;
                if (isset($branch->visited->visitedBlocks[$key]) || (!$includeLocallyCalled && isset($locallyCalled[$key]))) {
                    continue;
                }
                $branch->visited->visitedBlocks[$key] = true;
                $blockBranch = $branch->fork();
                $blockBranch->versions = $bodyVersions;
                TwigAstWalker::walkSequence(AstArrayHelper::flattenSequence($blockBody), $blockBranch, $run);
            }
        }
    }

    public static function walkMacros(ModuleNode $module, BranchState $branch, AuditRun $run): void
    {
        foreach ($module->getNode('macros') as $macro) {
            $macroBranch = $branch->fork();
            $macroBranch->versions = [];
            $macroBranch->assumptions = [];
            $macroBranch->formStack = [];
            TwigAstWalker::walkSequence(AstArrayHelper::flattenSequence($macro), $macroBranch, $run);
        }
    }

    /** @return array<string, true> */
    private static function findLocallyCalledBlocks(Node $blocks): array
    {
        /** @var array<string, true> $locallyCalled */
        $locallyCalled = [];
        foreach ($blocks as $blockBody) {
            foreach (LocalBlockCallFinder::collectNames($blockBody) as $calledName) {
                if ($blocks->hasNode($calledName)) {
                    $locallyCalled[$calledName] = true;
                }
            }
        }

        return $locallyCalled;
    }
}
