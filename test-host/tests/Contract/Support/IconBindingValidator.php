<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

/**
 * Validates icon names stored in SSA-tracked variables and phi nodes.
 */
final class IconBindingValidator
{
    public static function validateVariable(string $varName, int $line, LookupResolutionContext $ctx, AuditRun $run): void
    {
        $key = BindingTracker::varKey($varName, $ctx->versions);
        $guarded = $ctx->nonNullGuarded || NonNullGuardProver::isVariableGuarded(
            BindingTracker::canonicalVarKey($key, $ctx->versionBindings),
            $ctx->assumptions,
            $ctx->versionBindings,
        );
        self::validateKey($key, $varName, $line, $ctx->withNonNullGuarded($guarded), $run);
    }

    private static function validateKey(string $key, string $varName, int $line, LookupResolutionContext $ctx, AuditRun $run): void
    {
        if (!isset($ctx->versionBindings[$key])) {
            $run->problems[] = \sprintf('%s:%d: icon name from unbound variable "%s" without statically verifiable lucide: literals', $run->templatePath, $line, $varName);

            return;
        }
        if (isset($ctx->visitedKeys[$key])) {
            return;
        }
        $nextCtx = $ctx->withVisitedKey($key);
        $binding = $ctx->versionBindings[$key];

        if ('expr' === $binding['kind']) {
            IconExpressionValidator::validate($binding['expr'], $line, $nextCtx->withVersions($binding['versions']), $run);

            return;
        }
        if ('phi' === $binding['kind']) {
            self::validatePhi($binding['keys'], $varName, $line, $nextCtx, $run);

            return;
        }
        $run->problems[] = \sprintf('%s:%d: icon variable "%s" has an opaque value without statically verifiable lucide: literals', $run->templatePath, $line, $varName);
    }

    /** @param list<string> $branchKeys */
    private static function validatePhi(array $branchKeys, string $varName, int $line, LookupResolutionContext $ctx, AuditRun $run): void
    {
        if ([] === $branchKeys) {
            $run->problems[] = \sprintf('%s:%d: icon variable "%s" has no statically verifiable lucide: literals', $run->templatePath, $line, $varName);

            return;
        }
        foreach ($branchKeys as $branchKey) {
            self::validateKey($branchKey, $varName, $line, $ctx, $run);
        }
    }
}
