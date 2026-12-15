<?php

namespace App\UXor\DataTable;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/**
 * Normalizes untrusted search, filter, and sort values against a table's declared columns and filters.
 */
#[Exclude]
final class TableQueryCriteriaNormalizer
{
    /**
     * @param array{search?: mixed, filters?: mixed, sort?: mixed, direction?: mixed, page?: mixed, pageSize?: mixed} $values
     */
    public static function normalize(array $values, AbstractDataTable $table): TableQueryCriteria
    {
        $search = \is_string($values['search'] ?? null) ? trim($values['search']) : '';
        $search = mb_substr($search, 0, TableQuery::SEARCH_MAX_LENGTH);

        $filters = self::normalizeFilters($values['filters'] ?? null, $table);
        [$sort, $sortField, $direction] = TableQuerySortNormalizer::normalize($values['sort'] ?? null, $values['direction'] ?? null, $table);

        return new TableQueryCriteria($search, $filters, $sort, $sortField, $direction);
    }

    /** @return array<string, string> */
    private static function normalizeFilters(mixed $rawFilters, AbstractDataTable $table): array
    {
        $filters = [];
        $given = \is_array($rawFilters) ? $rawFilters : [];
        foreach ($table->filters() as $filter) {
            $value = $given[$filter->key] ?? null;
            if ((\is_string($value) || \is_int($value)) && \array_key_exists((string) $value, $filter->choices)) {
                $filters[$filter->key] = (string) $value;
            }
        }

        return $filters;
    }
}
