<?php

namespace App\UXor\DataTable;

use Symfony\Component\DependencyInjection\Attribute\Exclude;

/**
 * Computes prefixed form field names and flattened hidden fields for a DataTable search form.
 */
#[Exclude]
final class TableHiddenFieldsBuilder
{
    public static function fieldName(string $prefix, string $parameter, ?string $key = null): string
    {
        $name = '' === $prefix ? $parameter : $prefix.'['.$parameter.']';

        return null === $key ? $name : $name.'['.$key.']';
    }

    /**
     * @param array<int|string, mixed> $currentQuery
     * @return array<int|string, string>
     */
    public static function build(AbstractDataTable $table, TableQuery $query, array $currentQuery): array
    {
        $prefix = $table->paramPrefix();
        $kept = '' === $prefix ? array_diff_key($currentQuery, array_flip(AbstractDataTable::PARAMETERS)) : $currentQuery;
        unset($kept[$prefix]);

        $fields = [];
        foreach (explode('&', TableUrlBuilder::encodeQuery($kept)) as $pair) {
            if ('' !== $pair) {
                [$name, $value] = array_map('rawurldecode', explode('=', $pair, 2) + [1 => '']);
                $fields[$name] = $value;
            }
        }
        if (null !== $query->sort) {
            $fields[self::fieldName($prefix, 'sort')] = $query->sort;
            $fields[self::fieldName($prefix, 'dir')] = $query->direction;
        }

        return $fields;
    }
}
