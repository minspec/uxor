<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Twig\Node\ModuleNode;
use Twig\Node\Node;

/**
 * Walks Twig ModuleNode bodies, blocks, macros, and embedded templates in SSA/control-flow order.
 */
final class TwigAstWalker
{
    public static function walkModule(ModuleNode $module, BranchState $branch, AuditRun $run): void
    {
        $localEmbedded = [];
        foreach (AstArrayHelper::embeddedTemplates($module) as $embedded) {
            $index = $embedded->getAttribute('index');
            if (\is_int($index) || \is_string($index)) {
                $branch->embeddedByIndex[$index] = $embedded;
                $localEmbedded[$index] = $embedded;
            }
        }

        $bodyBranch = $branch->fork();
        self::walkSequence(AstArrayHelper::flattenSequence($module->getNode('body')), $bodyBranch, $run);
        TwigModuleBlockWalker::walkUnvisitedBlocks($module, $bodyBranch->versions, $branch, $run);
        TwigModuleBlockWalker::walkMacros($module, $branch, $run);

        foreach ($localEmbedded as $index => $embedded) {
            if (!isset($branch->visited->visitedEmbedded[$index])) {
                $embeddedBranch = $branch->forModule($embedded);
                $embeddedBranch->versions = $bodyBranch->versions;
                self::walkModule($embedded, $embeddedBranch, $run);
            }
        }
    }

    /** @param list<Node> $statements */
    public static function walkSequence(array $statements, BranchState $branch, AuditRun $run): void
    {
        $savedOpenTag = $branch->openTag;
        $branch->openTag = null;
        try {
            foreach ($statements as $stmt) {
                if (!TwigPrimaryStmtHandler::tryHandle($stmt, $branch, $run)) {
                    TwigBlockStmtHandler::handle($stmt, $branch, $run);
                }
            }
        } finally {
            $branch->openTag = $savedOpenTag;
        }
    }
}
