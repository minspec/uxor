<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Expression\GetAttrExpression;

/**
 * Resolves component names fetched via subscript/attribute lookups on static maps.
 *
 * @phpstan-import-type ComponentNameResolution from TwigAstContractAnalyzer
 */
final class ComponentNameLookupResolver
{
    /** @return ComponentNameResolution */
    public static function resolve(GetAttrExpression $expr, LookupResolutionContext $ctx): array
    {
        $arrays = StaticArrayResolver::resolve($expr->getNode('node'), $ctx->versions, $ctx->versionBindings, $ctx->visitedKeys);
        if ([] === $arrays) {
            return [
                'names' => [],
                'unresolved' => true,
                'reason' => 'component lookup target is not a statically verifiable map',
            ];
        }
        /** @var ComponentNameResolution $acc */
        $acc = ['names' => [], 'unresolved' => false, 'reason' => null];
        foreach ($arrays as $arrayInfo) {
            $pairs = AstArrayHelper::keyValuePairs($arrayInfo['array']);
            if ([] === $pairs) {
                $acc = ComponentNameResolver::merge($acc, ['names' => [], 'unresolved' => true, 'reason' => 'component lookup map is empty']);
                continue;
            }
            $itemCtx = $ctx->withVersions($arrayInfo['versions']);
            foreach ($pairs as $pair) {
                $acc = ComponentNameResolver::merge($acc, ComponentNameResolver::resolve($pair['value'], $itemCtx));
            }
        }

        return $acc;
    }
}
