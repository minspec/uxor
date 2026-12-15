<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\DoNode;
use Twig\Node\Node;
use Twig\Node\PrintNode;
use Twig\Node\SetNode;
use Twig\Node\TextNode;
use Twig\Node\WithNode;

/**
 * Walks an inline sequence of Twig statements inside a start-tag branch and parses its HTML attributes.
 *
 * @phpstan-import-type InlineBranch from TwigAstContractAnalyzer
 */
final class InlineSequenceBranchCollector
{
    /**
     * @param list<Node> $statements
     * @return list<InlineBranch>
     */
    public static function collect(array $statements, InlineTagContext $ctx, AuditRun $run): array
    {
        $versions = $ctx->versions;
        $scanner = new InlineTextScanner($ctx->precedingEndsMidWord);
        /** @var list<list<InlineBranch>> $nestedGroups */
        $nestedGroups = [];

        foreach ($statements as $stmt) {
            if ($stmt instanceof TextNode) {
                $scanner->consumeText((string) $stmt->getAttribute('data'));
            } elseif ($stmt instanceof PrintNode) {
                $scanner->firstTokenChecked = true;
                $scanner->parts[] = ['kind' => 'expr', 'node' => AstNodeHelper::unwrapAutoEscape($stmt->getNode('expr')), 'versions' => $versions];
                AssignmentScanner::invalidateInlineAssignments($stmt->getNode('expr'), $versions, $run);
            } elseif ($stmt instanceof DoNode) {
                AssignmentScanner::invalidateInlineAssignments($stmt->getNode('expr'), $versions, $run);
            } elseif ($stmt instanceof SetNode) {
                SetNodeApplier::apply($stmt, $versions, $run);
            } elseif (null !== $scanner->quote || HtmlUnquotedValueDetector::isInsideUnquotedValue($scanner->parts)) {
                $scanner->parts[] = ['kind' => 'dynamic'];
                AssignmentScanner::invalidateInlineAssignments($stmt, $versions, $run);
            } else {
                $nestedCtx = new InlineTagContext($ctx->currentModule, $versions, [], HtmlTagPartCoalescer::endsMidWord($scanner->parts));
                $nestedGroups[] = InlineTagBranchCollector::collect($stmt, $nestedCtx, $run);
                if (!$stmt instanceof WithNode) {
                    AssignmentScanner::invalidateInlineAssignments($stmt, $versions, $run);
                }
            }
        }

        $parsed = HtmlAttributeParser::parse($scanner->parts);
        $baseBranch = [
            'attributes' => $parsed['attributes'],
            'hasDynamicAttributeName' => $parsed['hasDynamicAttributeName'] || $scanner->startsMidWord,
            'dynamicAttributeExpressions' => $parsed['dynamicAttributeExpressions'],
            'assumptions' => $ctx->assumptions,
        ];

        return InlineBranchCombiner::expandCombinations($baseBranch, $nestedGroups);
    }
}
