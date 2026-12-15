<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Validates CSRF token `<input>` combinations sit directly inside a guarded POST `<form>`.
 *
 * @phpstan-import-type InlineBranch from TwigAstContractAnalyzer
 * @phpstan-import-type FormContext from TwigAstContractAnalyzer
 */
final class CsrfInputValidator
{
    /** @param list<InlineBranch> $combinations */
    public static function validate(array $combinations, TagValidationContext $ctx): void
    {
        $enclosingForm = $ctx->branch->formStack[\count($ctx->branch->formStack) - 1] ?? null;

        foreach ($combinations as $combo) {
            if (!CsrfTokenDetector::isCsrfTokenInput($combo)) {
                continue;
            }
            if (null === $enclosingForm || !$enclosingForm['isPostCapable'] || !$enclosingForm['unconditionallyOpen']) {
                $ctx->recorder->record(\sprintf('%s:%d: CSRF token <input> must sit inside an enclosing guarded POST <form> (and its enclosing Twig IfNode branch)', $ctx->run->templatePath, $ctx->line));
                continue;
            }
            if (!FormCapabilityChecker::formTargetMatchesEnclosing($combo, $enclosingForm)) {
                $ctx->recorder->record(\sprintf('%s:%d: CSRF token <input> targeting an external form must sit directly inside its guarded POST <form>', $ctx->run->templatePath, $ctx->line));
                continue;
            }
            if (!$enclosingForm['hasActionProblems']) {
                self::validateEnclosingVariants($combo, $enclosingForm, $ctx);
            }
        }
    }

    /**
     * @param InlineBranch $combo
     * @param FormContext $enclosingForm
     */
    private static function validateEnclosingVariants(array $combo, array $enclosingForm, TagValidationContext $ctx): void
    {
        $comboAssumptions = array_merge($ctx->branch->assumptions, $combo['assumptions']);
        $target = new PostActionTarget($ctx->line, \sprintf('CSRF token <input> (enclosing POST <form> at line %d)', $enclosingForm['line']), 'action');
        foreach ($enclosingForm['postActionVariants'] as $variant) {
            $ctx->recorder->recordAll(PostActionValidator::validate($variant['actions'], $target, array_merge($comboAssumptions, $variant['inlineAssumptions']), $ctx->run));
        }
    }
}
