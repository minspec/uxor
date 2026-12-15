<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Twig\Node\Expression\Binary\ElvisBinary;
use Twig\Node\Expression\Binary\NullCoalesceBinary;
use Twig\Node\Expression\ConditionalExpression;
use Twig\Node\Expression\Filter\DefaultFilter;
use Twig\Node\Expression\FilterExpression;
use Twig\Node\Expression\Ternary\ConditionalTernary;
use Twig\Node\Node;

/**
 * Validates branching, coalescing, and filter expressions producing icon names.
 */
final class IconBranchValidator
{
    public static function tryValidate(Node $expr, int $line, LookupResolutionContext $ctx, AuditRun $run): bool
    {
        if ($expr instanceof ElvisBinary || $expr instanceof NullCoalesceBinary) {
            IconExpressionValidator::validate($expr->getNode('left'), $line, $ctx->withNonNullGuarded(true), $run);
            IconExpressionValidator::validate($expr->getNode('right'), $line, $ctx, $run);

            return true;
        }
        if ($expr instanceof ConditionalTernary) {
            $trueBranch = $expr->hasNode('left') ? $expr->getNode('left') : $expr->getNode('test');
            $falseBranch = $expr->hasNode('right') ? $expr->getNode('right') : null;
            IconExpressionValidator::validate($trueBranch, $line, $ctx, $run);
            IconExpressionValidator::validate($falseBranch, $line, $ctx, $run);

            return true;
        }
        if ($expr instanceof ConditionalExpression) {
            $trueBranch = $expr->hasNode('expr2') ? $expr->getNode('expr2') : $expr->getNode('expr1');
            $falseBranch = $expr->hasNode('expr3') ? $expr->getNode('expr3') : null;
            IconExpressionValidator::validate($trueBranch, $line, $ctx, $run);
            IconExpressionValidator::validate($falseBranch, $line, $ctx, $run);

            return true;
        }
        if ($expr instanceof DefaultFilter) {
            IconExpressionValidator::validate($expr->getNode('node'), $line, $ctx, $run);

            return true;
        }
        if ($expr instanceof FilterExpression) {
            self::validateFilter($expr, $line, $ctx, $run);

            return true;
        }

        return false;
    }

    private static function validateFilter(FilterExpression $expr, int $line, LookupResolutionContext $ctx, AuditRun $run): void
    {
        $filterName = AstNodeHelper::filterName($expr);
        if ('default' !== $filterName) {
            $run->problems[] = \sprintf('%s:%d: icon name changed by filter "|%s", ux:icons:lock misses it', $run->templatePath, $line, $filterName);

            return;
        }
        IconExpressionValidator::validate($expr->getNode('node'), $line, $ctx->withNonNullGuarded(true), $run);
        $defaultArg = AstNodeHelper::namedOrPositionalArg($expr->getNode('arguments'), '0', 'default');
        IconExpressionValidator::validate($defaultArg, $line, $ctx, $run);
    }
}
