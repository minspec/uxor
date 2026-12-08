<?php

namespace App\Twig\Lab;

use Symfony\UX\LiveComponent\Attribute\AsLiveComponent;
use Symfony\UX\LiveComponent\Attribute\LiveAction;
use Symfony\UX\LiveComponent\Attribute\LiveProp;
use Symfony\UX\LiveComponent\DefaultActionTrait;

/**
 * The seven interactive primitives inside a Live Component that re-renders and updates server props.
 */
#[AsLiveComponent]
final class LivePrimitives
{
    use DefaultActionTrait;

    #[LiveProp]
    public int $renders = 0;

    #[LiveProp]
    public string $period = '30d';

    #[LiveProp]
    public int $step = 2;

    #[LiveAction]
    public function rerender(): void
    {
        ++$this->renders;
    }

    #[LiveAction]
    public function setServerState(): void
    {
        ++$this->renders;
        $this->period = '90d';
        $this->step = 3;
    }
}
