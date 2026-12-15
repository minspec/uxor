<?php

namespace App\Tests\MarkdownEditor;

use App\Tests\Support\HostServices;
use Symfony\Bundle\FrameworkBundle\Test\KernelTestCase;

/**
 * The Markdown Twig extension (markdown-editor/src/UXor/MarkdownEditor/MarkdownExtension.php) rendered through the
 * test host's Twig container so Symfony's lazy extension initializes and executes `|uxor_markdown_html`: sanitized HTML
 * stays unescaped, hostile `javascript:` links and raw HTML are stripped, and empty or null input renders empty.
 */
final class MarkdownExtensionTest extends KernelTestCase
{
    use HostServices;

    public function testFilterRendersSanitizedHtmlWithoutDoubleEscaping(): void
    {
        $html = self::hostTwig()
            ->createTemplate('{{ body|uxor_markdown_html }}')
            ->render(['body' => '**Hello** [docs](/pricing)']);

        self::assertSame('<p><strong>Hello</strong> <a href="/pricing" rel="noopener noreferrer nofollow">docs</a></p>', $html);
    }

    public function testFilterStripsUnsafeJavascriptLinksAndRawHtml(): void
    {
        $html = self::hostTwig()
            ->createTemplate('{{ body|uxor_markdown_html }}')
            ->render(['body' => '[click](javascript:alert(1)) <script>alert(1)</script> safe']);

        self::assertStringNotContainsString('javascript:', $html);
        self::assertStringNotContainsString('href=', $html);
        self::assertStringNotContainsString('<script', $html);
        self::assertStringContainsString('safe', $html);
    }

    public function testFilterHandlesNullEmptyAndPlainInput(): void
    {
        $twig = self::hostTwig();
        $template = $twig->createTemplate('{{ body|uxor_markdown_html }}');

        self::assertSame('', $template->render(['body' => null]));
        self::assertSame('', $template->render(['body' => '']));
        self::assertSame('', $template->render(['body' => "   \n\n  "]));
        self::assertSame('<p>Plain text</p>', $template->render(['body' => 'Plain text']));
    }
}
