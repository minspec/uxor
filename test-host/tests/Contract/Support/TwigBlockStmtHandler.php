<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Symfony\UX\TwigComponent\Twig\ComponentNode;
use Twig\Node\AutoEscapeNode;
use Twig\Node\BlockReferenceNode;
use Twig\Node\CaptureNode;
use Twig\Node\EmbedNode;
use Twig\Node\Expression\BlockReferenceExpression;
use Twig\Node\ForNode;
use Twig\Node\IfNode;
use Twig\Node\IncludeNode;
use Twig\Node\Node;
use Twig\Node\WithNode;

/**
 * Dispatches structural and block-level Twig statements outside open HTML tags.
 */
final class TwigBlockStmtHandler
{
    public static function handle(Node $stmt, BranchState $branch, AuditRun $run): void
    {
        if ($stmt instanceof IfNode) {
            TwigIfNodeWalker::walk($stmt, $branch, $run);

            return;
        }
        if ($stmt instanceof ForNode) {
            TwigForNodeWalker::walk($stmt, $branch, $run);

            return;
        }
        if ($stmt instanceof WithNode) {
            TwigWithNodeWalker::walk($stmt, $branch, $run);

            return;
        }
        if ($stmt instanceof ComponentNode || $stmt instanceof EmbedNode || $stmt instanceof IncludeNode) {
            TwigEmbeddedStmtHandler::handle($stmt, $branch, $run);

            return;
        }
        if ($stmt instanceof BlockReferenceExpression) {
            TwigExpressionModeScanner::scan($stmt, $branch, $run);
            AssignmentScanner::invalidateInlineAssignments($stmt, $branch->versions, $run);

            return;
        }
        if ($stmt instanceof BlockReferenceNode) {
            self::handleBlockReference($stmt, $branch, $run);

            return;
        }
        if ($stmt instanceof AutoEscapeNode || $stmt instanceof CaptureNode) {
            self::handleScopedBody($stmt, $branch, $run);

            return;
        }
        foreach ($stmt as $child) {
            TwigAstWalker::walkSequence(AstArrayHelper::flattenSequence($child), $branch, $run);
        }
    }

    private static function handleBlockReference(BlockReferenceNode $stmt, BranchState $branch, AuditRun $run): void
    {
        $blockName = (string) $stmt->getAttribute('name');
        $blocks = $branch->currentModule->getNode('blocks');
        if ($blocks->hasNode($blockName) && !isset($branch->visited->visitedBlocks[$blockName])) {
            $branch->visited->visitedBlocks[$blockName] = true;
            TwigAstWalker::walkSequence(AstArrayHelper::flattenSequence($blocks->getNode($blockName)), $branch->fork(), $run);
        }
    }

    private static function handleScopedBody(AutoEscapeNode|CaptureNode $stmt, BranchState $branch, AuditRun $run): void
    {
        if (!$stmt->hasNode('body')) {
            return;
        }
        $prevAutoescapeOff = $run->autoescapeOff;
        if ($stmt instanceof AutoEscapeNode) {
            $run->autoescapeOff = false === $stmt->getAttribute('value');
        }
        try {
            TwigAstWalker::walkSequence(AstArrayHelper::flattenSequence($stmt->getNode('body')), $branch, $run);
        } finally {
            $run->autoescapeOff = $prevAutoescapeOff;
        }
    }
}
