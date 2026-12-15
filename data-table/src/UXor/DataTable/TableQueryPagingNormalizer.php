<?php

namespace App\UXor\DataTable;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/**
 * Normalizes untrusted page and pageSize values against a table's allowed page sizes and maxRows() cap.
 */
#[Exclude]
final class TableQueryPagingNormalizer
{
    /**
     * @param array{search?: mixed, filters?: mixed, sort?: mixed, direction?: mixed, page?: mixed, pageSize?: mixed} $values
     */
    public static function normalize(array $values, AbstractDataTable $table): TableQueryPaging
    {
        $pageSizes = $table->pageSizes();
        $pageSize = filter_var($values['pageSize'] ?? null, \FILTER_VALIDATE_INT);
        $pageSize = \in_array($pageSize, $pageSizes, true) ? $pageSize : $pageSizes[0];

        $maxRows = $table->maxRows();
        if ($maxRows < 1) {
            throw new \LogicException(\sprintf('%s::maxRows() must be at least 1.', $table::class));
        }

        $maxPage = intdiv($maxRows - 1, $pageSize) + 1;
        $page = filter_var($values['page'] ?? null, \FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
        $page = false === $page ? 1 : min($page, $maxPage);

        return new TableQueryPaging($page, $pageSize, $maxPage);
    }
}
