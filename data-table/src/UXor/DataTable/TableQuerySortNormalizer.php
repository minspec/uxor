<?php

namespace App\UXor\DataTable;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/**
 * Normalizes untrusted sort column and direction values against a table's sortable columns.
 */
#[Exclude]
final class TableQuerySortNormalizer
{
    /** @return array{?string, ?string, string} */
    public static function normalize(mixed $rawSort, mixed $rawDirection, AbstractDataTable $table): array
    {
        $columns = [];
        foreach ($table->columns() as $column) {
            if ($column->isSortable()) {
                $columns[$column->key] = $column;
            }
        }
        $sort = \is_string($rawSort) && isset($columns[$rawSort]) ? $rawSort : null;
        $direction = \is_string($rawDirection) ? strtolower($rawDirection) : null;
        if (null === $sort) {
            $sort = isset($columns[$table->defaultSort() ?? '']) ? $table->defaultSort() : null;
            $direction = $table->defaultDirection();
        }
        $direction = \in_array($direction, ['asc', 'desc'], true) ? $direction : 'asc';

        return [$sort, null === $sort ? null : $columns[$sort]->sortField, $direction];
    }
}
