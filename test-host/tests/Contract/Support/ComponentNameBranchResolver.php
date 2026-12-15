<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Expression\Binary\ElvisBinary;
use Twig\Node\Expression\Binary\NullCoalesceBinary;
use Twig\Node\Expression\ConditionalExpression;
use Twig\Node\Expression\Filter\DefaultFilter;
use Twig\Node\Expression\FilterExpression;
use Twig\Node\Expression\Ternary\ConditionalTernary;
use Twig\Node\Node;

/**
 * Resolves branching, coalescing, and filter expressions representing TwigComponent names.
 *
 * @phpstan-import-type ComponentNameResolution from TwigAstContractAnalyzer
 */
final class ComponentNameBranchResolver
{
    /** @return ComponentNameResolution|null */
    public static function tryResolve(Node $expr, LookupResolutionContext $ctx): ?array
    {
        if ($expr instanceof ConditionalTernary) {
            $left = ComponentNameResolver::resolve($expr->hasNode('left') ? $expr->getNode('left') : $expr->getNode('test'), $ctx);
            $right = $expr->hasNode('right')
                ? ComponentNameResolver::resolve($expr->getNode('right'), $ctx)
                : ['names' => [], 'unresolved' => true, 'reason' => 'ternary component name missing false branch'];

            return ComponentNameResolver::merge($left, $right);
        }
        if ($expr instanceof ConditionalExpression) {
            $left = ComponentNameResolver::resolve($expr->hasNode('expr2') ? $expr->getNode('expr2') : $expr->getNode('expr1'), $ctx);
            $right = $expr->hasNode('expr3')
                ? ComponentNameResolver::resolve($expr->getNode('expr3'), $ctx)
                : ['names' => [], 'unresolved' => true, 'reason' => 'conditional component name missing false branch'];

            return ComponentNameResolver::merge($left, $right);
        }
        if ($expr instanceof ElvisBinary || $expr instanceof NullCoalesceBinary) {
            $left = ComponentNameResolver::resolve($expr->getNode('left'), $ctx->withNonNullGuarded(true));
            $right = ComponentNameResolver::resolve($expr->getNode('right'), $ctx);

            return ComponentNameResolver::merge($left, $right);
        }
        if ($expr instanceof DefaultFilter) {
            return ComponentNameResolver::resolve($expr->getNode('node'), $ctx);
        }
        if ($expr instanceof FilterExpression) {
            return self::resolveFilter($expr, $ctx);
        }

        return null;
    }

    /** @return ComponentNameResolution */
    private static function resolveFilter(FilterExpression $expr, LookupResolutionContext $ctx): array
    {
        $filterName = AstNodeHelper::filterName($expr);
        if ('default' !== $filterName) {
            return [
                'names' => [],
                'unresolved' => true,
                'reason' => \sprintf('component name transformed by filter "|%s"', '' !== $filterName ? $filterName : 'unknown'),
            ];
        }
        $left = ComponentNameResolver::resolve($expr->getNode('node'), $ctx->withNonNullGuarded(true));
        $defaultArg = AstNodeHelper::namedOrPositionalArg($expr->getNode('arguments'), '0', 'default');
        $right = null !== $defaultArg
            ? ComponentNameResolver::resolve($defaultArg, $ctx)
            : ['names' => [], 'unresolved' => true, 'reason' => 'component name |default without fallback value'];

        return ComponentNameResolver::merge($left, $right);
    }
}
