<?php

namespace App\Tests\Editor;

use App\UXor\Editor\EditorHtmlPolicy;
use PHPUnit\Framework\TestCase;

/**
 * Whitespace normalization, ProseMirror-aligned text length counting, and input byte limit growth behavior of
 * EditorHtmlPolicy.
 */
final class EditorHtmlPolicyWhitespaceTest extends TestCase
{
    public function testWhiteSpaceNextToABlocksTagIsRemoved(): void
    {
        self::assertSame(
            '<h2>Title</h2><p>one</p><ul><li><p>item</p></li><li><p>two</p></li></ul><blockquote><p>quote</p></blockquote><hr /><ol start="2"><li><p>three</p></li></ol><p><strong>a</strong> <em>b</em></p>',
            (new EditorHtmlPolicy())->sanitize(EditorHtmlPolicyTest::INDENTED),
        );
    }

    public function testSpaceBetweenInlineElementsStays(): void
    {
        $html = '<p><strong>a</strong> <em>b</em> <a href="/x" rel="noopener noreferrer nofollow">c</a><br /><code>d</code></p>';

        self::assertSame($html, (new EditorHtmlPolicy())->sanitize($html));
    }

    public function testTextBetweenBlocksStays(): void
    {
        // a no-break space is text, as in the editor
        self::assertSame("<p>a</p>x<p>b</p>\u{A0}<p>c</p>", (new EditorHtmlPolicy())->sanitize("<p>a</p> x <p>b</p>\u{A0}<p>c</p>"));
    }

    public function testTheTextOfIndentedBlocksCountsAsInTheEditorsCounter(): void
    {
        // the editor's counter (getText with no block separator) shows 8 characters
        $clean = (new EditorHtmlPolicy())->sanitize("<p>ab</p>\r\n<ul>\n  <li><p>cd</p></li>\n</ul>\n<h2>ef</h2>\n<hr>\n<p>gh</p>");

        self::assertSame(8, EditorHtmlPolicy::textLength($clean));
    }

    public function testWhiteSpaceIsReadAsTheEditorsParserReadsIt(): void
    {
        $policy = new EditorHtmlPolicy();
        // ProseMirror drops white space after a line break and at a block's start and end, and makes a run one space
        self::assertSame('<p>a<br />b</p>', $policy->sanitize('<p>a<br> b</p>'));
        self::assertSame(3, EditorHtmlPolicy::textLength($policy->sanitize('<p>a<br> b</p>')));
        self::assertSame('<p>a b <strong>c</strong></p>', $policy->sanitize("<p>  a \n\t b  <strong>c </strong> </p>"));
        self::assertSame('<p>a <em>b</em></p>', $policy->sanitize('<p>a <em> b</em></p>'));
        // a no-break space is text
        self::assertSame("<p>\u{A0}a</p>", $policy->sanitize("<p> \u{A0}a</p>"));
    }

    public function testALineBreakIsOneCharacterAsInTheEditorsCounter(): void
    {
        // Tiptap's hard break is a line break in getText(): the counter shows 3 for a<br>b
        self::assertSame(3, EditorHtmlPolicy::textLength((new EditorHtmlPolicy())->sanitize('<p>a<br>b</p>')));
        self::assertSame(3, EditorHtmlPolicy::textLength('<p>a<br/>b</p>'));
        self::assertSame(5, EditorHtmlPolicy::textLength('<p>a<BR>b<br>c</p>'));
    }

    /**
     * Only an original input over MAX_INPUT_BYTES is refused: HTML under the limit whose sanitized form grows past it
     * (each `&` written `&amp;`) comes back whole, never cut by a later pass.
     */
    public function testHtmlUnderTheLimitThatGrowsWhenEscapedComesBackWhole(): void
    {
        $count = EditorHtmlPolicy::MAX_INPUT_BYTES - 7;
        $clean = (new EditorHtmlPolicy())->sanitize('<p>'.str_repeat('&', $count).'</p>');

        self::assertGreaterThan(EditorHtmlPolicy::MAX_INPUT_BYTES, \strlen($clean), 'the output is longer than the limit');
        self::assertSame($count, EditorHtmlPolicy::textLength($clean), 'every character of the text is kept');
        self::assertStringEndsWith('</p>', $clean);
    }
}
