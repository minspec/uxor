<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Audits multi-branch or conditional `|raw` expansions by forking tag/form state per branch and merging results.
 *
 * @phpstan-import-type FormContext from TwigAstContractAnalyzer
 * @phpstan-import-type RawTarget from TwigAstContractAnalyzer
 * @phpstan-import-type RawExpansion from TwigAstContractAnalyzer
 */
final class RawMultiBranchAuditor
{
    /**
     * @param RawTarget $target
     * @param RawExpansion $expansion
     */
    public static function audit(array $target, array $expansion, int $targetLine, BranchState $branch, AuditRun $run): bool
    {
        if (!RawExpansionFactory::containsText($expansion) && null === $branch->openTag) {
            return false;
        }
        $unclosedTag = null;
        /** @var list<list<FormContext>> $exitStacks */
        $exitStacks = [];

        foreach ($expansion['branches'] as $rawBranch) {
            $subBranch = $branch->fork();
            $subBranch->assumptions = array_merge($branch->assumptions, $rawBranch['assumptions']);
            HtmlPartsConsumer::consume($rawBranch['parts'], $targetLine, $subBranch, $run);
            $unclosedTag ??= $subBranch->openTag;
            $exitStacks[] = $subBranch->formStack;
        }
        if ($target['conditional'] || [] !== $target['assumptions']) {
            $unclosedTag ??= $branch->openTag;
            $exitStacks[] = $branch->formStack;
        }
        if (null !== $unclosedTag) {
            $run->problems[] = \sprintf('%s:%d: conditional |raw expression leaves an unclosed/split <%s> tag state across branches', $run->templatePath, $targetLine, $unclosedTag->tag);
        }
        if ([] !== $exitStacks && array_any($exitStacks, static fn (array $stack): bool => $stack !== $exitStacks[0])) {
            $run->problems[] = \sprintf('%s:%d: conditional |raw expression leaves inconsistent <form> nesting state across branches', $run->templatePath, $targetLine);
        }

        $branch->formStack = FormStackMerger::merge($branch->formStack, $exitStacks);
        $branch->openTag = $unclosedTag;

        return true;
    }
}
