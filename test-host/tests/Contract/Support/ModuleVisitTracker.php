<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

/**
 * Shared mutable visited-module and visited-block sets for a single ModuleNode traversal.
 */
final class ModuleVisitTracker
{
    /** @var array<int|string, true> */
    public array $visitedEmbedded = [];

    /** @var array<string, true> */
    public array $visitedBlocks = [];
}
