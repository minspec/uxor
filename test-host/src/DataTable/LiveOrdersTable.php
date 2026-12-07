<?php

namespace App\DataTable;

use App\UXor\DataTableLive\AbstractLiveDataTable;
use Symfony\UX\LiveComponent\Attribute\AsLiveComponent;

/**
 * The test host's Live data table (data-table-live recipe).
 */
#[AsLiveComponent(name: 'OrdersTable', template: 'components/DataTableLive.html.twig')]
final class LiveOrdersTable extends AbstractLiveDataTable
{
    use OrdersTableDefinition;
}
