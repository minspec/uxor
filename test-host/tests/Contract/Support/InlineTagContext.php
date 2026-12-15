<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\ModuleNode;

/**
 * Context passed while collecting inline start-tag attribute branches.
 *
 * @phpstan-import-type VersionMap from TwigAstContractAnalyzer
 * @phpstan-import-type Assumption from TwigAstContractAnalyzer
 */
final readonly class InlineTagContext
{
    /**
     * @param VersionMap $versions
     * @param list<Assumption> $assumptions
     */
    public function __construct(
        public ModuleNode $currentModule,
        public array $versions,
        public array $assumptions,
        public bool $precedingEndsMidWord,
    ) {}

    /**
     * @param VersionMap $versions
     * @param list<Assumption> $assumptions
     */
    public function withScope(array $versions, array $assumptions): self
    {
        return new self($this->currentModule, $versions, $assumptions, $this->precedingEndsMidWord);
    }
}
