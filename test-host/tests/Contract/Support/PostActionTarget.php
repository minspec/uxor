<?php

declare(strict_types=1);

namespace App\Tests\Contract\Support;

/**
 * Identifies the HTML element and attribute being audited by PostActionValidator.
 */
final readonly class PostActionTarget
{
    public function __construct(
        public int $line,
        public string $subject,
        public string $attrName,
    ) {}
}
