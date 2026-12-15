<?php

declare(strict_types=1);

namespace Symfony\Bundle\FrameworkBundle\Controller;

use Symfony\Component\Form\FormBuilderInterface;
use Symfony\Component\Form\FormInterface;
use Symfony\Component\Form\FormTypeInterface;

abstract class AbstractController
{
    /**
     * @template TData
     *
     * @param class-string<FormTypeInterface<TData>> $type
     * @param TData|null                             $data
     * @param array<string, mixed>                   $options
     *
     * @return ($data is null ? FormInterface<null|TData> : FormInterface<TData>)
     */
    protected function createForm(string $type, mixed $data = null, array $options = []): FormInterface
    {
        throw new \BadMethodCallException();
    }

    /**
     * @template TData
     *
     * @param TData                $data
     * @param array<string, mixed> $options
     *
     * @return FormBuilderInterface<TData>
     */
    protected function createFormBuilder(mixed $data = null, array $options = []): FormBuilderInterface
    {
        throw new \BadMethodCallException();
    }
}
