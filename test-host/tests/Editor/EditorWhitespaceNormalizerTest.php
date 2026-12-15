<?php

declare(strict_types=1);

namespace App\Tests\Editor;

use App\UXor\Editor\EditorHtmlPolicy;
use App\UXor\Editor\EditorWhitespaceNormalizer;
use PHPUnit\Framework\TestCase;

/**
 * Verifies that EditorWhitespaceNormalizer parses HTML with a real DOM parser and normalizes only text nodes
 * without mutating attribute values or breaking on deeply nested markup.
 */
final class EditorWhitespaceNormalizerTest extends TestCase
{
    public function testAttributesContainingAngleBracketsAndSpacesAreUntouched(): void
    {
        $input = '<p><a href="https://example.com" title="1 >   0">  hello   world  </a></p>';

        self::assertSame(
            '<p><a href="https://example.com" title="1 >   0">hello world</a></p>',
            EditorWhitespaceNormalizer::normalize($input),
        );
        self::assertSame(
            '<p><a href="https://example.com" title="1 &gt;   0" rel="noopener noreferrer nofollow">hello world</a></p>',
            (new EditorHtmlPolicy())->sanitize($input),
        );
    }

    public function testWhitespaceAroundBlockInlineAndBreakBoundariesIsNormalized(): void
    {
        self::assertSame(
            '<p>a b <strong>c</strong></p><p>d<br>e</p>',
            EditorWhitespaceNormalizer::normalize("<p>  a \n\t b  <strong>c </strong> </p>\n  <p> d<br> e </p>"),
        );
    }

    public function testEmptyInputReturnsEmptyString(): void
    {
        self::assertSame('', EditorWhitespaceNormalizer::normalize(''));
    }

    public function testDeeplyNestedBlocksNormalizeIteratively(): void
    {
        $depth = 300;
        $input = str_repeat('<blockquote> ', $depth).'  inner   text  '.str_repeat(' </blockquote>', $depth);
        $expected = str_repeat('<blockquote>', $depth).'inner text'.str_repeat('</blockquote>', $depth);

        self::assertSame($expected, EditorWhitespaceNormalizer::normalize($input));
    }
}
