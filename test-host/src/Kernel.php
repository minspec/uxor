<?php

namespace App;

use Symfony\Bundle\FrameworkBundle\Kernel\MicroKernelTrait;
use Symfony\Component\HttpKernel\Kernel as BaseKernel;

class Kernel extends BaseKernel
{
    use MicroKernelTrait;

    /**
     * The dynamic test host compiles README examples as Twig and exposes development-only lab routes. It is
     * strictly for local development and CI tests; the public documentation website lives in website/ and publishes
     * as a static export.
     */
    public function boot(): void
    {
        if ('prod' === $this->environment) {
            throw new \LogicException('The dynamic UXor test host is development-only and never runs in prod. Publish the static export from website/ instead.');
        }

        parent::boot();
    }
}
