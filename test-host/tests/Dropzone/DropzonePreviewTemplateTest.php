<?php

namespace App\Tests\Dropzone;

use App\Tests\Dropzone\Support\DropzoneOptionsTestCase;
use Symfony\Component\DomCrawler\Crawler;

/**
 * Custom per-file markup for UX Dropzone (`preview_item` on the component and `dropzone_preview_item` in a form theme),
 * wrapped in the controller's `previewItemTemplate` target.
 */
final class DropzonePreviewTemplateTest extends DropzoneOptionsTestCase
{
    public function testThePreviewItemBlockBecomesTheControllersTemplate(): void
    {
        $item = '<li class="my-item"><span data-dropzone-slot="filename"></span><button type="button" data-dropzone-slot="remove">x</button></li>';
        $html = $this->renderTwigComponent('Dropzone', ['multiple' => true], null, ['preview_item' => $item])->toString();

        $this->assertTemplateHolds($html, 'my-item');
    }

    /** The component cannot count HTML roots: it renders the block as given, and UX Dropzone refuses it at connect. */
    public function testAPreviewItemBlockWithTwoRootsRendersBothUnwrapped(): void
    {
        $items = '<li class="first-item"></li><li class="second-item"></li>';
        $html = $this->renderTwigComponent('Dropzone', ['multiple' => true], null, ['preview_item' => $items])->toString();

        $this->assertTemplateHoldsBothRoots($html);
    }

    /** Guards the implementation: a block of white space is no block, so the default preview is used. */
    public function testAWhiteSpacePreviewItemBlockIsNoBlock(): void
    {
        $html = $this->renderTwigComponent('Dropzone', ['multiple' => true], null, ['preview_item' => " \n\t "])->toString();

        self::assertCount(0, (new Crawler($html))->filter(self::TEMPLATE));
        $this->zone($html);
    }

    public function testWithoutAPreviewItemThereIsNoTemplate(): void
    {
        $html = $this->renderTwigComponent('Dropzone', ['multiple' => true])->toString();

        self::assertCount(0, (new Crawler($html))->filter(self::TEMPLATE));
    }

    public function testTheFormThemeBlockDropzonePreviewItemBecomesTheControllersTemplate(): void
    {
        $theme = '{% block dropzone_preview_item %}<li class="themed-item"><span data-dropzone-slot="filename"></span></li>{% endblock %}';

        $this->assertTemplateHolds($this->renderForm(['multiple' => true], $theme), 'themed-item');
    }

    public function testAFormThemeBlockWithTwoRootsRendersBothUnwrapped(): void
    {
        $theme = '{% block dropzone_preview_item %}<li class="first-item"></li><li class="second-item"></li>{% endblock %}';

        $this->assertTemplateHoldsBothRoots($this->renderForm(['multiple' => true], $theme));
    }

    /** Guards the implementation: a form-theme block of white space is no block. */
    public function testAWhiteSpaceFormThemeBlockIsNoBlock(): void
    {
        $html = $this->renderForm(['multiple' => true], "{% block dropzone_preview_item %} \n\t {% endblock %}");

        self::assertCount(0, (new Crawler($html))->filter(self::TEMPLATE));
        $this->zone($html);
    }

    public function testUxDropzonesOwnTemplateBlockIsNotRead(): void
    {
        $theme = '{% block dropzone_preview_item_template %}<template data-symfony--ux-dropzone--dropzone-target="previewItemTemplate"><li class="upstream-item"></li></template>{% endblock %}';
        $html = $this->renderForm(['multiple' => true], $theme);

        self::assertStringNotContainsString('upstream-item', $html);
        self::assertCount(0, (new Crawler($html))->filter(self::TEMPLATE));
    }
}
