<?php

namespace App\UXor\DataTable;

/**
 * Default configuration hooks for {@see AbstractDataTable} subclasses.
 */
trait DataTableDefaultsTrait
{
    /**
     * @return list<Filter>
     */
    public function filters(): array
    {
        return [];
    }

    /**
     * The page sizes users can choose; the first is the default.
     *
     * @return non-empty-list<positive-int>
     */
    public function pageSizes(): array
    {
        return [10, 25, 50];
    }

    /**
     * How many matching rows can be paged through: no page starts past this many rows, so no request makes the
     * loader skip more. A search or a filter narrows a larger set. Lower it for an expensive query; above some
     * thousands of rows, an SQL OFFSET gets slow, and keyset pagination in the app suits better.
     */
    public function maxRows(): int
    {
        return 10_000;
    }

    /**
     * The key of the sortable column sorting the rows when the URL names none.
     */
    public function defaultSort(): ?string
    {
        return null;
    }

    /**
     * @return 'asc'|'desc'
     */
    public function defaultDirection(): string
    {
        return 'asc';
    }

    /**
     * Groups the table's URL parameters under this name (`?orders[page]=2`), for several tables on one page.
     */
    public function paramPrefix(): string
    {
        return '';
    }
}
