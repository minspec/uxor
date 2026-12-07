<?php

namespace App\DataTable;

use App\UXor\DataTable\AbstractDataTable;

/**
 * The test host's plain data table (data-table recipe).
 */
final class OrdersTable extends AbstractDataTable
{
    use OrdersTableDefinition;
}
