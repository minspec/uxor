<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Symfony\UX\TwigComponent\Twig\PropsNode;
use Twig\Node\DoNode;
use Twig\Node\Node;
use Twig\Node\PrintNode;
use Twig\Node\SetNode;
use Twig\Node\TextNode;

/**
 * Handles primary leaf/inline Twig statements (Text, Print, Do, Props, Set, and statements inside an open HTML tag).
 */
final class TwigPrimaryStmtHandler
{
    public static function tryHandle(Node $stmt, BranchState $branch, AuditRun $run): bool
    {
        if ($stmt instanceof TextNode) {
            if ('forms' === $run->mode) {
                HtmlTextConsumer::consume((string) $stmt->getAttribute('data'), $stmt->getTemplateLine(), $branch, $run);
            }

            return true;
        }
        if ($stmt instanceof PrintNode) {
            self::handlePrint($stmt, $branch, $run);

            return true;
        }
        if ($stmt instanceof DoNode) {
            $doBranch = $branch->fork();
            $doBranch->formStack = [];
            TwigExpressionModeScanner::scan($stmt->getNode('expr'), $doBranch, $run);
            AssignmentScanner::invalidateInlineAssignments($stmt->getNode('expr'), $branch->versions, $run);

            return true;
        }
        if ($stmt instanceof PropsNode) {
            foreach ($stmt as $child) {
                $propBranch = $branch->fork();
                $propBranch->formStack = [];
                TwigExpressionModeScanner::scan($child, $propBranch, $run);
            }

            return true;
        }
        if ($stmt instanceof SetNode) {
            TwigSetNodeWalker::walk($stmt, $branch, $run);

            return true;
        }
        if (null !== $branch->openTag) {
            OpenTagStatementConsumer::consume($stmt, $branch->openTag, $branch, $run);

            return true;
        }

        return false;
    }

    private static function handlePrint(PrintNode $stmt, BranchState $branch, AuditRun $run): void
    {
        $expr = $stmt->getNode('expr');
        if ('forms' === $run->mode) {
            $handledAsRaw = RawPrintAuditor::audit($expr, $stmt->getTemplateLine(), $branch, $run);
            if (!$handledAsRaw && null !== $branch->openTag) {
                $branch->openTag->appendPart([
                    'kind' => 'expr',
                    'node' => AstNodeHelper::unwrapAutoEscape($expr),
                    'versions' => $branch->versions,
                ]);
            }
            TwigExpressionModeScanner::walkLocalBlockCalls($expr, $branch, $run);
        } else {
            TwigExpressionModeScanner::scan($expr, $branch, $run);
        }
        AssignmentScanner::invalidateInlineAssignments($expr, $branch->versions, $run);
    }
}
