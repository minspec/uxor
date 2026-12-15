<?php

namespace App\Tests\Dropzone;

use App\Tests\Dropzone\Support\DropzonePlaceholderTestCase;
use PHPUnit\Framework\Attributes\DataProvider;
use Symfony\Component\DomCrawler\Crawler;
use Symfony\Component\Form\AbstractType;
use Symfony\Component\Form\AbstractTypeExtension;
use Symfony\Component\Form\Extension\Core\Type\FormType;
use Symfony\Component\OptionsResolver\OptionsResolver;
use Symfony\UX\Dropzone\Form\DropzoneType;

/**
 * Consumer form extensions, multi-field and nested forms, custom child types, manual bookkeeping option overrides,
 * accessible label naming, and component-level `placeholder: false` behavior for Dropzone.
 */
final class DropzonePlaceholderExtensionsTest extends DropzonePlaceholderTestCase
{
    /** @return iterable<string, array{bool}> */
    public static function consumerExtensionOrders(): iterable
    {
        yield "the app's extension before the kit's" => [true];
        yield "the app's extension after the kit's" => [false];
    }

    /**
     * An app's own extension of DropzoneType, registered before or after the kit's: the kit's still works, and the app's
     * sees the options UX Dropzone resolves (the placeholder, the attr) and keeps what it adds to the view.
     */
    #[DataProvider('consumerExtensionOrders')]
    public function testAnAppsOwnExtensionOfDropzoneTypeAndTheKitsWorkSideBySide(bool $appFirst): void
    {
        $seen = self::seen();
        $factory = $this->factoryWithAppExtension($seen, $appFirst);

        $none = $this->mainLines($this->renderField(['placeholder' => false], $factory, 'off'));
        self::assertSame([], $none, 'placeholder false: no main line');
        self::assertFalse(self::sawFor($seen, 'off')['placeholder'], 'the app sees placeholder false as passed');

        $attrOnly = $this->renderField(['attr' => ['accept' => 'image/png']], $factory, 'attr_only');
        self::assertSame([self::DEFAULT_PHRASE], $this->mainLines($attrOnly), 'custom attr, nothing said: the default phrase');
        self::assertFalse(self::sawFor($seen, 'attr_only')['placeholder'], 'the app sees the placeholder UX Dropzone resolves for custom attr');
        self::assertSame(['accept' => 'image/png'], self::sawFor($seen, 'attr_only')['attr'], 'the app sees the attr as given');
        self::assertSame('kept', $attrOnly->filter('input[type="file"]')->attr('data-app'), "what the app adds to the view reaches the input");

        self::assertSame([self::DEFAULT_PHRASE], $this->mainLines($this->renderField([], $factory, 'plain')));
        self::assertSame(self::DEFAULT_PHRASE, self::sawFor($seen, 'plain')['placeholder'], "the app sees UX Dropzone's default phrase");
    }

    /** Several Dropzone fields in one form, and the same form built twice: each field's own choice, every time. */
    public function testEachFieldOfAFormKeepsItsOwnChoiceEveryTimeTheFormIsBuilt(): void
    {
        for ($build = 1; $build <= 2; ++$build) {
            $form = self::hostFormFactory()->createNamedBuilder('upload', FormType::class, null, ['csrf_protection' => false])
                ->add('none', DropzoneType::class, ['placeholder' => false])
                ->add('attr_only', DropzoneType::class, ['attr' => ['accept' => 'image/png']])
                ->add('plain', DropzoneType::class)
                ->add('text', DropzoneType::class, ['placeholder' => 'Drop a photo'])
                ->add('none_again', DropzoneType::class, ['placeholder' => false, 'attr' => ['accept' => 'image/png']])
                ->getForm();
            $view = $form->createView();
            $twig = self::hostTwig()->createTemplate('{{ form_widget(field) }}');
            foreach (['none' => [], 'attr_only' => [self::DEFAULT_PHRASE], 'plain' => [self::DEFAULT_PHRASE], 'text' => ['Drop a photo'], 'none_again' => []] as $name => $lines) {
                self::assertSame($lines, $this->mainLines(new Crawler($twig->render(['field' => $view[$name]]))), "build {$build}, {$name}");
            }
        }
    }

    /** A Dropzone inside a nested form: the same choice as at the top level. */
    public function testADropzoneInANestedFormKeepsItsChoice(): void
    {
        $form = self::hostFormFactory()->createNamedBuilder('outer', FormType::class, null, ['csrf_protection' => false])
            ->add(self::hostFormFactory()->createNamedBuilder('inner', FormType::class)
                ->add('none', DropzoneType::class, ['placeholder' => false])
                ->add('attr_only', DropzoneType::class, ['attr' => ['accept' => 'image/png']]))
            ->getForm();
        $view = $form->createView();
        $twig = self::hostTwig()->createTemplate('{{ form_widget(field) }}');

        self::assertSame([], $this->mainLines(new Crawler($twig->render(['field' => $view['inner']['none']]))));
        self::assertSame([self::DEFAULT_PHRASE], $this->mainLines(new Crawler($twig->render(['field' => $view['inner']['attr_only']]))));
    }

    /** A type of the app's whose parent is DropzoneType: the kit's extension applies to it too. */
    public function testATypeWhoseParentIsDropzoneTypeKeepsTheChoice(): void
    {
        $type = new /** @extends AbstractType<mixed> */ class extends AbstractType {
            public function getParent(): string
            {
                return DropzoneType::class;
            }
        };
        $factory = $this->factoryWith([], [$type]);

        self::assertSame([], $this->mainLines($this->renderField(['placeholder' => false], $factory, 'none', $type::class)));
        self::assertSame([self::DEFAULT_PHRASE], $this->mainLines($this->renderField(['attr' => ['accept' => 'image/png']], $factory, 'attr_only', $type::class)));
    }

    /**
     * An app's extension placed after the kit's that sets the placeholder default without chaining the previous one: a
     * field's own false still shows no main line, and a field that says nothing gets the app's default.
     */
    public function testAnAppDefaultThatDoesNotChainLeavesAnExplicitFalseExplicit(): void
    {
        $app = new class extends AbstractTypeExtension {
            public static function getExtendedTypes(): iterable
            {
                return [DropzoneType::class];
            }

            public function configureOptions(OptionsResolver $resolver): void
            {
                $resolver->setDefault('placeholder', 'Drop your files here');
            }
        };
        $factory = $this->factoryWith([$app], []);

        self::assertSame([], $this->mainLines($this->renderField(['placeholder' => false], $factory, 'none')));
        self::assertSame(['Drop your files here'], $this->mainLines($this->renderField([], $factory, 'plain')));
        self::assertSame(['Drop your files here'], $this->mainLines($this->renderField(['attr' => ['accept' => 'image/png']], $factory, 'attr_only')));
    }

    /**
     * The kit's bookkeeping option is not a switch: a field setting `uxor_placeholder_defaulted` by hand, either way,
     * shows what its placeholder says.
     */
    public function testTheBookkeepingOptionSetByHandChangesNothing(): void
    {
        self::assertSame([], $this->mainLines($this->renderField(['placeholder' => false, 'uxor_placeholder_defaulted' => true])), 'an explicit false stays explicit');
        self::assertSame([self::DEFAULT_PHRASE], $this->mainLines($this->renderField(['attr' => ['accept' => 'image/png'], 'uxor_placeholder_defaulted' => false])), 'custom attr, nothing said: the default phrase');
    }

    /** An empty placeholder is no text: no main line, as today. */
    public function testAnEmptyPlaceholderShowsNoMainLine(): void
    {
        self::assertSame([], $this->mainLines($this->renderField(['placeholder' => ''])));
    }

    /** Without the main line, the box keeps its icon, and the input keeps its name: the field's label, as always. */
    public function testWithoutAMainLineTheInputIsStillNamedByItsLabel(): void
    {
        $form = self::hostFormFactory()->createNamed('upload', DropzoneType::class, null, ['placeholder' => false, 'label' => 'Photo']);
        $row = new Crawler(self::hostTwig()->createTemplate('{{ form_row(form) }}')->render(['form' => $form->createView()]));

        $input = $row->filter('input[type="file"]');
        self::assertCount(1, $input);
        $id = (string) $input->attr('id');
        self::assertNotSame('', $id);
        self::assertSame('Photo', trim(str_replace('*', '', $row->filter(\sprintf('label[for="%s"]', $id))->text(''))));
        self::assertNull($input->attr('aria-labelledby'), 'named by its label, not by a line of the box');
        self::assertCount(1, $row->filter('[data-symfony--ux-dropzone--dropzone-target="placeholder"] svg'), 'the icon stays');
    }

    /**
     * The component's side of the contract: a `placeholder` prop of false (what the widget passes for `placeholder:
     * false`) shows no main line, and the box keeps its icon and its hint.
     */
    public function testTheComponentWithPlaceholderFalseKeepsItsIconAndHint(): void
    {
        $zone = new Crawler($this->renderTwigComponent('Dropzone', ['id' => 'photo', 'placeholder' => false, 'hint' => 'PNG, up to 1 MB'])->toString());

        self::assertSame([], $this->mainLines($zone));
        self::assertCount(1, $zone->filter('[data-symfony--ux-dropzone--dropzone-target="placeholder"] svg'));
        self::assertSame('PNG, up to 1 MB', trim($zone->filter('#photo_hint')->text('')));
        self::assertSame('photo_hint', $zone->filter('input[type="file"]')->attr('aria-describedby'));
    }
}
