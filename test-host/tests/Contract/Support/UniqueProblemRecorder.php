<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

use App\Tests\Contract\TwigAstContractAnalyzer;

/**
 * Deduplicates problems emitted for one HTML tag across multiple attribute combinations.
 *
 * @phpstan-import-type InlineBranch from TwigAstContractAnalyzer
 */
final class UniqueProblemRecorder
{
    /** @var array<string, true> */
    private array $seen = [];

    public function __construct(
        private readonly AuditRun $run,
    ) {}

    public function record(string $problem): void
    {
        if (!isset($this->seen[$problem])) {
            $this->seen[$problem] = true;
            $this->run->problems[] = $problem;
        }
    }

    /** @param list<string> $problems */
    public function recordAll(array $problems): void
    {
        foreach ($problems as $problem) {
            $this->record($problem);
        }
    }
}
