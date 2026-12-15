<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\OpenTag;
use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Finalizes closed `<form>`, `<button>`, and `<input>` start tags and pushes enclosing FormContext frames.
 *
 * @phpstan-import-type InlineBranch from TwigAstContractAnalyzer
 * @phpstan-import-type FormActionVariant from TwigAstContractAnalyzer
 * @phpstan-import-type TagPart from TwigAstContractAnalyzer
 */
final class FormTagFinalizer
{
    public static function finish(OpenTag $openTag, BranchState $branch, AuditRun $run): void
    {
        $base = HtmlAttributeParser::parse($openTag->parts);
        $baseBranch = [
            'attributes' => $base['attributes'],
            'hasDynamicAttributeName' => $base['hasDynamicAttributeName'],
            'dynamicAttributeExpressions' => $base['dynamicAttributeExpressions'],
            'assumptions' => [],
        ];
        $combinations = InlineBranchCombiner::expandCombinations($baseBranch, $openTag->conditionalGroups);

        if ('form' === $openTag->tag) {
            self::validateForm($combinations, $base['attributes'], $openTag->line, $branch, $run);

            return;
        }
        $ctx = new TagValidationContext($openTag->line, $branch, $run);
        SubmitControlValidator::validate($openTag->tag, $combinations, $ctx);
        if ('input' === $openTag->tag) {
            CsrfInputValidator::validate($combinations, $ctx);
        }
    }

    /**
     * @param list<InlineBranch> $combinations
     * @param array<array-key, list<list<TagPart>>> $baseAttributes
     */
    private static function validateForm(array $combinations, array $baseAttributes, int $line, BranchState $branch, AuditRun $run): void
    {
        $anyPost = false;
        $formChecked = false;
        /** @var list<FormActionVariant> $nonPostVariants */
        $nonPostVariants = [];
        /** @var list<FormActionVariant> $postVariants */
        $postVariants = [];
        /** @var array<string, true> $seenProblems */
        $seenProblems = [];
        $target = new PostActionTarget($line, 'POST <form>', 'action');

        foreach ($combinations as $combo) {
            $variant = ['actions' => $combo['attributes']['action'] ?? [], 'inlineAssumptions' => $combo['assumptions']];
            if (!FormCapabilityChecker::isFormPostCapable($combo)) {
                $nonPostVariants[] = $variant;
                continue;
            }
            $anyPost = true;
            $postVariants[] = $variant;
            if (!$formChecked) {
                ++$run->checked;
                $formChecked = true;
            }
            foreach (PostActionValidator::validate($variant['actions'], $target, array_merge($branch->assumptions, $combo['assumptions']), $run) as $problem) {
                if (!isset($seenProblems[$problem])) {
                    $seenProblems[$problem] = true;
                    $run->problems[] = $problem;
                }
            }
        }

        $branch->formStack[] = [
            'line' => $line,
            'isPostCapable' => $anyPost,
            'unconditionallyOpen' => true,
            'id' => FormCapabilityChecker::extractStaticFormId($baseAttributes),
            'actionVariants' => $nonPostVariants,
            'postActionVariants' => $postVariants,
            'hasActionProblems' => [] !== $seenProblems,
        ];
    }
}
