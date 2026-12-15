<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Expression\ConstantExpression;
use Twig\Node\Expression\GetAttrExpression;
use Twig\Node\Node;

/**
 * Statically resolves all reachable TwigComponent names from a Twig expression.
 *
 * @phpstan-import-type ComponentNameResolution from TwigAstContractAnalyzer
 */
final class ComponentNameResolver
{
    /** @return ComponentNameResolution */
    public static function resolve(Node $expr, LookupResolutionContext $ctx): array
    {
        $expr = AstNodeHelper::unwrapAutoEscape($expr);

        if ($expr instanceof ConstantExpression) {
            return self::resolveConstant($expr, $ctx->nonNullGuarded);
        }
        $branched = ComponentNameBranchResolver::tryResolve($expr, $ctx);
        if (null !== $branched) {
            return $branched;
        }
        if ($expr instanceof GetAttrExpression) {
            return ComponentNameLookupResolver::resolve($expr, $ctx);
        }
        $varName = AstNodeHelper::variableName($expr);
        if (null !== $varName) {
            return ComponentNameBindingResolver::resolveVariable($varName, $ctx);
        }

        return [
            'names' => [],
            'unresolved' => true,
            'reason' => \sprintf('dynamic component name expression (%s)', $expr::class),
        ];
    }

    /**
     * @param ComponentNameResolution $left
     * @param ComponentNameResolution $right
     * @return ComponentNameResolution
     */
    public static function merge(array $left, array $right): array
    {
        return [
            'names' => RawExpansionCombiner::mergeUniqueStrings($left['names'], $right['names']),
            'unresolved' => $left['unresolved'] || $right['unresolved'],
            'reason' => $left['reason'] ?? $right['reason'],
        ];
    }

    /** @return ComponentNameResolution */
    private static function resolveConstant(ConstantExpression $expr, bool $nonNullGuarded): array
    {
        $value = $expr->getAttribute('value');
        if ((null === $value || '' === $value) && $nonNullGuarded) {
            return ['names' => [], 'unresolved' => false, 'reason' => null];
        }
        if (\is_string($value) && '' !== trim($value)) {
            return ['names' => [$value], 'unresolved' => false, 'reason' => null];
        }

        return [
            'names' => [],
            'unresolved' => true,
            'reason' => \sprintf('non-string or empty component name (%s)', (string) json_encode($value)),
        ];
    }
}
