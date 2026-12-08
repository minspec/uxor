<?php

namespace App\Tests\Attributes;

use App\UXor\Attributes\SafeAttributesExtension;
use PHPUnit\Framework\Attributes\DataProvider;
use PHPUnit\Framework\TestCase;
use Symfony\UX\TwigComponent\ComponentAttributes;
use Twig\Markup;
use Twig\Runtime\EscaperRuntime;

final class SafeAttributesExtensionTest extends TestCase
{
    #[DataProvider('safeUrlCases')]
    public function testSafeUrlAppliesLinkAndHttpPolicies(mixed $input, string $policy, ?string $fallback, ?string $expected): void
    {
        self::assertSame($expected, SafeAttributesExtension::safeUrl($input, $policy, $fallback));
    }

    /** @return iterable<string, array{mixed, string, ?string, ?string}> */
    public static function safeUrlCases(): iterable
    {
        yield 'null returns null' => [null, 'link', '#', null];
        yield 'empty string returns fallback in http' => ['', 'http', null, null];
        yield 'whitespace string returns fallback in http' => ["  \t\n ", 'http', null, null];
        yield 'empty string returns fallback in link' => ['', 'link', '#', '#'];
        yield 'whitespace string returns null fallback in link' => ['   ', 'link', null, null];
        yield 'relative path allowed in link' => ['/dashboard?tab=1', 'link', '#', '/dashboard?tab=1'];
        yield 'relative path allowed in http' => ['../docs/guide', 'http', null, '../docs/guide'];
        yield 'fragment allowed' => ['#section', 'link', '#', '#section'];
        yield 'https allowed in both' => ['https://example.com/a', 'http', null, 'https://example.com/a'];
        yield 'mailto allowed in link' => ['mailto:hi@example.com', 'link', '#', 'mailto:hi@example.com'];
        yield 'tel allowed in link' => ['tel:+15551234', 'link', '#', 'tel:+15551234'];
        yield 'mailto rejected in http' => ['mailto:hi@example.com', 'http', null, null];
        yield 'tel rejected in http with hash fallback' => ['tel:+15551234', 'http', '#', '#'];
        yield 'javascript rejected' => ['javascript:alert(1)', 'link', '#', '#'];
        yield 'mixed-case obfuscated javascript rejected' => [" \x01JaVa\tScRi\nPt:alert(1)", 'link', '#', '#'];
        yield 'data uri rejected in image policy' => ['data:text/html,<script>alert(1)</script>', 'http', null, null];
        yield 'vbscript rejected' => ['vbscript:msgbox(1)', 'link', '#', '#'];
    }

    public function testUnknownPolicyThrows(): void
    {
        $this->expectException(\InvalidArgumentException::class);
        SafeAttributesExtension::safeUrl('/ok', 'unknown');
    }

    public function testSafeAttributesStripsHandlersAndSanitizesUrlAttributes(): void
    {
        $raw = new ComponentAttributes([
            'id' => 'demo',
            'class' => 'text-body',
            'onclick' => 'alert(1)',
            ' ONMOUSEOVER' => 'alert(2)',
            'srcset' => 'evil.jpg 2x',
            'PING' => 'https://tracker.example',
            'href' => " \tjavascript:alert(1)",
            'FormAction' => 'https://example.com/submit',
            'src' => 'javascript:alert(1)',
            'disabled' => true,
            'data-keep' => 'yes',
        ], new EscaperRuntime());

        $safe = SafeAttributesExtension::safeAttributes($raw);

        self::assertSame([
            'id' => 'demo',
            'class' => 'text-body',
            'href' => '#',
            'FormAction' => 'https://example.com/submit',
            'src' => null,
            'disabled' => true,
            'data-keep' => 'yes',
        ], $safe->all());
    }

    public function testSafeAttributesHonorsExactAndPrefixExcludes(): void
    {
        $raw = new ComponentAttributes([
            'class' => 'w-full',
            'as' => 'button',
            'href' => 'https://evil.example',
            'data-turbo' => 'true',
            'data-turbo-frame' => 'modal',
            'data-keep' => 'ok',
        ], new EscaperRuntime());

        $safe = SafeAttributesExtension::safeAttributes($raw, ['as', 'href', 'data-turbo', 'data-turbo-*']);

        self::assertSame([
            'class' => 'w-full',
            'data-keep' => 'ok',
        ], $safe->all());
    }

    public function testMarkupValuesAreUnwrappedToPlainStrings(): void
    {
        $markup = new Markup('/account?next=1', 'UTF-8');
        $result = SafeAttributesExtension::safeUrl($markup);
        self::assertIsString($result);
        self::assertSame('/account?next=1', $result);

        $attrs = SafeAttributesExtension::safeAttributes(new ComponentAttributes([
            'href' => new Markup('https://example.com', 'UTF-8'),
        ], new EscaperRuntime()));
        self::assertIsString($attrs->all()['href']);
        self::assertSame('https://example.com', $attrs->all()['href']);
    }

    public function testSafeAttributesAlsoSanitizesPlainArrays(): void
    {
        $safe = SafeAttributesExtension::safeAttributes([
            'class' => 'extra',
            'for' => 'ignored',
            'onclick' => 'alert(1)',
            'ping' => 'https://tracker.example',
            'href' => 'javascript:alert(1)',
            'data-note' => 'kept',
            'hidden' => true,
        ], ['class', 'for']);

        self::assertSame([
            'href' => '#',
            'data-note' => 'kept',
            'hidden' => true,
        ], $safe);
    }
}
