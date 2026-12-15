<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Twig\Node\Expression\Binary\ConcatBinary;
use Twig\Node\Expression\ConstantExpression;
use Twig\Node\Expression\GetAttrExpression;
use Twig\Node\Node;

/**
 * Validates that every reachable value of an icon expression is a full `lucide:*` literal.
 */
final class IconExpressionValidator
{
    public static function validate(?Node $expr, int $line, LookupResolutionContext $ctx, AuditRun $run): void
    {
        if (null === $expr) {
            $run->problems[] = \sprintf('%s:%d: icon without a name', $run->templatePath, $line);

            return;
        }
        $expr = AstNodeHelper::unwrapAutoEscape($expr);

        if ($expr instanceof ConstantExpression) {
            self::validateConstant($expr, $line, $ctx->nonNullGuarded, $run);

            return;
        }
        if ($expr instanceof ConcatBinary) {
            $run->problems[] = \sprintf('%s:%d: icon name built from parts, ux:icons:lock misses it', $run->templatePath, $line);

            return;
        }
        if (IconBranchValidator::tryValidate($expr, $line, $ctx, $run)) {
            return;
        }
        if ($expr instanceof GetAttrExpression) {
            IconLookupValidator::validate($expr, $line, $ctx, $run);

            return;
        }
        $varName = AstNodeHelper::variableName($expr);
        if (null !== $varName) {
            IconBindingValidator::validateVariable($varName, $line, $ctx, $run);

            return;
        }
        $run->problems[] = \sprintf('%s:%d: icon name expression (%s) is not statically verifiable as a lucide: icon', $run->templatePath, $line, $expr::class);
    }

    private static function validateConstant(ConstantExpression $expr, int $line, bool $nonNullGuarded, AuditRun $run): void
    {
        $value = $expr->getAttribute('value');
        if (null === $value && $nonNullGuarded) {
            return;
        }
        if ('' === $value) {
            $run->problems[] = \sprintf('%s:%d: icon without a name', $run->templatePath, $line);

            return;
        }
        if (!\is_string($value)) {
            $run->problems[] = \sprintf('%s:%d: icon not a lucide: name written in full (%s)', $run->templatePath, $line, (string) json_encode($value));

            return;
        }
        if (1 !== preg_match('/^lucide:[a-z0-9]+(?:-[a-z0-9]+)*\z/', $value)) {
            $run->problems[] = \sprintf('%s:%d: icon not a lucide: name written in full (%s)', $run->templatePath, $line, $value);
        }
    }
}
