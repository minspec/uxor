<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Checks explicit `formaction` and inherited enclosing `<form action>` rules for POST-capable submit controls.
 *
 * @phpstan-import-type InlineBranch from TwigAstContractAnalyzer
 * @phpstan-import-type FormContext from TwigAstContractAnalyzer
 */
final class SubmitControlActionChecker
{
    /**
     * @param 'button'|'input' $tagName
     * @param InlineBranch $combo
     */
    public static function checkExplicit(string $tagName, array $combo, bool $dynAction, TagValidationContext $ctx): void
    {
        $formActionOcc = $combo['attributes']['formaction'] ?? [];
        if ($dynAction && [] === $formActionOcc) {
            $ctx->recorder->record(\sprintf('%s:%d: POST-capable <%s> must bind formaction to a single Twig expression validated with uxor_safe_url(\'same_origin\', null) or a literal path(...) route', $ctx->run->templatePath, $ctx->line, $tagName));

            return;
        }
        $target = new PostActionTarget($ctx->line, \sprintf('POST <%s>', $tagName), 'formaction');
        $ctx->recorder->recordAll(PostActionValidator::validate($formActionOcc, $target, array_merge($ctx->branch->assumptions, $combo['assumptions']), $ctx->run));
    }

    /**
     * @param 'button'|'input' $tagName
     * @param InlineBranch $combo
     * @param FormContext|null $enclosingForm
     */
    public static function checkInherited(string $tagName, array $combo, ?array $enclosingForm, TagValidationContext $ctx): void
    {
        if (null === $enclosingForm) {
            $ctx->recorder->record(\sprintf('%s:%d: <%s> with POST-capable formmethod without formaction must sit inside a provably safe <form>', $ctx->run->templatePath, $ctx->line, $tagName));

            return;
        }
        if (!FormCapabilityChecker::formTargetMatchesEnclosing($combo, $enclosingForm)) {
            $ctx->recorder->record(\sprintf('%s:%d: <%s> with POST-capable formmethod and external form target must bind a validated formaction', $ctx->run->templatePath, $ctx->line, $tagName));

            return;
        }
        $comboAssumptions = array_merge($ctx->branch->assumptions, $combo['assumptions']);
        $target = new PostActionTarget($ctx->line, \sprintf('<%s> with POST-capable formmethod (enclosing <form> at line %d)', $tagName, $enclosingForm['line']), 'action');
        foreach ($enclosingForm['actionVariants'] as $variant) {
            $ctx->recorder->recordAll(PostActionValidator::validate($variant['actions'], $target, array_merge($comboAssumptions, $variant['inlineAssumptions']), $ctx->run));
        }
    }
}
