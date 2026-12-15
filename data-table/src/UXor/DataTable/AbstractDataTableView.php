<?php

namespace App\UXor\DataTable;

/**
 * Shared read-only pagination metrics and page-window calculation for {@see DataTableView}.
 */
abstract class AbstractDataTableView
{
    public function __construct(
        public readonly AbstractDataTable $table,
        public readonly TableQuery $query,
        public readonly TableResult $result,
    ) {
    }

    /**
     * The pages that can be visited: those starting within the table's maxRows().
     */
    public function pageCount(): int
    {
        return min(max(1, (int) ceil($this->result->total / $this->query->pageSize)), $this->query->maxPage);
    }

    /**
     * Whether more rows match than can be paged through (the table's maxRows()): a search or a filter narrows them.
     */
    public function isCapped(): bool
    {
        return $this->result->total > $this->table->maxRows();
    }

    /**
     * The position of the page's first row, counted from 1 (0 when there are no rows).
     */
    public function from(): int
    {
        return 0 === $this->result->total ? 0 : $this->query->offset() + 1;
    }

    public function to(): int
    {
        return min($this->result->total, $this->query->offset() + \count($this->result->rows));
    }

    /**
     * The page numbers to link, null where pages are left out: 1 … 4 5 [6] 7 8 … 20.
     *
     * @return list<int|null>
     */
    public function pageWindow(): array
    {
        $count = $this->pageCount();
        $current = $this->query->page;
        if ($count <= 7) {
            return range(1, $count);
        }
        $start = max(2, min($current - 2, $count - 5));
        $end = min($count - 1, max($current + 2, 6));
        $window = [1];
        if ($start > 2) {
            $window[] = null;
        }
        array_push($window, ...range($start, $end));
        if ($end < $count - 1) {
            $window[] = null;
        }
        $window[] = $count;

        return $window;
    }

    /**
     * Whether the rows are narrowed by a search or a filter.
     */
    public function isFiltered(): bool
    {
        return '' !== $this->query->search || [] !== $this->query->filters;
    }
}
