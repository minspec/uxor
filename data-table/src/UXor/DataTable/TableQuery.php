<?php

namespace App\UXor\DataTable;

/**
 * What a data table asks its countRows() and loadRows() for, already checked: values from a URL or a Live request
 * never reach the query unchecked. The sort is a declared sortable column (its server field in $sortField), every
 * filter value is one of its choices, the page size one of the table's page sizes, and the page at least 1 and at
 * most maxPage: its offset stays below the table's maxRows(), so no request makes the loader skip more rows.
 */
final class TableQuery
{
    public const SEARCH_MAX_LENGTH = 100;

    public readonly string $search;

    /** @var array<string, string> filter key => chosen value */
    public readonly array $filters;

    public readonly ?string $sort;

    public readonly ?string $sortField;

    public readonly string $direction;

    public readonly int $page;

    public readonly int $pageSize;

    public readonly int $maxPage;

    private function __construct(TableQueryCriteria $criteria, TableQueryPaging $paging)
    {
        $this->search = $criteria->search;
        $this->filters = $criteria->filters;
        $this->sort = $criteria->sort;
        $this->sortField = $criteria->sortField;
        $this->direction = $criteria->direction;
        $this->page = $paging->page;
        $this->pageSize = $paging->pageSize;
        $this->maxPage = $paging->maxPage;
    }

    /**
     * Builds a query from untrusted values: anything invalid falls back to the table's default.
     *
     * @param array{search?: mixed, filters?: mixed, sort?: mixed, direction?: mixed, page?: mixed, pageSize?: mixed} $values
     */
    public static function fromValues(array $values, AbstractDataTable $table): self
    {
        return new self(
            TableQueryCriteriaNormalizer::normalize($values, $table),
            TableQueryPagingNormalizer::normalize($values, $table),
        );
    }

    public function withPage(int $page): self
    {
        return new self(
            new TableQueryCriteria($this->search, $this->filters, $this->sort, $this->sortField, $this->direction),
            new TableQueryPaging(max(1, min($page, $this->maxPage)), $this->pageSize, $this->maxPage),
        );
    }

    /**
     * The first row of the page, counted from 0: what an SQL OFFSET takes. Always below the table's maxRows().
     */
    public function offset(): int
    {
        return ($this->page - 1) * $this->pageSize;
    }
}
