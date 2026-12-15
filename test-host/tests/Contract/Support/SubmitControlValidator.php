<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Validates POST-capable `<button>` and `<input>` submit-control `formaction`/`formmethod` combinations.
 *
 * @phpstan-import-type InlineBranch from TwigAstContractAnalyzer
 * @phpstan-import-type FormContext from TwigAstContractAnalyzer
 */
final class SubmitControlValidator
{
    /**
     * @param 'button'|'input' $tagName
     * @param list<InlineBranch> $combinations
     */
    public static function validate(string $tagName, array $combinations, TagValidationContext $ctx): void
    {
        $enclosingForm = $ctx->branch->formStack[\count($ctx->branch->formStack) - 1] ?? null;

        foreach ($combinations as $combo) {
            self::validateCombo($tagName, $combo, $enclosingForm, $ctx);
        }
    }

    /**
     * @param 'button'|'input' $tagName
     * @param InlineBranch $combo
     * @param FormContext|null $enclosingForm
     */
    private static function validateCombo(string $tagName, array $combo, ?array $enclosingForm, TagValidationContext $ctx): void
    {
        $formMethodOcc = $combo['attributes']['formmethod'] ?? [];
        $formActionOcc = $combo['attributes']['formaction'] ?? [];
        $dynMethod = AstPatternMatcher::expressionsMentionAttribute($combo['dynamicAttributeExpressions'], 'formmethod');
        $dynAction = AstPatternMatcher::expressionsMentionAttribute($combo['dynamicAttributeExpressions'], 'formaction');
        $methodIsPost = $dynMethod || FormCapabilityChecker::anyMethodPostCapable($formMethodOcc);

        if ([] !== $formActionOcc || $dynAction) {
            $inheritsPost = [] === $formMethodOcc && !$dynMethod && null !== $enclosingForm && $enclosingForm['isPostCapable'];
            if ($methodIsPost || $inheritsPost) {
                $ctx->markChecked();
                SubmitControlActionChecker::checkExplicit($tagName, $combo, $dynAction, $ctx);
            }

            return;
        }
        if ($methodIsPost) {
            $ctx->markChecked();
            SubmitControlActionChecker::checkInherited($tagName, $combo, $enclosingForm, $ctx);
        }
    }
}
