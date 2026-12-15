<?php

namespace App\Form;

use Symfony\Component\Form\AbstractType;
use Symfony\Component\Form\Extension\Core\Type\CheckboxType;
use Symfony\Component\Form\Extension\Core\Type\ChoiceType;
use Symfony\Component\Form\Extension\Core\Type\TextareaType;
use Symfony\Component\Form\Extension\Core\Type\TextType;
use Symfony\Component\Form\FormBuilderInterface;
use Symfony\Component\Validator\Constraints as Assert;

/**
 * Sample create/edit form used by the `form-page` block preview.
 *
 * @extends AbstractType<array<string, mixed>>
 */
final class ResourceFormType extends AbstractType
{
    public function buildForm(FormBuilderInterface $builder, array $options): void
    {
        $builder
            ->add('name', TextType::class, [
                'label' => 'Project name',
                'constraints' => [new Assert\NotBlank()],
            ])
            ->add('visibility', ChoiceType::class, [
                'label' => 'Visibility',
                'choices' => [
                    'Private — team members only' => 'private',
                    'Internal — anyone in organization' => 'internal',
                    'Public — read-only catalog' => 'public',
                ],
            ])
            ->add('description', TextareaType::class, [
                'required' => false,
                'help' => 'Shown on the workspace overview.',
            ])
            ->add('notifications', CheckboxType::class, [
                'label' => 'Notify collaborators on deployment',
                'required' => false,
            ]);
    }
}
