<?php

declare(strict_types=1);

namespace App\Tests\Editor;

use App\UXor\Editor\EditorHtmlPolicy;
use App\UXor\Editor\EditorType;
use App\UXor\MarkdownEditor\MarkdownType;
use PHPUnit\Framework\Attributes\DataProvider;
use PHPUnit\Framework\Attributes\TestWith;
use PHPUnit\Framework\TestCase;
use Symfony\Component\Form\Extension\Core\Type\FormType;
use Symfony\Component\Form\FormFactoryInterface;
use Symfony\Component\Form\Forms;
use Symfony\Component\OptionsResolver\Exception\InvalidOptionsException;

final class EditorOptionsTest extends TestCase
{
    private FormFactoryInterface $factory;

    protected function setUp(): void
    {
        $this->factory = Forms::createFormFactoryBuilder()
            ->addType(new EditorType(new EditorHtmlPolicy()))
            ->addType(new MarkdownType())
            ->getFormFactory();
    }

    /** @return iterable<array{class-string<EditorType|MarkdownType>, string, mixed}> */
    public static function invalidOptions(): iterable
    {
        $invalidLimits = [false, 1.25, null, '2', [], new \stdClass()];
        $invalidMessages = [false, 1.25, null, 2, [], new \stdClass()];
        $cases = [
            'max_bytes' => [...$invalidLimits, 0, -1, \PHP_INT_MAX],
            'max_chars' => $invalidLimits,
            'max_bytes_message' => $invalidMessages,
            'max_chars_message' => $invalidMessages,
            'label_attr' => [false, 1.25, null, 2, 'text', new \stdClass()],
            'attr' => ['text'],
        ];

        foreach ($cases as $option => $values) {
            foreach ($values as $value) {
                yield [EditorType::class, $option, $value];
                yield [MarkdownType::class, $option, $value];
            }
        }
    }

    /** @param class-string<EditorType|MarkdownType> $type */
    #[DataProvider('invalidOptions')]
    public function testInvalidOptionsAreRejectedBeforeSubmission(string $type, string $option, mixed $value): void
    {
        try {
            $this->factory->createNamed('body', $type, options: [$option => $value]);
            self::fail('Accepted an invalid value for ' . $option . '.');
        } catch (InvalidOptionsException $error) {
            self::assertStringContainsString($option, $error->getMessage());
        }
    }

    /** @param class-string<EditorType|MarkdownType> $type */
    #[TestWith([EditorType::class])]
    #[TestWith([MarkdownType::class])]
    public function testEachLimitUsesItsOwnMessageAndParameter(string $type): void
    {
        $defaults = $this->factory->createNamed('body', $type)->getConfig();
        foreach (['max_bytes', 'max_chars'] as $limit) {
            self::assertIsInt($defaults->getOption($limit));
            self::assertIsString($defaults->getOption($limit . '_message'));
            $message = 'Custom ' . $limit . ' {{ limit }}';
            $form = $this->factory->createNamed('body', $type, options: [$limit => 2, $limit . '_message' => $message]);
            $form->submit('abc');

            $failure = $form->getTransformationFailure();
            self::assertNotNull($failure);
            self::assertSame($message, $failure->getInvalidMessage());
            self::assertSame(['{{ limit }}' => 2], $failure->getInvalidMessageParameters());
        }
    }

    #[TestWith([null])]
    #[TestWith(['custom'])]
    public function testEditorLabelUsesTheFieldIdUnlessOverridden(?string $labelId): void
    {
        $options = ['label_attr' => ['class' => 'caption']];
        if (null !== $labelId) {
            $options['label_attr']['id'] = $labelId;
        }

        $root = $this->factory->createNamed('body', EditorType::class, options: $options)->createView();
        $article = $this->factory
            ->createNamedBuilder('article', FormType::class)
            ->add('body', EditorType::class, $options)
            ->getForm()
            ->createView();

        self::assertSame(['class' => 'caption', 'id' => $labelId ?? 'body_label'], $root->vars['label_attr']);
        self::assertSame(
            ['class' => 'caption', 'id' => $labelId ?? 'article_body_label'],
            $article['body']->vars['label_attr'],
        );
    }

    public function testBothViewsExposeTheConfiguredTextAttributes(): void
    {
        $options = ['attr' => ['placeholder' => 'Start writing', 'rows' => 12], 'max_chars' => 21];
        foreach ([EditorType::class, MarkdownType::class] as $type) {
            $view = $this->factory->createNamed('body', $type, options: $options)->createView();
            self::assertSame('Start writing', $view->vars['placeholder']);
            self::assertSame(21, $view->vars['max_chars']);
            self::assertNull($this->factory->createNamed('body', $type)->createView()->vars['placeholder']);
        }
        self::assertSame(
            12,
            $this->factory->createNamed('body', MarkdownType::class, options: $options)->createView()->vars['rows'],
        );
        self::assertSame(8, $this->factory->createNamed('body', MarkdownType::class)->createView()->vars['rows']);
    }
}
