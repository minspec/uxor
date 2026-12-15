<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\Node;

/**
 * Immutable context threaded through static `|raw` expression expansion.
 *
 * @phpstan-import-type VersionMap from TwigAstContractAnalyzer
 * @phpstan-import-type VersionBindings from TwigAstContractAnalyzer
 * @phpstan-import-type Assumption from TwigAstContractAnalyzer
 */
final readonly class RawExpansionContext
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
        public array $visitedKeys = [],
    ) {}

    public function withAssumption(Node $expr, bool $truthy): self
    {
        return new self(
            $this->versions,
            $this->versionBindings,
            [...$this->assumptions, ['expr' => $expr, 'truthy' => $truthy, 'versions' => $this->versions]],
            $this->visitedKeys,
        );
    }

    /** @param VersionMap $versions */
    public function withVersions(array $versions): self
    {
        return new self($versions, $this->versionBindings, $this->assumptions, $this->visitedKeys);
    }

    /** @param VersionMap $versions */
    public function withVisited(string $key, array $versions): self
    {
        $visited = $this->visitedKeys;
        $visited[$key] = true;

        return new self($versions, $this->versionBindings, $this->assumptions, $visited);
    }
}
