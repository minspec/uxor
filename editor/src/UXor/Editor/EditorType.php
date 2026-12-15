<?php

declare(strict_types=1);

namespace App\UXor\Editor;

use Symfony\Component\Form\AbstractType;
use Symfony\Component\Form\CallbackTransformer;
use Symfony\Component\Form\Exception\TransformationFailedException;
use Symfony\Component\Form\Extension\Core\Type\TextareaType;
use Symfony\Component\Form\FormBuilderInterface;
use Symfony\Component\Form\FormInterface;
use Symfony\Component\Form\FormView;
use Symfony\Component\OptionsResolver\OptionsResolver;

/**
 * A rich text field: the `editor` recipe's `Editor`, through the form theme. Its data is HTML sanitized with
 * {@see EditorHtmlPolicy} on every submit, or null when the text is empty (so `NotBlank` works). Longer than
 * `max_bytes` bytes of HTML or `max_chars` characters of text, the field gets an error and keeps its data: nothing is
 * cut.
 *
 * @extends AbstractType<string|null>
 */
final class EditorType extends AbstractType
{
    public function __construct(
        private readonly EditorHtmlPolicy $policy,
    ) {}

    public function buildForm(FormBuilderInterface $builder, array $options): void
    {
        // Symfony has resolved the types declared in configureOptions().
        /** @var array{max_bytes: int, max_chars: int, max_bytes_message: string, max_chars_message: string, ...} $options */
        $maxBytes = $options['max_bytes'];
        $maxChars = $options['max_chars'];
        $bytesMessage = $options['max_bytes_message'];
        $charsMessage = $options['max_chars_message'];

        $builder->addModelTransformer(new CallbackTransformer(
            fn(?string $html): string => null === $html ? '' : $this->policy->sanitize($html),
            function (?string $html) use ($maxBytes, $maxChars, $bytesMessage, $charsMessage): ?string {
                if (null === $html || '' === $html) {
                    return null;
                }
                if (\strlen($html) > $maxBytes) {
                    throw new TransformationFailedException('Too many bytes of HTML.', 0, null, $bytesMessage, [
                        '{{ limit }}' => $maxBytes,
                    ]);
                }
                $clean = $this->policy->sanitize($html);
                if (EditorHtmlPolicy::textLength($clean) > $maxChars) {
                    throw new TransformationFailedException('Too many characters.', 0, null, $charsMessage, [
                        '{{ limit }}' => $maxChars,
                    ]);
                }

                return '' === $clean ? null : $clean;
            },
        ));
    }

    public function buildView(FormView $view, FormInterface $form, array $options): void
    {
        /** @var array{max_chars: int, attr: array<array-key, mixed>, ...} $options */
        $view->vars['max_chars'] = $options['max_chars'];
        $view->vars['placeholder'] = $options['attr']['placeholder'] ?? null;
    }

    public function finishView(FormView $view, FormInterface $form, array $options): void
    {
        // The editable element names its label by ID. Symfony has initialized the field ID and label attributes.
        /** @var string $id */
        $id = $view->vars['id'];
        /** @var array<array-key, mixed> $label */
        $label = $view->vars['label_attr'];
        $label['id'] ??= $id . '_label';
        $view->vars['label_attr'] = $label;
    }

    public function configureOptions(OptionsResolver $resolver): void
    {
        $resolver->setDefaults([
            'max_bytes' => EditorHtmlPolicy::MAX_BYTES,
            'max_chars' => EditorHtmlPolicy::MAX_CHARS,
            'max_bytes_message' => 'This text is too long: it holds more than {{ limit }} bytes of formatting and text.',
            'max_chars_message' => 'This text is too long: it holds more than {{ limit }} characters.',
        ]);
        $resolver->setAllowedTypes('max_bytes', 'int');
        // longer input could not be sanitized whole
        $resolver->setAllowedValues(
            'max_bytes',
            static fn(int $bytes): bool => $bytes > 0 && $bytes <= EditorHtmlPolicy::MAX_INPUT_BYTES,
        );
        $resolver->setAllowedTypes('max_chars', 'int');
        $resolver->setAllowedTypes('max_bytes_message', 'string');
        $resolver->setAllowedTypes('max_chars_message', 'string');
    }

    public function getParent(): string
    {
        return TextareaType::class;
    }

    public function getBlockPrefix(): string
    {
        return 'uxor_editor';
    }
}
