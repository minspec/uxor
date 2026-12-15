<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Merges SSA exit version maps across control-flow branches, synthesizing phi nodes where versions diverge.
 *
 * @phpstan-import-type VersionMap from TwigAstContractAnalyzer
 */
final class VersionMerger
{
    /**
     * @param VersionMap $entryVersions
     * @param list<VersionMap> $exitVersionMaps
     * @return VersionMap
     */
    public static function mergeBranchVersions(array $entryVersions, array $exitVersionMaps, AuditRun $run): array
    {
        if ([] === $exitVersionMaps) {
            return $entryVersions;
        }
        $allVarNames = array_keys(array_merge($entryVersions, ...$exitVersionMaps));
        /** @var VersionMap $merged */
        $merged = [];
        foreach ($allVarNames as $varName) {
            self::mergeSingleVariable($varName, $exitVersionMaps, $merged, $run);
        }

        return $merged;
    }

    /**
     * @param list<VersionMap> $exitVersionMaps
     * @param VersionMap $merged
     */
    private static function mergeSingleVariable(string $varName, array $exitVersionMaps, array &$merged, AuditRun $run): void
    {
        $versions = array_values(array_unique(array_map(
            static fn (array $map): int => $map[$varName] ?? 0,
            $exitVersionMaps,
        )));
        if (1 === \count($versions)) {
            if (0 !== $versions[0]) {
                $merged[$varName] = $versions[0];
            }

            return;
        }
        $mergedVersion = $run->allocateVersion();
        $merged[$varName] = $mergedVersion;
        $phiKeys = array_map(static fn (int $v): string => $varName.'#'.$v, $versions);
        $run->versionBindings[$varName.'#'.$mergedVersion] = ['kind' => 'phi', 'keys' => $phiKeys];
    }
}
