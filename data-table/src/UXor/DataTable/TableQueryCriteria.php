<?php

namespace App\UXor\DataTable;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/**
 * Validated search, filter, and sort values used to construct a {@see TableQuery}.
 */
#[Exclude]
final readonly class TableQueryCriteria
{
    /**
     * @param array<string, string> $filters filter key => chosen value
     */
    public function __construct(
        public string $search,
        public array $filters,
        public ?string $sort,
        public ?string $sortField,
        public string $direction,
    ) {
    }
}
