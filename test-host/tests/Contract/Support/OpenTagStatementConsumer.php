<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\OpenTag;
use Twig\Node\Node;
use Twig\Node\WithNode;

/**
 * Handles Twig statements embedded inside an open `<form>`, `<button>`, or `<input>` start tag.
 */
final class OpenTagStatementConsumer
{
    public static function consume(Node $stmt, OpenTag $openTag, BranchState $branch, AuditRun $run): void
    {
        if ($openTag->isQuoted() || HtmlUnquotedValueDetector::isInsideUnquotedValue($openTag->parts)) {
            $openTag->appendPart(['kind' => 'dynamic']);
            AssignmentScanner::invalidateInlineAssignments($stmt, $branch->versions, $run);

            return;
        }
        $ctx = new InlineTagContext(
            $branch->currentModule,
            $branch->versions,
            [],
            HtmlTagPartCoalescer::endsMidWord($openTag->parts),
        );
        $branches = InlineTagBranchCollector::collect($stmt, $ctx, $run);

        if (!$stmt instanceof WithNode) {
            AssignmentScanner::invalidateInlineAssignments($stmt, $branch->versions, $run);
        } elseif ($stmt->hasNode('variables')) {
            AssignmentScanner::invalidateInlineAssignments($stmt->getNode('variables'), $branch->versions, $run);
        }
        if (InlineBranchCombiner::isGroupRelevant($openTag->tag, $branches)) {
            $openTag->appendConditionalGroup($branches);
        }
    }
}
