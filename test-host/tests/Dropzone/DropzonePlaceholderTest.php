<?php

namespace App\Tests\Dropzone;

use App\Tests\Dropzone\Support\DropzonePlaceholderTestCase;
use PHPUnit\Framework\Attributes\DataProvider;
use Symfony\Contracts\Translation\TranslatableInterface;
use Symfony\Contracts\Translation\TranslatorInterface;

/**
 * The main line of a Dropzone (the placeholder above the hint) through the form widget: explicit `placeholder: false`
 * shows no main line, omitted placeholder keeps the kit's default phrase (with or without custom `attr`), custom and
 * translatable placeholders render as the main line, and UX Dropzone's view variables stay out of the widget markup.
 */
final class DropzonePlaceholderTest extends DropzonePlaceholderTestCase
{
    public function testPlaceholderFalseShowsNoMainLine(): void
    {
        $zone = $this->renderField(['placeholder' => false]);

        self::assertSame([], $this->mainLines($zone));
    }

    public function testPlaceholderFalseWithCustomAttrShowsNoMainLine(): void
    {
        $zone = $this->renderField(['placeholder' => false, 'attr' => ['accept' => 'image/png']]);

        self::assertSame([], $this->mainLines($zone));
        self::assertSame('image/png', $zone->filter('input[type="file"]')->attr('accept'));
    }

    public function testAFieldSayingNothingKeepsTheDefaultPhrase(): void
    {
        self::assertSame([self::DEFAULT_PHRASE], $this->mainLines($this->renderField([])));
    }

    /** UX Dropzone resolves this field's placeholder to false; the kit keeps its default phrase for it. */
    public function testAFieldWithCustomAttrAndNoPlaceholderKeepsTheDefaultPhrase(): void
    {
        self::assertSame([self::DEFAULT_PHRASE], $this->mainLines($this->renderField(['attr' => ['accept' => 'image/png']])));
    }

    public function testAPlaceholderIsTheMainLine(): void
    {
        self::assertSame(['Drop a photo'], $this->mainLines($this->renderField(['placeholder' => 'Drop a photo'])));
    }

    /** UX Dropzone deprecates the placeholder in `attr` but still uses it. */
    public function testThePlaceholderInAttrIsStillTheMainLine(): void
    {
        $this->expectUserDeprecationMessage('Since symfony/ux-dropzone 3.7: Passing the placeholder in the "attr" option of "Symfony\UX\Dropzone\Form\DropzoneType" is deprecated, use the "placeholder" option instead.');

        self::assertSame(['Drop a photo'], $this->mainLines($this->renderField(['attr' => ['placeholder' => 'Drop a photo']])));
    }

    /** Guards the change, green before it: a translatable placeholder is the main line, translated. */
    public function testATranslatablePlaceholderIsTheMainLineTranslated(): void
    {
        $placeholder = new class implements TranslatableInterface {
            public function trans(TranslatorInterface $translator, ?string $locale = null): string
            {
                return 'Déposez une photo';
            }
        };

        self::assertSame(['Déposez une photo'], $this->mainLines($this->renderField(['placeholder' => $placeholder])));
    }

    /** @return iterable<string, array{array<string, mixed>, list<string>}> */
    public static function placeholderChoices(): iterable
    {
        yield 'placeholder false' => [['placeholder' => false], []];
        yield 'nothing said' => [[], [self::DEFAULT_PHRASE]];
        yield 'a placeholder' => [['placeholder' => 'Drop a photo'], ['Drop a photo']];
        yield 'custom attr, no placeholder' => [['attr' => ['accept' => 'image/png']], [self::DEFAULT_PHRASE]];
    }

    /**
     * UX Dropzone sets the `placeholder` and `container_attr` view variables and still sets `attr.placeholder`, which
     * the recipe's widget reads instead of either variable. The main line is the field's choice, the file input carries
     * no `placeholder` attribute (not one of a file input) and no `data-controller`, and the box is the recipe's, with
     * its own controllers and none of UX Dropzone's container classes.
     *
     * @param array<string, mixed> $options
     * @param list<string>         $lines
     */
    #[DataProvider('placeholderChoices')]
    public function testTheWidgetRendersTheSameForEachPlaceholderChoice(array $options, array $lines): void
    {
        $zone = $this->renderField($options);
        $input = $zone->filter('input[type="file"]');

        self::assertSame($lines, $this->mainLines($zone));
        self::assertCount(1, $input);
        self::assertNull($input->attr('placeholder'), 'no placeholder attribute on the file input');
        self::assertNull($input->attr('data-controller'), 'no controller on the file input');
        $box = $zone->filter('[data-controller~="symfony--ux-dropzone--dropzone"]');
        self::assertCount(1, $box);
        self::assertSame('symfony--ux-dropzone--dropzone uxor-dropzone-assist', $box->attr('data-controller'));
        self::assertStringNotContainsString('dropzone-container', (string) $box->attr('class'), "UX Dropzone's container_attr is not rendered");
    }
}
