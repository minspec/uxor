<?php

namespace App\UXor\DataTable;

/**
 * What the DataTable component renders: the table, the checked query, its page of rows, and the URLs of the other
 * states (another sort, page or page size), built from the current URL so its other parameters are kept.
 */
final class DataTableView extends AbstractDataTableView
{
    /**
     * @param array<int|string, mixed> $currentQuery the request's whole query string
     */
    public function __construct(
        AbstractDataTable $table,
        TableQuery $query,
        TableResult $result,
        private readonly string $path,
        private readonly array $currentQuery = [],
    ) {
        parent::__construct($table, $query, $result);
    }

    /**
     * The URL's path, without its query string: where the search form submits to.
     */
    public function path(): string
    {
        return $this->path;
    }

    /**
     * The URL of the table's state after the given changes (`sort`, `direction`, `page`, `pageSize`, `search`).
     * A change other than the page goes back to the first page.
     *
     * @param array{search?: string, sort?: string, direction?: string, page?: int, pageSize?: int} $changes
     */
    public function url(array $changes = []): string
    {
        return TableUrlBuilder::build($this->table, $this->query, $this->path, $this->currentQuery, $changes);
    }

    /**
     * The URL sorting by a column: ascending first, then the other way when it already sorts the rows.
     */
    public function sortUrl(Column $column): string
    {
        $direction = $column->key === $this->query->sort && 'asc' === $this->query->direction ? 'desc' : 'asc';

        return $this->url(['sort' => $column->key, 'direction' => $direction]);
    }

    /**
     * The name of a form field holding one of the table's parameters (`q`, or `orders[q]` with a prefix).
     */
    public function fieldName(string $parameter, ?string $key = null): string
    {
        return TableHiddenFieldsBuilder::fieldName($this->table->paramPrefix(), $parameter, $key);
    }

    /**
     * The hidden fields the search form submits so that it keeps the sort and the URL's other parameters.
     *
     * @return array<int|string, string> field name => value
     */
    public function hiddenFields(): array
    {
        return TableHiddenFieldsBuilder::build($this->table, $this->query, $this->currentQuery);
    }
}
