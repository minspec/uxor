<?php

namespace App\Tests\MarkdownEditor;

use App\UXor\MarkdownEditor\MarkdownRenderer;
use PHPUnit\Framework\TestCase;

/**
 * Nesting depth caps, delimiter stress, blank input, and escaped HTML expansion behavior of MarkdownRenderer.
 */
final class MarkdownRendererLimitsTest extends TestCase
{
    public function testNestingStopsAtTwentyLevels(): void
    {
        self::assertSame(20, substr_count((new MarkdownRenderer())->toHtml(str_repeat('> ', 60).'deep'), '<blockquote>'));
    }

    public function testManyDelimitersStillRender(): void
    {
        self::assertNotSame('', (new MarkdownRenderer())->toHtml(str_repeat('*a', 3000)));
    }

    public function testBlankMarkdownIsEmpty(): void
    {
        self::assertSame('', (new MarkdownRenderer())->toHtml("   \n\n  "));
    }

    public function testHtmlFarLongerThanItsMarkdownIsRenderedWhole(): void
    {
        // each `&` is `&amp;`: the HTML is five times longer than the Markdown, under the input limit
        $html = (new MarkdownRenderer())->toHtml(str_repeat('&', 900_000));

        self::assertSame(900_000, substr_count($html, '&amp;'));
        self::assertStringEndsWith('</p>', $html);
    }
}
