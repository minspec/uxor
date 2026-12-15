<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * SSA variable version keys and alias canonicalization.
 *
 * @phpstan-import-type VersionMap from TwigAstContractAnalyzer
 * @phpstan-import-type VersionBindings from TwigAstContractAnalyzer
 */
final class BindingTracker
{
    /** @param VersionMap $versions */
    public static function varKey(string $varName, array $versions): string
    {
        return $varName.'#'.($versions[$varName] ?? 0);
    }

    /** @param VersionBindings $versionBindings */
    public static function canonicalVarKey(string $key, array $versionBindings): string
    {
        /** @var array<string, true> $visited */
        $visited = [];
        $current = $key;
        while (isset($versionBindings[$current]) && !isset($visited[$current])) {
            $visited[$current] = true;
            $binding = $versionBindings[$current];
            if ('expr' !== $binding['kind']) {
                break;
            }
            $aliasName = AstNodeHelper::variableName($binding['expr']);
            if (null === $aliasName) {
                break;
            }
            $current = self::varKey($aliasName, $binding['versions']);
        }

        return $current;
    }
}
