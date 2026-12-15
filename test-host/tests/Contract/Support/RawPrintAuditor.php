<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Node;

/**
 * Expands and audits `|raw` (and `autoescape false`) print expressions in HTML form-audit mode.
 *
 * @phpstan-import-type RawTarget from TwigAstContractAnalyzer
 */
final class RawPrintAuditor
{
    public static function audit(Node $expr, int $line, BranchState $branch, AuditRun $run): bool
    {
        $rawTargets = RawTargetCollector::collect($expr, $branch->versions, [], false);
        if ([] === $rawTargets && $run->autoescapeOff) {
            $rawTargets = [['expr' => $expr, 'assumptions' => [], 'line' => $line, 'conditional' => false]];
        }
        if ([] === $rawTargets) {
            return false;
        }

        $handledAny = false;
        foreach ($rawTargets as $target) {
            if (self::auditTarget($target, $line, $branch, $run)) {
                $handledAny = true;
            }
        }

        return $handledAny;
    }

    /** @param RawTarget $target */
    private static function auditTarget(array $target, int $line, BranchState $branch, AuditRun $run): bool
    {
        $targetLine = $target['line'] > 0 ? $target['line'] : $line;
        $ctx = new RawExpansionContext($branch->versions, $run->versionBindings, $target['assumptions']);
        $expansion = RawExpressionExpander::expand($target['expr'], $ctx);
        $handled = false;

        if ($expansion['overflow']) {
            $handled = true;
            $run->problems[] = \sprintf('%s:%d: |raw expression exceeds static branch expansion budget (%d) and cannot be verified safe', $run->templatePath, $targetLine, RawExpansionFactory::MAX_RAW_BRANCHES);
        }
        foreach ($expansion['unverifiableReasons'] as $reason) {
            $handled = true;
            $run->problems[] = \sprintf('%s:%d: %s', $run->templatePath, $targetLine, $reason);
        }
        $branches = $expansion['branches'];
        if ([] === $branches) {
            return $handled;
        }

        if (!RawExpansionFactory::isMultiBranch($target, $expansion)) {
            $branchParts = $branches[0]['parts'];
            if (!HtmlTagPartHelper::rawPartsContainText($branchParts) && null === $branch->openTag) {
                return $handled;
            }
            HtmlPartsConsumer::consume($branchParts, $targetLine, $branch, $run);

            return true;
        }

        return RawMultiBranchAuditor::audit($target, $expansion, $targetLine, $branch, $run) || $handled;
    }
}
