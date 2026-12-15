<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Immutable proof-query context passed through propositional non-null guard evaluation.
 *
 * @phpstan-import-type VersionMap from TwigAstContractAnalyzer
 * @phpstan-import-type VersionBindings from TwigAstContractAnalyzer
 */
final readonly class GuardQuery
{
    /**
     * @param VersionMap $exprVersions
     * @param VersionBindings $versionBindings
     * @param array<string, true> $visitedKeys
     */
    public function __construct(
        public array $exprVersions,
        public TargetIdentity $target,
        public array $versionBindings,
        public array $visitedKeys = [],
    ) {}

    /** @param VersionMap $versions */
    public function withVisited(string $key, array $versions): self
    {
        $visited = $this->visitedKeys;
        $visited[$key] = true;

        return new self($versions, $this->target, $this->versionBindings, $visited);
    }
}
