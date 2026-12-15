<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\AutoEscapeNode;
use Twig\Node\BlockReferenceNode;
use Twig\Node\CaptureNode;
use Twig\Node\ForNode;
use Twig\Node\IfNode;
use Twig\Node\Node;
use Twig\Node\WithNode;

/**
 * Dispatches inline Twig statements embedded inside an HTML start tag into concrete InlineBranches.
 *
 * @phpstan-import-type InlineBranch from TwigAstContractAnalyzer
 */
final class InlineTagBranchCollector
{
    /** @return list<InlineBranch> */
    public static function collect(Node $stmt, InlineTagContext $ctx, AuditRun $run): array
    {
        if ($stmt instanceof IfNode) {
            return InlineControlFlowCollector::collectIf($stmt, $ctx, $run);
        }
        if ($stmt instanceof ForNode) {
            return InlineControlFlowCollector::collectFor($stmt, $ctx, $run);
        }
        if ($stmt instanceof AutoEscapeNode || $stmt instanceof CaptureNode) {
            return $stmt->hasNode('body')
                ? InlineSequenceBranchCollector::collect(AstArrayHelper::flattenSequence($stmt->getNode('body')), $ctx, $run)
                : [InlineBranchCombiner::emptyBranch($ctx->assumptions)];
        }
        if ($stmt instanceof WithNode && $stmt->hasNode('body')) {
            $resolved = WithScopeResolver::resolve($stmt, $ctx->versions, $ctx->assumptions, $run);

            return InlineSequenceBranchCollector::collect(
                AstArrayHelper::flattenSequence($stmt->getNode('body')),
                $ctx->withScope($resolved['versions'], $resolved['assumptions']),
                $run,
            );
        }
        if ($stmt instanceof BlockReferenceNode) {
            $blocks = $ctx->currentModule->getNode('blocks');
            $blockName = (string) $stmt->getAttribute('name');
            if ($blocks->hasNode($blockName)) {
                return InlineSequenceBranchCollector::collect(AstArrayHelper::flattenSequence($blocks->getNode($blockName)), $ctx, $run);
            }
        }

        return [InlineBranchCombiner::emptyBranch($ctx->assumptions, true)];
    }
}
