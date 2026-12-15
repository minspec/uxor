<?php

namespace App\Form;

use Symfony\Component\Form\AbstractType;
use Symfony\Component\Form\Extension\Core\Type\PasswordType;
use Symfony\Component\Form\FormBuilderInterface;
use Symfony\Component\Validator\Constraints as Assert;

/**
 * Sample password reset form used by the `reset-password` block preview.
 *
 * @extends AbstractType<array<string, mixed>>
 */
final class ResetPasswordType extends AbstractType
{
    public function buildForm(FormBuilderInterface $builder, array $options): void
    {
        $builder
            ->add('plainPassword', PasswordType::class, [
                'label' => 'New password',
                'help' => 'Use at least 12 characters.',
                'attr' => ['autocomplete' => 'new-password'],
                'constraints' => [new Assert\NotBlank(), new Assert\Length(min: 12)],
            ])
            ->add('confirmPassword', PasswordType::class, [
                'label' => 'Confirm new password',
                'attr' => ['autocomplete' => 'new-password'],
                'constraints' => [new Assert\NotBlank()],
            ]);
    }
}
