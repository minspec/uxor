<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\OpenTag;
use App\Tests\Contract\TwigAstContractAnalyzer;
use Twig\Node\ModuleNode;

/**
 * Per-branch traversal state. Call fork() before exploring independent control-flow paths so branches stay isolated.
 *
 * @phpstan-import-type VersionMap from TwigAstContractAnalyzer
 * @phpstan-import-type Assumption from TwigAstContractAnalyzer
 * @phpstan-import-type FormContext from TwigAstContractAnalyzer
 */
final class BranchState
{
    /** @var VersionMap */
    public array $versions = [];

    /** @var list<Assumption> */
    public array $assumptions = [];

    /** @var list<FormContext> */
    public array $formStack = [];

    public ?OpenTag $openTag = null;

    /** @var array<int|string, ModuleNode> */
    public array $embeddedByIndex = [];

    public ModuleVisitTracker $visited;

    public function __construct(
        public ModuleNode $currentModule,
    ) {
        $this->visited = new ModuleVisitTracker();
    }

    public function __clone(): void
    {
        if (null !== $this->openTag) {
            $this->openTag = clone $this->openTag;
        }
    }

    public function fork(): self
    {
        return clone $this;
    }

    public function forModule(ModuleNode $module): self
    {
        $child = clone $this;
        $child->currentModule = $module;
        $child->openTag = null;
        $child->visited = new ModuleVisitTracker();

        return $child;
    }
}
