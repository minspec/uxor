<?php

namespace App\Tests\DataTable;

use App\Tests\DataTable\Fixtures\ProductsTable;
use App\UXor\DataTable\TableQuery;
use PHPUnit\Framework\Attributes\DataProvider;
use PHPUnit\Framework\TestCase;

/**
 * What TableQuery::fromValues() makes of untrusted filter and sort values: a filter value is one of its choices, as a
 * string, in the table's filter order; the sort is a sortable column mapped to its server field, and the default sort
 * comes with the default direction.
 */
final class TableQueryFilterSortTest extends TestCase
{
    public function testAFilterKeepsOnlyItsChoicesAsStringsInTheTablesOrder(): void
    {
        $query = TableQuery::fromValues(['filters' => [
            'year' => 2025,              // a number: the choice '2025', as a string
            'unknown' => 'x',            // not a filter of the table
            'status' => 'active',
        ]], new ProductsTable());

        self::assertSame(['status' => 'active', 'year' => '2025'], $query->filters);
    }

    /**
     * @return iterable<string, array{mixed}>
     */
    public static function notAChoice(): iterable
    {
        yield 'a label' => ['Active'];
        yield 'another case' => ['ACTIVE'];
        yield 'spaces around' => [' active'];
        yield 'empty' => [''];
        yield 'a list' => [['active']];
        yield 'a float' => [2024.0];
        yield 'a boolean' => [true];
    }

    #[DataProvider('notAChoice')]
    public function testAFilterValueThatIsNotOneOfItsChoicesIsDropped(mixed $value): void
    {
        $query = TableQuery::fromValues(['filters' => ['status' => $value, 'year' => $value]], new ProductsTable());

        self::assertSame([], $query->filters);
    }

    public function testASortableColumnSortsByItsServerField(): void
    {
        $table = new ProductsTable();

        $byName = TableQuery::fromValues(['sort' => 'name', 'direction' => 'DESC'], $table);
        self::assertSame(['name', 'p.name', 'desc'], [$byName->sort, $byName->sortField, $byName->direction]);

        // sortable() without a field sorts by the key
        $byPrice = TableQuery::fromValues(['sort' => 'price', 'direction' => 'asc'], $table);
        self::assertSame(['price', 'price', 'asc'], [$byPrice->sort, $byPrice->sortField, $byPrice->direction]);
    }

    public function testADirectionThatIsNotAscOrDescIsAsc(): void
    {
        $query = TableQuery::fromValues(['sort' => 'price', 'direction' => 'up'], new ProductsTable());

        self::assertSame(['price', 'asc'], [$query->sort, $query->direction]);
    }

    /**
     * @return iterable<string, array{mixed}>
     */
    public static function notASortableColumn(): iterable
    {
        yield 'no sort' => [null];
        yield 'a column that does not sort' => ['status'];
        yield 'not a column' => ['p.name'];
    }

    #[DataProvider('notASortableColumn')]
    public function testWithoutASortableColumnTheDefaultSortComesWithTheDefaultDirection(mixed $sort): void
    {
        // the direction asked is ignored: it was asked for another column
        $query = TableQuery::fromValues(['sort' => $sort, 'direction' => 'asc'], new ProductsTable(sortedBy: 'name', sortedTowards: 'desc'));

        self::assertSame(['name', 'p.name', 'desc'], [$query->sort, $query->sortField, $query->direction]);
    }

    public function testADefaultSortThatIsNotASortableColumnLeavesTheRowsUnsorted(): void
    {
        $query = TableQuery::fromValues([], new ProductsTable(sortedBy: 'status'));

        self::assertNull($query->sort);
        self::assertNull($query->sortField);
    }
}
