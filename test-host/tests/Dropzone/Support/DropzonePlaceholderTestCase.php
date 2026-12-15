<?php

declare(strict_types=1);

namespace App\Tests\Dropzone\Support;

use App\Tests\Support\HostServices;
use Symfony\Bundle\FrameworkBundle\Test\KernelTestCase;
use Symfony\Component\DomCrawler\Crawler;
use Symfony\Component\Form\AbstractType;
use Symfony\Component\Form\AbstractTypeExtension;
use Symfony\Component\Form\FormFactory;
use Symfony\Component\Form\FormFactoryInterface;
use Symfony\Component\Form\FormInterface;
use Symfony\Component\Form\FormRegistry;
use Symfony\Component\Form\FormView;
use Symfony\Component\Form\PreloadedExtension;
use Symfony\Component\Form\ResolvedFormTypeFactory;
use Symfony\UX\Dropzone\Form\DropzoneType;
use Symfony\UX\TwigComponent\Test\InteractsWithTwigComponents;

abstract class DropzonePlaceholderTestCase extends KernelTestCase
{
    use HostServices;
    use InteractsWithTwigComponents;

    protected const DEFAULT_PHRASE = 'Drag and drop or browse';

    /**
     * The text of the box's main lines: its lines before a pick, but the hint and the reselect note.
     *
     * @return list<string>
     */
    protected function mainLines(Crawler $zone): array
    {
        $box = $zone->filter('[data-symfony--ux-dropzone--dropzone-target="placeholder"]');
        self::assertCount(1, $box, 'one box before a pick');

        return array_values(array_filter(
            $box->filter('p')->each(static fn (Crawler $line): ?string => preg_match('/_(?:hint|reselect)$/', (string) $line->attr('id')) ? null : trim($line->text())),
            static fn (?string $text): bool => null !== $text,
        ));
    }

    /**
     * The test host's form factory with the app's own DropzoneType extensions after the container's (the kit's among them)
     * and the app's own types.
     *
     * @param list<AbstractTypeExtension> $extensions
     * @param list<AbstractType<mixed>>   $types
     */
    protected function factoryWith(array $extensions, array $types): FormFactoryInterface
    {
        $preloaded = new PreloadedExtension($types, [] === $extensions ? [] : [DropzoneType::class => $extensions]);

        return new FormFactory(new FormRegistry([self::hostFormExtension(), $preloaded], new ResolvedFormTypeFactory()));
    }

    /**
     * What the app's extension saw for one field, which it must have seen.
     *
     * @param \ArrayObject<string, array{placeholder: mixed, attr: mixed}> $seen
     *
     * @return array{placeholder: mixed, attr: mixed}
     */
    protected static function sawFor(\ArrayObject $seen, string $name): array
    {
        $entry = $seen[$name] ?? null;
        self::assertNotNull($entry, "the app's extension built the view of {$name}");

        return $entry;
    }

    /** @return \ArrayObject<string, array{placeholder: mixed, attr: mixed}> what the app's extension saw, per field */
    protected static function seen(): \ArrayObject
    {
        return new \ArrayObject();
    }

    /**
     * @param array<string, mixed>                                           $options
     * @param class-string<\Symfony\Component\Form\FormTypeInterface<mixed>> $type
     */
    protected function renderField(array $options, ?FormFactoryInterface $factory = null, string $name = 'upload', string $type = DropzoneType::class): Crawler
    {
        $form = ($factory ?? self::hostFormFactory())->createNamed($name, $type, null, $options);

        return new Crawler(self::hostTwig()->createTemplate('{{ form_widget(form) }}')->render(['form' => $form->createView()]));
    }

    /**
     * The test host's form factory with an app's own DropzoneType extension added before or after the extensions the
     * container registers (the kit's among them); it records the options it sees per field and adds `data-app`.
     *
     * @param \ArrayObject<string, array{placeholder: mixed, attr: mixed}> $seen
     */
    protected function factoryWithAppExtension(\ArrayObject $seen, bool $appFirst): FormFactoryInterface
    {
        $app = new class($seen) extends AbstractTypeExtension {
            /** @param \ArrayObject<string, array{placeholder: mixed, attr: mixed}> $seen */
            public function __construct(private readonly \ArrayObject $seen)
            {
            }

            public static function getExtendedTypes(): iterable
            {
                return [DropzoneType::class];
            }

            public function buildView(FormView $view, FormInterface $form, array $options): void
            {
                $this->seen[$form->getName()] = ['placeholder' => $options['placeholder'], 'attr' => $options['attr']];
                $attr = \is_array($view->vars['attr'] ?? null) ? $view->vars['attr'] : [];
                $attr['data-app'] = 'kept';
                $view->vars['attr'] = $attr;
            }
        };
        $container = self::hostFormExtension();
        $preloaded = new PreloadedExtension([], [DropzoneType::class => [$app]]);

        return new FormFactory(new FormRegistry($appFirst ? [$preloaded, $container] : [$container, $preloaded], new ResolvedFormTypeFactory()));
    }
}
