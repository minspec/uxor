<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

/**
 * Shared context for validating parsed HTML tag combinations against form/CSRF rules.
 */
final class TagValidationContext
{
    public readonly UniqueProblemRecorder $recorder;

    private bool $checked = false;

    public function __construct(
        public readonly int $line,
        public readonly BranchState $branch,
        public readonly AuditRun $run,
    ) {
        $this->recorder = new UniqueProblemRecorder($run);
    }

    public function markChecked(): void
    {
        if (!$this->checked) {
            ++$this->run->checked;
            $this->checked = true;
        }
    }
}
