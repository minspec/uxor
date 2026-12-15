<?php

namespace App\UXor\DataTable;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/**
 * Builds RFC 3986 table state URLs preserving unrelated query parameters and other tables' prefixes.
 */
#[Exclude]
final class TableUrlBuilder
{
    /**
     * @param array<int|string, mixed> $currentQuery
     * @param array{search?: string, sort?: string, direction?: string, page?: int, pageSize?: int} $changes
     */
    public static function build(
        AbstractDataTable $table,
        TableQuery $query,
        string $path,
        array $currentQuery,
        array $changes = [],
    ): string {
        $state = [
            'search' => $query->search,
            'filters' => $query->filters,
            'sort' => $query->sort,
            'direction' => $query->direction,
            'page' => \array_key_exists('page', $changes) ? $changes['page'] : 1,
            'pageSize' => $query->pageSize,
        ];
        unset($changes['page']);
        $state = array_replace($state, $changes);

        if (null === $state['sort']) {
            $state['direction'] = null;
        }

        $defaults = [
            'page' => 1,
            'pageSize' => $table->pageSizes()[0],
            'search' => '',
            'filters' => [],
            'sort' => null,
            'direction' => null,
        ];
        $parameters = [];
        foreach (AbstractDataTable::PARAMETERS as $name => $parameter) {
            $value = $state[$name];
            if (null !== $value && $value !== $defaults[$name]) {
                $parameters[$parameter] = $value;
            }
        }

        $merged = self::mergeParameters($currentQuery, $table->paramPrefix(), $parameters);
        $queryString = self::encodeQuery($merged);

        return $path.('' === $queryString ? '' : '?'.$queryString);
    }

    /**
     * @param array<int|string, mixed> $query
     */
    public static function encodeQuery(array $query): string
    {
        return http_build_query($query, '', '&', \PHP_QUERY_RFC3986);
    }

    /**
     * @param array<int|string, mixed> $currentQuery
     * @param array<string, mixed> $parameters
     * @return array<int|string, mixed>
     */
    private static function mergeParameters(array $currentQuery, string $prefix, array $parameters): array
    {
        if ('' === $prefix) {
            return array_diff_key($currentQuery, array_flip(AbstractDataTable::PARAMETERS)) + $parameters;
        }
        unset($currentQuery[$prefix]);
        if ([] !== $parameters) {
            $currentQuery[$prefix] = $parameters;
        }

        return $currentQuery;
    }
}
