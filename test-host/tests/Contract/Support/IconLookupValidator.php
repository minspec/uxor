<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use Twig\Node\Expression\GetAttrExpression;

/**
 * Validates icon names fetched via subscript/attribute lookups on static maps.
 */
final class IconLookupValidator
{
    public static function validate(GetAttrExpression $expr, int $line, LookupResolutionContext $ctx, AuditRun $run): void
    {
        $arrays = StaticArrayResolver::resolve($expr->getNode('node'), $ctx->versions, $ctx->versionBindings, $ctx->visitedKeys);
        if ([] === $arrays) {
            $run->problems[] = \sprintf('%s:%d: icon lookup target is not a statically verifiable map of lucide: names', $run->templatePath, $line);

            return;
        }
        foreach ($arrays as $arrayInfo) {
            $pairs = AstArrayHelper::keyValuePairs($arrayInfo['array']);
            if ([] === $pairs) {
                $run->problems[] = \sprintf('%s:%d: icon lookup map is empty', $run->templatePath, $line);
                continue;
            }
            $itemCtx = $ctx->withVersions($arrayInfo['versions']);
            foreach ($pairs as $pair) {
                IconExpressionValidator::validate($pair['value'], $line, $itemCtx, $run);
            }
        }
    }
}
