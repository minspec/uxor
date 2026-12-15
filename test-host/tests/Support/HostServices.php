<?php

declare(strict_types=1);

namespace App\Tests\Support;

use Symfony\Component\DependencyInjection\ContainerInterface;
use Symfony\Component\Form\FormExtensionInterface;
use Symfony\Component\Form\FormFactoryInterface;
use Symfony\Component\HttpFoundation\RequestStack;
use Symfony\Component\Routing\RouterInterface;
use Twig\Environment;
use UXor\Kit\KitReader;

trait HostServices
{
    abstract protected static function getContainer(): ContainerInterface;

    protected static function hostTwig(): Environment
    {
        $twig = self::getContainer()->get('twig');
        self::checkHostService($twig, Environment::class);

        return $twig;
    }

    protected static function hostFormFactory(): FormFactoryInterface
    {
        $factory = self::getContainer()->get('form.factory');
        self::checkHostService($factory, FormFactoryInterface::class);

        return $factory;
    }

    protected static function hostFormExtension(): FormExtensionInterface
    {
        $extension = self::getContainer()->get('form.extension');
        self::checkHostService($extension, FormExtensionInterface::class);

        return $extension;
    }

    protected static function hostRouter(): RouterInterface
    {
        $router = self::getContainer()->get('router');
        self::checkHostService($router, RouterInterface::class);

        return $router;
    }

    protected static function hostRequestStack(): RequestStack
    {
        $stack = self::getContainer()->get('request_stack');
        self::checkHostService($stack, RequestStack::class);

        return $stack;
    }

    protected static function hostKitReader(): KitReader
    {
        $reader = self::getContainer()->get(KitReader::class);
        self::checkHostService($reader, KitReader::class);

        return $reader;
    }

    /**
     * PHPStan resolves literal IDs from the Symfony container. Mago needs
     * the type established by the runtime check.
     *
     * @template T of object
     * @param class-string<T> $type
     * @mago-assert T $service
     */
    protected static function checkHostService(?object $service, string $type): void
    {
        if (!$service instanceof $type) {
            throw new \LogicException(\sprintf('Expected service %s, got %s.', $type, get_debug_type($service)));
        }
    }
}
