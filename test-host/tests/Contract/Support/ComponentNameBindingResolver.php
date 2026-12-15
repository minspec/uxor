<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Resolves component names stored in SSA-tracked variables and phi nodes.
 *
 * @phpstan-import-type ComponentNameResolution from TwigAstContractAnalyzer
 */
final class ComponentNameBindingResolver
{
    /** @return ComponentNameResolution */
    public static function resolveVariable(string $varName, LookupResolutionContext $ctx): array
    {
        $key = BindingTracker::varKey($varName, $ctx->versions);
        $guarded = $ctx->nonNullGuarded || NonNullGuardProver::isVariableGuarded(
            BindingTracker::canonicalVarKey($key, $ctx->versionBindings),
            $ctx->assumptions,
            $ctx->versionBindings,
        );

        return self::resolveVariableKey($key, $varName, $ctx->withNonNullGuarded($guarded));
    }

    /** @return ComponentNameResolution */
    public static function resolveVariableKey(string $key, string $varName, LookupResolutionContext $ctx): array
    {
        if (!isset($ctx->versionBindings[$key])) {
            return ['names' => [], 'unresolved' => true, 'reason' => \sprintf('unbound variable "%s"', $varName)];
        }
        if (isset($ctx->visitedKeys[$key])) {
            return ['names' => [], 'unresolved' => false, 'reason' => null];
        }
        $nextCtx = $ctx->withVisitedKey($key);
        $binding = $ctx->versionBindings[$key];

        if ('expr' === $binding['kind']) {
            return ComponentNameResolver::resolve($binding['expr'], $nextCtx->withVersions($binding['versions']));
        }
        if ('phi' === $binding['kind']) {
            return self::resolvePhi($binding['keys'], $varName, $nextCtx);
        }

        return ['names' => [], 'unresolved' => true, 'reason' => \sprintf('opaque variable "%s"', $varName)];
    }

    /**
     * @param list<string> $branchKeys
     * @return ComponentNameResolution
     */
    private static function resolvePhi(array $branchKeys, string $varName, LookupResolutionContext $ctx): array
    {
        if ([] === $branchKeys) {
            return ['names' => [], 'unresolved' => true, 'reason' => \sprintf('variable "%s" has no statically verifiable component name', $varName)];
        }
        /** @var ComponentNameResolution $acc */
        $acc = ['names' => [], 'unresolved' => false, 'reason' => null];
        foreach ($branchKeys as $branchKey) {
            $acc = ComponentNameResolver::merge($acc, self::resolveVariableKey($branchKey, $varName, $ctx));
        }

        return $acc;
    }
}
