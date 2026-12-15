<?php

declare(strict_types=1);

namespace App\Tests\Live\Support;

use App\DataTable\LiveOrdersTable;
use PHPUnit\Framework\Assert;
use Symfony\UX\LiveComponent\Test\TestLiveComponent;

final class OrdersTableHelper
{
    public static function state(TestLiveComponent $component): LiveOrdersTable
    {
        $table = $component->component();
        Assert::assertInstanceOf(LiveOrdersTable::class, $table);

        return $table;
    }
}
