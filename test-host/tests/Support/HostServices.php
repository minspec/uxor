<?php

declare(strict_types=1);

namespace App\Tests\Support;

use Symfony\Component\DependencyInjection\ContainerInterface;
use Symfony\Component\Form\FormFactoryInterface;
use Twig\Environment;

trait HostServices
{
    abstract protected static function getContainer(): ContainerInterface;

    private static function hostTwig(): Environment
    {
        return self::hostService(Environment::class, 'twig');
    }

    private static function hostFormFactory(): FormFactoryInterface
    {
        return self::hostService(FormFactoryInterface::class, 'form.factory');
    }

    /**
     * @template T of object
     * @param class-string<T> $type
     *
     * @return T
     */
    private static function hostService(string $type, ?string $id = null): object
    {
        $id ??= $type;
        $service = self::getContainer()->get($id);
        if (!$service instanceof $type) {
            throw new \LogicException(\sprintf(
                'Service "%s" expected %s, got %s.',
                $id,
                $type,
                get_debug_type($service),
            ));
        }

        return $service;
    }
}
