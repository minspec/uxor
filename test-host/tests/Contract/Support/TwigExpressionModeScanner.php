<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Twig\Node\Node;

/**
 * Scans evaluated Twig expressions for the active walk mode and follows local `block('name')` calls.
 */
final class TwigExpressionModeScanner
{
    public static function scan(Node $expr, BranchState $branch, AuditRun $run): void
    {
        if ('icons' === $run->mode) {
            IconComponentScanner::scanExpression($expr, $branch, $run);
        } elseif ('deps' === $run->mode) {
            ComponentDepScanner::scanExpression($expr, $branch, $run);
        }

        self::walkLocalBlockCalls($expr, $branch, $run);
    }

    public static function walkLocalBlockCalls(Node $expr, BranchState $branch, AuditRun $run): void
    {
        $blocks = $branch->currentModule->getNode('blocks');
        foreach (LocalBlockCallFinder::collectNames($expr) as $blockName) {
            if (!$blocks->hasNode($blockName) || isset($run->activeBlocks[$blockName])) {
                continue;
            }
            $branch->visited->visitedBlocks[$blockName] = true;
            $run->activeBlocks[$blockName] = true;
            try {
                TwigAstWalker::walkSequence(
                    AstArrayHelper::flattenSequence($blocks->getNode($blockName)),
                    $branch->fork(),
                    $run,
                );
            } finally {
                unset($run->activeBlocks[$blockName]);
            }
        }
    }
}
