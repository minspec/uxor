<?php

namespace App\UXor\DataTable;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/**
 * Validated page number, page size, and upper page bound used to construct a {@see TableQuery}.
 */
#[Exclude]
final readonly class TableQueryPaging
{
    public function __construct(
        public int $page,
        public int $pageSize,
        public int $maxPage,
    ) {
    }
}
