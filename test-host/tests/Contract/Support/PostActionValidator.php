<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Validates POST `action` / `formaction` attribute occurrences against literal `path(...)` or guarded `uxor_safe_url`.
 *
 * @phpstan-import-type TagPart from TwigAstContractAnalyzer
 * @phpstan-import-type Assumption from TwigAstContractAnalyzer
 */
final class PostActionValidator
{
    /**
     * @param list<list<TagPart>> $actionOccurrences
     * @param list<Assumption> $assumptions
     * @return list<string>
     */
    public static function validate(array $actionOccurrences, PostActionTarget $target, array $assumptions, AuditRun $run): array
    {
        if ([] === $actionOccurrences) {
            return [\sprintf('%s:%d: %s is missing an %s attribute', $run->templatePath, $target->line, $target->subject, $target->attrName)];
        }
        $problems = [];
        foreach ($actionOccurrences as $actionParts) {
            $problem = self::validateSingle($actionParts, $target, $assumptions, $run);
            if (null !== $problem) {
                $problems[] = $problem;
            }
        }

        return $problems;
    }

    /**
     * @param list<TagPart> $actionParts
     * @param list<Assumption> $assumptions
     */
    private static function validateSingle(array $actionParts, PostActionTarget $target, array $assumptions, AuditRun $run): ?string
    {
        $tokens = HtmlTagPartHelper::trimStaticWhitespaceTokens($actionParts);
        if (1 !== \count($tokens) || 'expr' !== $tokens[0]['kind']) {
            return \sprintf(
                '%s:%d: %s must bind %s to a single Twig expression validated with uxor_safe_url(\'same_origin\', null) or a literal path(...) route',
                $run->templatePath,
                $target->line,
                $target->subject,
                $target->attrName,
            );
        }
        $expr = $tokens[0]['node'];
        $versions = $tokens[0]['versions'];
        if (AstLiteralHelper::isLiteralPathCall($expr)) {
            return null;
        }
        if (!SanitizationProver::isSameOriginSanitized($expr, $versions, $run->versionBindings)) {
            return \sprintf(
                '%s:%d: %s %s must be sanitized with uxor_safe_url(\'same_origin\', null) or be a literal path(...) route',
                $run->templatePath,
                $target->line,
                $target->subject,
                $target->attrName,
            );
        }

        return self::checkGuard($expr, $versions, $target, $assumptions, $run);
    }

    /**
     * @param array<string, int> $versions
     * @param list<Assumption> $assumptions
     */
    private static function checkGuard(\Twig\Node\Node $expr, array $versions, PostActionTarget $target, array $assumptions, AuditRun $run): ?string
    {
        $varName = AstNodeHelper::variableName($expr);
        if (null !== $varName) {
            $canonicalKey = BindingTracker::canonicalVarKey(BindingTracker::varKey($varName, $versions), $run->versionBindings);

            return NonNullGuardProver::isVariableGuarded($canonicalKey, $assumptions, $run->versionBindings)
                ? null
                : \sprintf(
                    '%s:%d: %s %s="{{ %s }}" must sit inside an enclosing Twig IfNode branch that proves "%s" is non-null (not unconditional, not in a falsy else branch, and not after endif)',
                    $run->templatePath,
                    $target->line,
                    $target->subject,
                    $target->attrName,
                    $varName,
                    $varName,
                );
        }

        return NonNullGuardProver::isExpressionGuarded($expr, $versions, $assumptions, $run->versionBindings)
            ? null
            : \sprintf(
                '%s:%d: %s with an inline uxor_safe_url(\'same_origin\', null) %s must sit inside an enclosing Twig IfNode branch proving the sanitized %s is non-null',
                $run->templatePath,
                $target->line,
                $target->subject,
                $target->attrName,
                $target->attrName,
            );
    }
}
