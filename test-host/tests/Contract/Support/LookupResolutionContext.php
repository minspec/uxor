<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Immutable context passed while statically resolving component names and icon expressions.
 *
 * @phpstan-import-type VersionMap from TwigAstContractAnalyzer
 * @phpstan-import-type VersionBindings from TwigAstContractAnalyzer
 * @phpstan-import-type Assumption from TwigAstContractAnalyzer
 */
final readonly class LookupResolutionContext
{
    /**
     * @param VersionMap $versions
     * @param VersionBindings $versionBindings
     * @param list<Assumption> $assumptions
     * @param array<string, true> $visitedKeys
     */
    public function __construct(
        public array $versions,
        public array $versionBindings,
        public array $assumptions,
        public bool $nonNullGuarded = false,
        public array $visitedKeys = [],
    ) {
    }

    public static function fromBranch(BranchState $branch, AuditRun $run): self
    {
        return new self($branch->versions, $run->versionBindings, $branch->assumptions);
    }

    /** @param VersionMap $versions */
    public function withVersions(array $versions): self
    {
        return new self($versions, $this->versionBindings, $this->assumptions, $this->nonNullGuarded, $this->visitedKeys);
    }

    public function withNonNullGuarded(bool $guarded): self
    {
        return new self($this->versions, $this->versionBindings, $this->assumptions, $guarded, $this->visitedKeys);
    }

    public function withVisitedKey(string $key): self
    {
        $visited = $this->visitedKeys;
        $visited[$key] = true;

        return new self($this->versions, $this->versionBindings, $this->assumptions, $this->nonNullGuarded, $visited);
    }
}
