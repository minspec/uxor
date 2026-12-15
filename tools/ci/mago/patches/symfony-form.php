<?php

declare(strict_types=1);

namespace Symfony\Component\Form;

use Symfony\Component\Form\Extension\Core\Type\FormType;

/**
 * Type refinement matching phpstan/phpstan-symfony Form stubs so Mago and PHPStan check the same TData contract.
 *
 * @template TData
 */
interface FormTypeInterface
{
    /**
     * @param FormBuilderInterface<TData|null> $builder
     * @param array<string, mixed> $options
     */
    public function buildForm(FormBuilderInterface $builder, array $options): void;

    /**
     * @param FormInterface<TData> $form
     * @param array<string, mixed> $options
     */
    public function buildView(FormView $view, FormInterface $form, array $options): void;

    /**
     * @param FormInterface<TData> $form
     * @param array<string, mixed> $options
     */
    public function finishView(FormView $view, FormInterface $form, array $options): void;
}

/**
 * @template TData
 *
 * @implements FormTypeInterface<TData>
 */
abstract class AbstractType implements FormTypeInterface
{
    /**
     * @param FormBuilderInterface<TData|null> $builder
     * @param array<string, mixed> $options
     */
    public function buildForm(FormBuilderInterface $builder, array $options): void {}

    /**
     * @param FormInterface<TData> $form
     * @param array<string, mixed> $options
     */
    public function buildView(FormView $view, FormInterface $form, array $options): void {}

    /**
     * @param FormInterface<TData> $form
     * @param array<string, mixed> $options
     */
    public function finishView(FormView $view, FormInterface $form, array $options): void {}
}

/**
 * @template TData
 */
interface FormConfigInterface
{
    /**
     * @return TData
     */
    public function getData(): mixed;
}

/**
 * @template TData
 *
 * @extends FormConfigInterface<TData>
 */
interface FormConfigBuilderInterface extends FormConfigInterface
{
}

/**
 * @template TData
 *
 * @extends \Traversable<int, FormBuilderInterface<mixed>>
 * @extends FormConfigBuilderInterface<TData>
 */
interface FormBuilderInterface extends \Traversable, \Countable, FormConfigBuilderInterface
{
    /**
     * @return FormInterface<TData|null>
     */
    public function getForm(): FormInterface;
}

/**
 * @template TData
 *
 * @extends \ArrayAccess<string, FormInterface<mixed>>
 * @extends \Traversable<string, FormInterface<mixed>>
 */
interface FormInterface extends \ArrayAccess, \Traversable, \Countable
{
    /**
     * @param TData $modelData
     */
    public function setData(mixed $modelData): static;

    /**
     * @return TData
     */
    public function getData(): mixed;
}

interface FormFactoryInterface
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
    public function create(string $type = FormType::class, mixed $data = null, array $options = []): FormInterface;

    /**
     * @template TData
     *
     * @param class-string<FormTypeInterface<TData>> $type
     * @param TData|null                             $data
     * @param array<string, mixed>                   $options
     *
     * @return ($data is null ? FormInterface<null|TData> : FormInterface<TData>)
     */
    public function createNamed(string $name, string $type = FormType::class, mixed $data = null, array $options = []): FormInterface;

    /**
     * @template TData
     *
     * @param class-string<FormTypeInterface<TData>> $type
     * @param TData|null                             $data
     * @param array<string, mixed>                   $options
     *
     * @return ($data is null ? FormBuilderInterface<null|TData> : FormBuilderInterface<TData>)
     */
    public function createBuilder(string $type = FormType::class, mixed $data = null, array $options = []): FormBuilderInterface;

    /**
     * @template TData
     *
     * @param class-string<FormTypeInterface<TData>> $type
     * @param TData|null                             $data
     * @param array<string, mixed>                   $options
     *
     * @return ($data is null ? FormBuilderInterface<null|TData> : FormBuilderInterface<TData>)
     */
    public function createNamedBuilder(string $name, string $type = FormType::class, mixed $data = null, array $options = []): FormBuilderInterface;
}
