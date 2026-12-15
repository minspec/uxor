<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Symfony\UX\TwigComponent\Twig\ComponentNode;
use Twig\Node\EmbedNode;
use Twig\Node\IncludeNode;

/**
 * Handles `ComponentNode`, `EmbedNode`, and `IncludeNode` statements during AST traversal.
 */
final class TwigEmbeddedStmtHandler
{
    public static function handle(ComponentNode|EmbedNode|IncludeNode $stmt, BranchState $branch, AuditRun $run): void
    {
        if ($stmt instanceof ComponentNode) {
            self::handleComponent($stmt, $branch, $run);

            return;
        }
        if ($stmt instanceof EmbedNode) {
            if ($stmt->hasNode('variables')) {
                $varsBranch = $branch->fork();
                $varsBranch->formStack = [];
                TwigExpressionModeScanner::scan($stmt->getNode('variables'), $varsBranch, $run);
            }
            self::walkEmbeddedByAttr($stmt, 'index', $branch, $run);

            return;
        }
        foreach (['expr', 'variables'] as $nodeKey) {
            if ($stmt->hasNode($nodeKey)) {
                $incBranch = $branch->fork();
                $incBranch->formStack = [];
                TwigExpressionModeScanner::scan($stmt->getNode($nodeKey), $incBranch, $run);
            }
        }
    }

    private static function handleComponent(ComponentNode $stmt, BranchState $branch, AuditRun $run): void
    {
        if ('icons' === $run->mode) {
            IconComponentScanner::scanComponentNode($stmt, $branch, $run);
        } elseif ('deps' === $run->mode) {
            ComponentDepScanner::scanComponentNode($stmt, $branch, $run);
        }
        if ($stmt->hasNode('props')) {
            $propsBranch = $branch->fork();
            $propsBranch->formStack = [];
            TwigExpressionModeScanner::walkLocalBlockCalls($stmt->getNode('props'), $propsBranch, $run);
        }
        self::walkEmbeddedByAttr($stmt, 'embedded_index', $branch, $run);
    }

    private static function walkEmbeddedByAttr(ComponentNode|EmbedNode $stmt, string $attr, BranchState $branch, AuditRun $run): void
    {
        if (!$stmt->hasAttribute($attr)) {
            return;
        }
        $index = $stmt->getAttribute($attr);
        if ((\is_int($index) || \is_string($index)) && isset($branch->embeddedByIndex[$index])) {
            $branch->visited->visitedEmbedded[$index] = true;
            TwigAstWalker::walkModule($branch->embeddedByIndex[$index], $branch->forModule($branch->embeddedByIndex[$index]), $run);
        }
    }
}
